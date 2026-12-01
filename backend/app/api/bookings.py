from datetime import date
from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Query, Response

from ..schemas.automation import AttemptOutput, DeliveryAck, JobOutput, NotificationOutput, ReceiptInput
from ..schemas.booking import (
    AppointmentOutput, AppointmentStatus, Availability, BlockInput, BlockOutput,
    ConfirmationInput, CustomerOutput, EventId, OfferInput, OfferOutput,
    Reference, ServiceId, ServiceOutput, StatusInput,
)
from ..services.booking_service import BookingService
from ..services.n8n_service import N8nService

Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


def booking_routes(bookings: Callable[[], BookingService]) -> APIRouter:
    router = APIRouter(tags=["appointments"])

    @router.get("/services")
    def services() -> list[ServiceOutput]:
        return bookings().service_list()

    @router.get("/appointments/availability")
    def availability(service_id: ServiceId, day: Annotated[date, Query(alias="date")]) -> Availability:
        return bookings().availability(service_id, day)

    @router.post("/appointments/offers", status_code=201)
    def offer(payload: OfferInput) -> OfferOutput:
        return bookings().offer(payload)

    @router.post("/appointments/confirm")
    def confirm(payload: ConfirmationInput) -> AppointmentOutput:
        return bookings().confirm(payload.offer_id, confirmed=payload.confirm)

    @router.get("/appointments/blocks")
    def blocks(limit: Limit = 50, offset: Offset = 0) -> list[BlockOutput]:
        return bookings().blocks(limit=limit, offset=offset)

    @router.post("/appointments/blocks", status_code=201)
    def create_block(payload: BlockInput) -> BlockOutput:
        return bookings().create_block(payload)

    @router.delete("/appointments/blocks/{block_id}", status_code=204)
    def remove_block(block_id: int) -> Response:
        bookings().remove_block(block_id)
        return Response(status_code=204)

    @router.get("/appointments")
    def list_appointments(
        day: Annotated[date | None, Query(alias="date")] = None,
        status: AppointmentStatus | None = None,
        limit: Limit = 50,
        offset: Offset = 0,
    ) -> list[AppointmentOutput]:
        return bookings().list_appointments(day=day, status=status, limit=limit, offset=offset)

    @router.get("/appointments/{reference}")
    def appointment(reference: Reference) -> AppointmentOutput:
        return bookings().get(reference)

    @router.patch("/appointments/{reference}/status")
    def update_status(reference: Reference, payload: StatusInput) -> AppointmentOutput:
        return bookings().update_status(reference, payload.status)

    @router.get("/customers")
    def customers(limit: Limit = 50, offset: Offset = 0) -> list[CustomerOutput]:
        return bookings().customers(limit=limit, offset=offset)

    return router


def automation_routes(automation: N8nService) -> APIRouter:
    router = APIRouter(prefix="/automation", tags=["automation"])

    @router.get("/jobs")
    def jobs(limit: Limit = 50, offset: Offset = 0) -> list[JobOutput]:
        return automation.jobs(limit=limit, offset=offset)

    @router.post("/jobs/{event_id}/retry")
    def retry(event_id: EventId) -> JobOutput:
        return automation.retry(event_id)

    @router.get("/executions")
    def attempts(limit: Limit = 50, offset: Offset = 0) -> list[AttemptOutput]:
        return automation.attempts(limit=limit, offset=offset)

    @router.get("/notifications")
    def notifications(limit: Limit = 50, offset: Offset = 0) -> list[NotificationOutput]:
        return automation.notifications(limit=limit, offset=offset)

    @router.post("/receipts")
    def receive(
        payload: ReceiptInput,
        secret: Annotated[str, Header(alias="X-VoiceDesk-Secret")] = "",
    ) -> DeliveryAck:
        if not automation.authorized(secret):
            raise HTTPException(status_code=401, detail="The notification credential is invalid.")
        return automation.receive(payload)

    return router
