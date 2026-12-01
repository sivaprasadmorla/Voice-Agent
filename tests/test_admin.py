import json
from datetime import date, timedelta
from shutil import copytree
from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.services.voice_pipeline import VoicePipeline


def test_conversation_history_and_metrics_keep_measured_turns(tmp_path):
    pipeline = VoicePipeline.from_settings(Settings(database_path=tmp_path / "metrics.sqlite3"))
    pipeline.stt = SimpleNamespace(files_present=True, transcribe=lambda _: "Please let me speak to a human.")
    with TestClient(create_app(pipeline), base_url="http://localhost") as client:
        initial = client.get("/admin/overview").raise_for_status().json()["metrics"]
        assert initial["measured_turns"] == 0 and initial["average_response_ms"] is None
        token = client.post("/sessions").raise_for_status().json()["session_id"]
        headers = {"X-Session-ID": token}
        client.post("/chat", json={"text": "What are your hours?"}, headers=headers).raise_for_status()
        client.post("/voice?speak=false", content=b"speech-stub", headers={
            **headers, "Content-Type": "audio/wav",
        }).raise_for_status()
        client.post("/chat", json={"text": "Who won chess yesterday?"}).raise_for_status()
        overview = client.get("/admin/overview").raise_for_status().json()
        metrics = overview["metrics"]
        assert metrics["total_conversations"] == 2
        assert metrics["measured_turns"] == 3
        assert metrics["pending_enquiries"] == metrics["unresolved_conversations"] == 1
        assert metrics["average_response_ms"] >= 0 and metrics["average_transcription_ms"] >= 0
        assert metrics["average_synthesis_ms"] is None
        assert metrics["confirmed_appointments"] == 0
        conversation = next(row for row in overview["activity"] if row["turn_count"] == 2)
        assert token != conversation["id"]
        detail = client.get("/admin/conversations/" + conversation["id"]).raise_for_status().json()
        assert [item["mode"] for item in detail["turns"]] == ["text", "voice"]
        assert detail["turns"][1]["transcription_ms"] is not None


def test_metrics_only_mode_omits_text(tmp_path):
    pipeline = VoicePipeline.from_settings(Settings(database_path=tmp_path / "private.sqlite3", store_transcripts=False))
    with TestClient(create_app(pipeline), base_url="http://localhost") as client:
        client.post("/chat", json={"text": "Hi!"}).raise_for_status()
        entry, = client.get("/admin/conversations").raise_for_status().json()
        detail = client.get("/admin/conversations/" + entry["id"]).raise_for_status().json()
        assert entry["excerpt"] is None
        assert detail["turns"][0]["transcript"] is None
        assert detail["turns"][0]["response"] is None
        assert client.get("/admin/overview").json()["metrics"]["measured_turns"] == 1


def test_knowledge_saves_activate_for_assistant_and_existing_booking_routes(tmp_path):
    source = Settings().knowledge_dir
    directory = copytree(source, tmp_path / "knowledge")
    pipeline = VoicePipeline.from_settings(Settings(knowledge_dir=directory, database_path=tmp_path / "config.sqlite3"))
    with TestClient(create_app(pipeline), base_url="http://localhost") as client:
        initial = client.get("/admin/knowledge").raise_for_status().json()
        token = client.post("/sessions").raise_for_status().json()["session_id"]
        session = {"X-Session-ID": token}
        client.post("/chat", json={"text": "Dental cleaning"}, headers=session).raise_for_status()
        business = {**initial["business"], "name": "BrightSmile Preview Clinic"}
        invalid = client.put("/admin/knowledge/business", json={**business, "timezone": "Invalid/IANA"})
        assert invalid.status_code == 422
        assert json.loads((directory / "business.json").read_text(encoding="utf-8"))["name"] != business["name"]
        assert client.put("/admin/knowledge/business", json=business).status_code == 200
        assert client.get("/health").json()["business"] == business["name"]

        day = date(2098, 10, 27)
        if day.weekday() == 6:
            day += timedelta(days=1)
        old_offer = client.post("/appointments/offers", json={
            "service_id": "dental-cleaning", "starts_at": day.isoformat() + "T09:00:00+05:30",
            "customer_name": "Synthetic Guest",
        }).raise_for_status().json()
        prices = [{**item, "price": 1600} if item["id"] == "dental-cleaning" else item for item in initial["services"]]
        assert client.put("/admin/knowledge/services", json={"services": prices}).status_code == 200
        assert next(item for item in client.get("/services").json() if item["id"] == "dental-cleaning")["price"] == 1600
        fresh_reply = client.post("/chat", json={"text": "How long does it take?"}, headers=session).json()
        assert "1,600 rupees" in fresh_reply["message"]
        assert client.post("/appointments/confirm", json={"offer_id": old_offer["offer_id"], "confirm": True}).status_code == 409
        faq = [{"phrases": ["where can i park"], "answer": "Use the marked visitor parking."}]
        assert client.put("/admin/knowledge/faq", json={"faq": faq}).status_code == 200
        assert "visitor parking" in client.post("/chat", json={"text": "Where can I park?"}).json()["message"]
        assert json.loads((directory / "faq.json").read_text(encoding="utf-8")) == faq
