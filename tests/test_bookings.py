import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from threading import Barrier

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.agents.receptionist import Receptionist
from backend.app.config import Settings
from backend.app.database.store import Database
from backend.app.main import create_app
from backend.app.schemas.booking import AppointmentStatus, OfferInput
from backend.app.schemas.automation import ReceiptInput
from backend.app.services.booking_service import BookingService
from backend.app.services.errors import BookingConflict
from backend.app.services.n8n_service import N8nService
from backend.app.services.speech_to_text import SpeechToText
from backend.app.services.text_to_speech import TextToSpeech
from backend.app.services.voice_pipeline import VoicePipeline

MONDAY = date(2027, 1, 4)
TUESDAY = date(2027, 1, 5)
SUNDAY = date(2027, 1, 10)
SERVICE = "dental-cleaning"


@dataclass
class Clock:
    now: datetime = datetime(2027, 1, 4, 2)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def booking_system(tmp_path):
    settings = Settings(database_path=tmp_path / "test.sqlite3")
    receptionist = Receptionist(settings.knowledge_dir)
    database = Database(settings.database_path)
    clock = Clock()
    bookings = BookingService(database, receptionist.business, receptionist.services, clock=clock)
    automation = N8nService(database, clock=clock)
    pipeline = VoicePipeline(
        receptionist, SpeechToText(settings), TextToSpeech(settings), bookings=bookings, automation=automation,
    )
    return bookings, automation, clock, pipeline


def booking_input(start="2027-01-04T09:00:00+05:30", **overrides):
    return {
        "service_id": SERVICE, "starts_at": start, "customer_name": "Alex Demo",
        "email": "alex@example.com", **overrides,
    }


def create_offer(bookings, start="2027-01-04T09:00:00+05:30", **overrides):
    return bookings.offer(OfferInput.model_validate(booking_input(start, **overrides)))


def test_booking_api_workflow_and_reference(booking_system):
    _, _, _, pipeline = booking_system
    with TestClient(create_app(pipeline), base_url="http://localhost") as client:
        assert client.get("/services").json()[1]["id"] == SERVICE
        available = client.get("/appointments/availability", params={"service_id": SERVICE, "date": MONDAY.isoformat()})
        assert available.status_code == 200
        assert available.json()["timezone"] == "Asia/Kolkata"
        assert available.json()["slots"][0]["starts_at"] == "2027-01-04T09:00:00+05:30"
        assert available.json()["slots"][-1]["ends_at"] == "2027-01-04T18:00:00+05:30"
        offer = client.post("/appointments/offers", json=booking_input()).raise_for_status().json()
        assert client.get("/appointments").json() == []
        assert client.get("/customers").json() == []
        assert client.get("/automation/jobs").json() == []
        for false_value in (False, 1, "true"):
            denial = client.post("/appointments/confirm", json={"offer_id": offer["offer_id"], "confirm": false_value})
            assert denial.status_code == 422
        payload = {"offer_id": offer["offer_id"], "confirm": True}
        booked = client.post("/appointments/confirm", json=payload).raise_for_status().json()
        assert booked["reference"].startswith("VD-")
        assert booked["status"] == "confirmed"
        assert booked["ends_at"] == "2027-01-04T09:45:00+05:30"
        assert client.post("/appointments/confirm", json=payload).json() == booked
        assert client.get(f"/appointments/{booked['reference']}").json() == booked
        assert client.get("/appointments", params={"date": "2027-01-04", "status": "confirmed"}).json() == [booked]
        assert len(client.get("/automation/jobs").json()) == 1
        assert client.get("/customers").json()[0]["email"] == "alex@example.com"
        second = client.post("/appointments/offers", json=booking_input("2027-01-04T09:45:00+05:30")).json()
        next_booking = client.post("/appointments/confirm", json={"offer_id": second["offer_id"], "confirm": True}).json()
        assert next_booking["reference"] != booked["reference"]
        assert next_booking["customer_id"] == booked["customer_id"]


@pytest.mark.parametrize(("start", "detail"), [
    ("2027-01-04T09:00:00", None),
    ("2027-01-03T10:00:00+05:30", "future"),
    ("2027-01-10T10:00:00+05:30", "closed"),
    ("2027-01-04T17:30:00+05:30", "business hours"),
    ("2027-01-04T08:45:00+05:30", "business hours"),
    ("2027-01-04T09:01:00+05:30", "15-minute"),
])
def test_booking_api_rejects_invalid_slots(booking_system, start, detail):
    *_, pipeline = booking_system
    client = TestClient(create_app(pipeline), base_url="http://localhost")
    response = client.post("/appointments/offers", json=booking_input(start))
    assert response.status_code == 422
    if detail:
        assert detail in response.json()["error"]["message"]


