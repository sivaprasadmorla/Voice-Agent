from typing import Literal

from pydantic import AwareDatetime

from .booking import EventId, NotificationId, NotificationText, Reference, RequestModel, ShortText


class BookingEvent(RequestModel):
    event_id: EventId
    event_type: Literal["appointment.confirmed"] = "appointment.confirmed"
    booking_reference: Reference
    business_name: str
    service_name: str
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    timezone: str


class ReceiptInput(RequestModel):
    event_id: EventId
    title: ShortText
    message: NotificationText


class DeliveryAck(RequestModel):
    event_id: EventId
    notification_id: NotificationId


class NotificationOutput(DeliveryAck):
    title: str
    message: str
    created_at: AwareDatetime


class JobOutput(RequestModel):
    event_id: EventId
    booking_reference: Reference
    status: Literal["pending", "sending", "delivered", "failed", "cancelled"]
    attempts: int
    next_attempt_at: AwareDatetime


class AttemptOutput(RequestModel):
    event_id: EventId
    number: int
    status: Literal["delivered", "retrying", "failed"]
    detail: str
    timestamp: AwareDatetime
