from datetime import UTC, date, datetime, time, timedelta
from secrets import token_hex, token_urlsafe
from typing import TYPE_CHECKING, Callable
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..database.models import Appointment, BookingOffer, Customer, NotificationJob, NotificationReceipt, SlotBlock
from ..database.store import Database, utc_now
from ..schemas.automation import BookingEvent
from ..schemas.booking import (
    AppointmentOutput, AppointmentStatus, Availability, BlockInput, BlockOutput,
    CustomerOutput, OfferInput, OfferOutput, ServiceOutput, Slot,
)
from .errors import BookingConflict, BookingExpired, BookingInvalid, BookingNotFound

if TYPE_CHECKING:
    from ..agents.receptionist import Business, Service

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
SLOT_STEP = timedelta(minutes=15)
OFFER_DURATION = timedelta(minutes=10)


def as_utc(value: datetime) -> datetime:
    if value.utcoffset() is None:
        raise BookingInvalid("An appointment time must include its UTC offset.")
    try:
        return value.astimezone(UTC).replace(tzinfo=None)
    except (ValueError, OverflowError) as exc:
        raise BookingInvalid("The supplied timestamp is outside the supported datetime range.") from exc


class BookingService:
    def __init__(
        self, database: Database, business: "Business", services: "dict[str, Service]",
        *, clock: Callable[[], datetime] = utc_now,
    ):
        self.database = database
        self.business = business
        self.services = services
        self.zone = ZoneInfo(business.timezone)
        self.clock = clock
        if not business.public_information_only and (
            business.opens_at.tzinfo or business.closes_at.tzinfo or business.opens_at >= business.closes_at
        ):
            raise ValueError("Configure same-day opening and closing times in the business timezone.")

    def local(self, utc: datetime) -> datetime:
        return utc.replace(tzinfo=UTC).astimezone(self.zone)

    def _service(self, service_id: str) -> "Service":
        service = self.services.get(service_id)
        if service is None:
            raise BookingNotFound("That service is unavailable.")
        return service

    def service_list(self) -> list[ServiceOutput]:
        return [
            ServiceOutput(
                id=key, name=service.name, duration_minutes=service.duration_minutes,
                price=service.price, currency=self.business.currency,
            )
            for key, service in self.services.items()
        ]

    def _window(self, day: date) -> tuple[datetime, datetime] | None:
        if self.business.public_information_only or WEEKDAYS[day.weekday()] not in self.business.working_days:
            return None
        return (
            as_utc(datetime.combine(day, self.business.opens_at, self.zone)),
            as_utc(datetime.combine(day, self.business.closes_at, self.zone)),
        )

    def _occupied(self, db: Session, start: datetime, end: datetime) -> list[tuple[datetime, datetime]]:
        appointments = db.execute(
            select(Appointment.starts_at, Appointment.ends_at).where(
                Appointment.status != AppointmentStatus.CANCELLED,
                Appointment.starts_at < end, Appointment.ends_at > start,
            )
        ).tuples().all()
        blocks = db.execute(
            select(SlotBlock.starts_at, SlotBlock.ends_at).where(
                SlotBlock.starts_at < end, SlotBlock.ends_at > start,
            )
        ).tuples().all()
        return [*appointments, *blocks]

    def _validate_interval(self, start: datetime, end: datetime, now: datetime) -> None:
        if start <= now:
            raise BookingInvalid("Choose an appointment time in the future.")
        local_start = self.local(start)
        window = self._window(local_start.date())
        if window is None:
            raise BookingInvalid("The clinic is closed on that date.")
        opening, closing = window
        if end <= start or start < opening or end > closing:
            raise BookingInvalid("The entire appointment or block must fit inside business hours.")
        if (start - opening) % SLOT_STEP:
            raise BookingInvalid("Select a start time on the 15-minute booking grid.")

    def _require_open(self, db: Session, start: datetime, end: datetime) -> None:
        if self._occupied(db, start, end):
            raise BookingConflict("That time is no longer available. Choose a different slot.")

    def availability(self, service_id: str, day: date) -> Availability:
        duration = timedelta(minutes=self._service(service_id).duration_minutes)
        now = self.clock()
        if day < self.local(now).date():
            raise BookingInvalid("Choose today or a future date in the clinic timezone.")
        result = Availability(service_id=service_id, timezone=self.business.timezone, slots=[])
        window = self._window(day)
        if window is None:
            return result
        start, closing = window
        with self.database.read() as db:
            busy = self._occupied(db, start, closing)
        while start < closing and closing - start >= duration:
            end = start + duration
            if start > now and not any(start < busy_end and end > busy_start for busy_start, busy_end in busy):
                result.slots.append(Slot(starts_at=self.local(start), ends_at=self.local(end)))
            start += SLOT_STEP
        return result

    def offer(self, request: OfferInput) -> OfferOutput:
        service = self._service(request.service_id)
        start = as_utc(request.starts_at)
        try:
            end = start + timedelta(minutes=service.duration_minutes)
        except OverflowError as exc:
            raise BookingInvalid("The appointment duration exceeds the supported datetime range.") from exc
        with self.database.write() as db:
            now = self.clock()
            self._validate_interval(start, end, now)
            self._require_open(db, start, end)
            existing_offers = select(Appointment.offer_id)
            db.execute(delete(BookingOffer).where(
                BookingOffer.expires_at < now - timedelta(days=1), BookingOffer.id.not_in(existing_offers),
            ))
            offer = BookingOffer(
                id=token_urlsafe(24), service_id=request.service_id, service_name=service.name,
                price=service.price, currency=self.business.currency, customer_name=request.customer_name,
                email=request.email.casefold() if request.email else None,
                starts_at=start, ends_at=end, expires_at=now + OFFER_DURATION,
            )
            db.add(offer)
        return OfferOutput(
            offer_id=offer.id, service_id=offer.service_id, service_name=offer.service_name,
            price=offer.price, currency=offer.currency, starts_at=self.local(start),
            ends_at=self.local(end), expires_at=self.local(offer.expires_at),
        )

    def confirm(self, offer_id: str, *, confirmed: bool) -> AppointmentOutput:
        if confirmed is not True:
            raise BookingInvalid("Explicit confirmation is required to create the appointment.")
        with self.database.write() as db:
            existing = db.scalar(select(Appointment).where(Appointment.offer_id == offer_id))
            if existing is not None:
                return self.appointment_output(existing)
            offer = db.get(BookingOffer, offer_id)
            if offer is None:
                raise BookingNotFound("The booking offer was not found.")
            now = self.clock()
            if offer.expires_at <= now:
                raise BookingExpired("The booking offer expired. Check availability and request a new offer.")
            service = self.services.get(offer.service_id)
            if service is None or (
                service.name, service.price, service.duration_minutes, self.business.currency
            ) != (offer.service_name, offer.price, (offer.ends_at - offer.starts_at).total_seconds() // 60, offer.currency):
                raise BookingConflict("Service details changed. Request a new offer.")
            self._validate_interval(offer.starts_at, offer.ends_at, now)
            self._require_open(db, offer.starts_at, offer.ends_at)

            customer = db.scalar(select(Customer).where(Customer.email == offer.email)) if offer.email else None
            if customer is None:
                customer = Customer(name=offer.customer_name, email=offer.email, created_at=now)
                db.add(customer)
                db.flush()
            reference = f"VD-{token_hex(6).upper()}"
            while db.get(Appointment, reference) is not None:
                reference = f"VD-{token_hex(6).upper()}"
            appointment = Appointment(
                reference=reference, offer_id=offer.id, customer_id=customer.id, customer_name=offer.customer_name,
                service_id=offer.service_id, service_name=offer.service_name, price=offer.price, currency=offer.currency,
                starts_at=offer.starts_at, ends_at=offer.ends_at, status=AppointmentStatus.CONFIRMED,
                created_at=now, updated_at=now,
            )
            db.add(appointment)
            db.flush()
            event = BookingEvent(
                event_id=f"evt_{token_hex(16)}", booking_reference=reference, business_name=self.business.name,
                service_name=offer.service_name, starts_at=self.local(offer.starts_at),
                ends_at=self.local(offer.ends_at), timezone=self.business.timezone,
            )
            db.add(NotificationJob(
                event_id=event.event_id, booking_reference=reference, payload=event.model_dump(mode="json"),
                status="pending", attempts=0, failures=0, next_attempt_at=now, created_at=now, updated_at=now,
            ))
            return self.appointment_output(appointment)

    def appointment_output(self, entry: Appointment) -> AppointmentOutput:
        return AppointmentOutput(
            reference=entry.reference, status=entry.status, customer_id=entry.customer_id,
            customer_name=entry.customer_name, service_id=entry.service_id, service_name=entry.service_name,
            price=entry.price, currency=entry.currency, starts_at=self.local(entry.starts_at),
            ends_at=self.local(entry.ends_at), created_at=self.local(entry.created_at), updated_at=self.local(entry.updated_at),
        )

    def get(self, reference: str) -> AppointmentOutput:
        with self.database.read() as db:
            entry = db.get(Appointment, reference)
            if entry is None:
                raise BookingNotFound("No appointment matches that reference.")
            return self.appointment_output(entry)

    def list_appointments(
        self, *, day: date | None, status: AppointmentStatus | None, limit: int, offset: int,
    ) -> list[AppointmentOutput]:
        query = select(Appointment).order_by(Appointment.starts_at, Appointment.reference).limit(limit).offset(offset)
        if status is not None:
            query = query.where(Appointment.status == status)
        if day is not None:
            start = as_utc(datetime.combine(day, time.min, self.zone))
            end = as_utc(datetime.combine(day, time.max, self.zone))
            query = query.where(Appointment.starts_at >= start, Appointment.starts_at <= end)
        with self.database.read() as db:
            return [self.appointment_output(entry) for entry in db.scalars(query)]

    def update_status(self, reference: str, status: AppointmentStatus) -> AppointmentOutput:
        with self.database.write() as db:
            entry = db.get(Appointment, reference)
            if entry is None:
                raise BookingNotFound("No appointment matches that reference.")
            if entry.status == status:
                return self.appointment_output(entry)
            if entry.status != AppointmentStatus.CONFIRMED or status == AppointmentStatus.CONFIRMED:
                raise BookingConflict("That appointment status change is unavailable.")
            now = self.clock()
            if status in (AppointmentStatus.COMPLETED, AppointmentStatus.NO_SHOW) and entry.ends_at > now:
                raise BookingInvalid("The appointment must end before marking it completed or a no-show.")
            entry.status = status
            entry.updated_at = now
            if status == AppointmentStatus.CANCELLED:
                job = db.scalar(select(NotificationJob).where(NotificationJob.booking_reference == reference))
                if job and job.status != "delivered" and db.get(NotificationReceipt, job.event_id) is None:
                    job.status, job.claim_token, job.lease_until, job.updated_at = "cancelled", None, None, now
            return self.appointment_output(entry)

    def customers(self, *, limit: int, offset: int) -> list[CustomerOutput]:
        query = select(Customer).order_by(Customer.id.desc()).limit(limit).offset(offset)
        with self.database.read() as db:
            return [
                CustomerOutput(id=c.id, name=c.name, email=c.email, created_at=self.local(c.created_at))
                for c in db.scalars(query)
            ]

    def create_block(self, request: BlockInput) -> BlockOutput:
        start, end = as_utc(request.starts_at), as_utc(request.ends_at)
        with self.database.write() as db:
            self._validate_interval(start, end, self.clock())
            self._require_open(db, start, end)
            block = SlotBlock(starts_at=start, ends_at=end, reason=request.reason)
            db.add(block)
            db.flush()
            return self._block(block)

    def _block(self, block: SlotBlock) -> BlockOutput:
        return BlockOutput(id=block.id, reason=block.reason,
                           starts_at=self.local(block.starts_at), ends_at=self.local(block.ends_at))

    def blocks(self, *, limit: int, offset: int) -> list[BlockOutput]:
        with self.database.read() as db:
            query = select(SlotBlock).order_by(SlotBlock.starts_at, SlotBlock.id).limit(limit).offset(offset)
            return [self._block(entry) for entry in db.scalars(query)]

    def remove_block(self, block_id: int) -> None:
        with self.database.write() as db:
            block = db.get(SlotBlock, block_id)
            if block is None:
                raise BookingNotFound("The slot block was not found.")
            db.delete(block)