def test_timezone_closed_day_and_offer_expiration(booking_system):
    bookings, _, clock, pipeline = booking_system
    assert bookings.availability(SERVICE, SUNDAY).slots == []
    offer = create_offer(bookings, "2027-01-04T03:30:00Z")
    assert offer.starts_at.isoformat() == "2027-01-04T09:00:00+05:30"
    assert offer.starts_at.astimezone(UTC).isoformat() == "2027-01-04T03:30:00+00:00"
    clock.now += timedelta(minutes=10)
    response = TestClient(create_app(pipeline), base_url="http://localhost").post(
        "/appointments/confirm", json={"offer_id": offer.offer_id, "confirm": True},
    )
    assert response.status_code == 410


def test_concurrent_overlapping_offers_allow_only_one_writer(booking_system):
    bookings, _, _, _ = booking_system
    first = create_offer(bookings)
    second = create_offer(bookings, "2027-01-04T09:30:00+05:30", service_id="general-consultation")
    other_database = Database(bookings.database.path)
    other_database.initialize()
    other = BookingService(other_database, bookings.business, bookings.services, clock=bookings.clock)
    barrier = Barrier(2)

    def confirm(service, offer):
        barrier.wait(timeout=5)
        try:
            return service.confirm(offer.offer_id, confirmed=True)
        except BookingConflict:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(confirm, service, offer) for service, offer in [(bookings, first), (other, second)]]
        results = [attempt.result(timeout=10) for attempt in attempts]
    assert sum(result is not None for result in results) == 1
    assert len(bookings.list_appointments(day=MONDAY, status=AppointmentStatus.CONFIRMED, limit=10, offset=0)) == 1


def test_block_management_and_cancellation_reopen_slots(booking_system):
    bookings, automation, _, pipeline = booking_system
    client = TestClient(create_app(pipeline), base_url="http://localhost")
    pending = create_offer(bookings)
    block_payload = {
        "starts_at": "2027-01-04T09:15:00+05:30", "ends_at": "2027-01-04T10:00:00+05:30",
        "reason": "Synthetic staff meeting",
    }
    block = client.post("/appointments/blocks", json=block_payload).raise_for_status().json()
    assert client.get("/appointments/blocks").json() == [block]
    assert bookings.availability(SERVICE, MONDAY).slots[0].starts_at.hour == 10
    with pytest.raises(BookingConflict):
        bookings.confirm(pending.offer_id, confirmed=True)
    assert client.delete(f"/appointments/blocks/{block['id']}").status_code == 204
    booking = bookings.confirm(pending.offer_id, confirmed=True)
    assert client.post("/appointments/blocks", json=block_payload).status_code == 409
    result = client.patch(f"/appointments/{booking.reference}/status", json={"status": "cancelled"})
    assert result.raise_for_status().json()["status"] == "cancelled"
    assert bookings.availability(SERVICE, MONDAY).slots[0].starts_at.hour == 9
    assert automation.jobs(limit=10, offset=0)[0].status == "cancelled"
    assert client.patch(f"/appointments/{booking.reference}/status", json={"status": "confirmed"}).status_code == 409


def test_final_status_requires_appointment_to_end(booking_system):
    bookings, _, clock, pipeline = booking_system
    booked = bookings.confirm(create_offer(bookings).offer_id, confirmed=True)
    client = TestClient(create_app(pipeline), base_url="http://localhost")
    route = f"/appointments/{booked.reference}/status"
    assert client.patch(route, json={"status": "completed"}).status_code == 422
    clock.now = datetime(2027, 1, 4, 4, 15)
    assert client.patch(route, json={"status": "completed"}).json()["status"] == "completed"


def test_chat_booking_needs_explicit_confirmation_and_session(booking_system):
    bookings, _, _, pipeline = booking_system
    with TestClient(create_app(pipeline), base_url="http://localhost") as client:
        session = client.post("/sessions").json()["session_id"]

        def turn(message):
            return client.post("/chat", json={"text": message}, headers={"X-Session-ID": session}).json()

        assert "What date" in turn("I want to book dental cleaning")["message"]
        assert "no available slots" in turn("2027-01-10")["message"]
        assert "9:00 AM" in turn("tomorrow")["message"]
        assert "my name is" in turn("9:00 a.m.")["message"]
        assert "for Alex Demo" in turn("My name is Alex Demo.")["message"]
        assert "approve" in turn("Yes")["message"]
        assert "emergency services" in turn("I cannot breathe")["message"]
        assert bookings.list_appointments(day=None, status=None, limit=10, offset=0) == []
        reply = turn("Confirm booking")
        assert "VD-" in reply["message"]
        assert "confirmed" in reply["message"]
        appointment, = bookings.list_appointments(day=TUESDAY, status=None, limit=10, offset=0)
        assert appointment.customer_name == "Alex Demo"
        assert appointment.starts_at.isoformat() == "2027-01-05T09:00:00+05:30"
        turn("Confirm booking")
        assert len(bookings.list_appointments(day=None, status=None, limit=10, offset=0)) == 1


