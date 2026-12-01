from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, EmailStr, StrictBool, StringConstraints

ServiceId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9_-]{1,80}$")]
OfferId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{32}$")]
Reference = Annotated[str, StringConstraints(pattern=r"^VD-[0-9A-F]{12}$")]
EventId = Annotated[str, StringConstraints(pattern=r"^evt_[0-9a-f]{32}$")]
NotificationId = Annotated[str, StringConstraints(pattern=r"^ntf_[0-9a-f]{32}$")]
CustomerName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
NotificationText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AppointmentStatus(StrEnum):
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"
    COMPLETED = "completed"
    NO_SHOW = "no_show"


class OfferInput(RequestModel):
    service_id: ServiceId
    starts_at: AwareDatetime
    customer_name: CustomerName
    email: EmailStr | None = None


class ConfirmationInput(RequestModel):
    offer_id: OfferId
    confirm: StrictBool


class StatusInput(RequestModel):
    status: AppointmentStatus


class Slot(BaseModel):
    starts_at: AwareDatetime
    ends_at: AwareDatetime


class Availability(BaseModel):
    service_id: str
    timezone: str
    slots: list[Slot]


class ServiceOutput(BaseModel):
    id: str
    name: str
    price: int
    currency: str
    duration_minutes: int


class OfferOutput(Slot):
    offer_id: str
    service_id: str
    service_name: str
    price: int
    currency: str
    expires_at: AwareDatetime


class AppointmentOutput(Slot):
    reference: str
    status: AppointmentStatus
    service_id: str
    service_name: str
    customer_id: int
    customer_name: str
    price: int
    currency: str
    created_at: AwareDatetime
    updated_at: AwareDatetime


class CustomerOutput(BaseModel):
    id: int
    name: str
    email: str | None
    created_at: AwareDatetime


class BlockInput(RequestModel):
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    reason: ShortText


class BlockOutput(Slot):
    id: int
    reason: str