def test_automation_retries_and_deduplicates_through_http_receipt(booking_system):
    bookings, _, clock, pipeline = booking_system
    booking = bookings.confirm(create_offer(bookings).offer_id, confirmed=True)
    seen = []
    secret = "synthetic-test-automation-credential"
    receipt_request = {}

    def webhook(request):
        event = json.loads(request.content)
        seen.append(event)
        assert request.headers["x-voicedesk-secret"] == secret
        assert request.headers["idempotency-key"] == event["event_id"]
        assert "email" not in event and "customer_name" not in event
        if len(seen) == 1:
            return httpx.Response(503)
        receipt_request.update({
            "event_id": event["event_id"], "title": "Synthetic appointment confirmation",
            "message": f"Reference {event['booking_reference']}.",
        })
        response = client.post(
            "/automation/receipts", json=receipt_request, headers={"X-VoiceDesk-Secret": secret},
        ).raise_for_status()
        return httpx.Response(200, json=response.json())

    automation = N8nService(
        bookings.database, "http://127.0.0.1:5678/webhook/voicedesk-booking", secret,
        clock=clock, transport=httpx.MockTransport(webhook),
    )
    pipeline.automation = automation
    client = TestClient(create_app(pipeline), base_url="http://localhost")
    assert automation.dispatch_one() is True
    assert automation.dispatch_one() is False
    job, = client.get("/automation/jobs").json()
    assert job["status"] == "pending" and job["attempts"] == 1
    assert client.get("/automation/executions").json()[0]["detail"] == "http_503"
    assert bookings.get(booking.reference).status == AppointmentStatus.CONFIRMED
    clock.now += timedelta(seconds=5)
    assert automation.dispatch_one() is True
    assert seen[0] == seen[1]
    assert seen[1]["booking_reference"] == booking.reference
    assert client.get("/automation/jobs").json()[0]["status"] == "delivered"
    assert [entry["status"] for entry in client.get("/automation/executions").json()] == ["delivered", "retrying"]

    denied = client.post("/automation/receipts", json=receipt_request)
    assert denied.status_code == 401
    first_notification, = client.get("/automation/notifications").json()
    retry = client.post(
        "/automation/receipts", json=receipt_request, headers={"X-VoiceDesk-Secret": secret},
    ).raise_for_status().json()
    assert retry["notification_id"] == first_notification["notification_id"]
    assert client.get("/automation/notifications").json() == [first_notification]


def test_receipt_survives_lost_webhook_response_and_worker_restart(booking_system):
    bookings, _, clock, _ = booking_system
    bookings.confirm(create_offer(bookings).offer_id, confirmed=True)
    url = "http://127.0.0.1:5678/webhook/voicedesk-booking"
    secret = "synthetic-test-automation-credential"
    worker = N8nService(bookings.database, url, secret, clock=clock)
    claim = worker._claim()
    worker.receive(ReceiptInput(event_id=claim.event_id, title="Synthetic confirmation", message="Confirmed."))
    clock.now += timedelta(seconds=46)
    restarted = N8nService(Database(bookings.database.path), url, secret, clock=clock)
    assert restarted.dispatch_one() is False
    assert restarted.jobs(limit=5, offset=0)[0].status == "delivered"
    assert restarted.attempts(limit=5, offset=0)[0].detail == "receipt_recovered"
    assert len(restarted.notifications(limit=5, offset=0)) == 1


def test_terminal_delivery_failure_keeps_booking_and_allows_manual_retry(booking_system):
    bookings, _, clock, _ = booking_system
    booking = bookings.confirm(create_offer(bookings).offer_id, confirmed=True)
    worker = N8nService(
        bookings.database, "http://127.0.0.1:5678/webhook/voicedesk-booking", "synthetic-no-network",
        clock=clock, transport=httpx.MockTransport(lambda request: httpx.Response(502)),
    )
    for _ in range(5):
        assert worker.dispatch_one()
        clock.now += timedelta(minutes=10)
    job = worker.jobs(limit=5, offset=0)[0]
    assert job.status == "failed" and job.attempts == 5
    assert worker.attempts(limit=5, offset=0)[0].status == "failed"
    assert bookings.get(booking.reference).status == AppointmentStatus.CONFIRMED
    assert worker.retry(job.event_id).status == "pending"
    assert worker.dispatch_one()
    assert worker.jobs(limit=5, offset=0)[0].attempts == 6
