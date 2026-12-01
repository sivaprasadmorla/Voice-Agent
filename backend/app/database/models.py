from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    email: Mapped[str | None] = mapped_column(String(254), unique=True)
    created_at: Mapped[datetime]


class BookingOffer(Base):
    __tablename__ = "booking_offers"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    service_id: Mapped[str] = mapped_column(String(80))
    service_name: Mapped[str] = mapped_column(String(80))
    price: Mapped[int]
    currency: Mapped[str] = mapped_column(String(8))
    customer_name: Mapped[str] = mapped_column(String(80))
    email: Mapped[str | None] = mapped_column(String(254))
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime]
    expires_at: Mapped[datetime] = mapped_column(index=True)


class Appointment(Base):
    __tablename__ = "appointments"
    __table_args__ = (Index("ix_appointments_interval", "status", "starts_at", "ends_at"),)

    reference: Mapped[str] = mapped_column(String(24), primary_key=True)
    offer_id: Mapped[str] = mapped_column(ForeignKey("booking_offers.id"), unique=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True)
    customer_name: Mapped[str] = mapped_column(String(80))
    service_id: Mapped[str] = mapped_column(String(80))
    service_name: Mapped[str] = mapped_column(String(80))
    price: Mapped[int]
    currency: Mapped[str] = mapped_column(String(8))
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime]
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]


class SlotBlock(Base):
    __tablename__ = "slot_blocks"

    id: Mapped[int] = mapped_column(primary_key=True)
    starts_at: Mapped[datetime] = mapped_column(index=True)
    ends_at: Mapped[datetime]
    reason: Mapped[str] = mapped_column(String(120))


class NotificationJob(Base):
    __tablename__ = "notification_jobs"
    __table_args__ = (Index("ix_notification_due", "status", "next_attempt_at"),)

    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    booking_reference: Mapped[str] = mapped_column(ForeignKey("appointments.reference"), unique=True)
    payload: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16))
    attempts: Mapped[int]
    failures: Mapped[int]
    next_attempt_at: Mapped[datetime]
    claim_token: Mapped[str | None] = mapped_column(String(32))
    lease_until: Mapped[datetime | None]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]


class AutomationAttempt(Base):
    __tablename__ = "automation_attempts"
    __table_args__ = (UniqueConstraint("event_id", "number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[str] = mapped_column(ForeignKey("notification_jobs.event_id"), index=True)
    number: Mapped[int]
    status: Mapped[str] = mapped_column(String(16))
    detail: Mapped[str] = mapped_column(String(120))
    timestamp: Mapped[datetime] = mapped_column(DateTime, index=True)


class NotificationReceipt(Base):
    __tablename__ = "notification_receipts"

    event_id: Mapped[str] = mapped_column(ForeignKey("notification_jobs.event_id"), primary_key=True)
    notification_id: Mapped[str] = mapped_column(String(36), unique=True)
    title: Mapped[str] = mapped_column(String(120))
    message: Mapped[str] = mapped_column(String(1000))
    created_at: Mapped[datetime]


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    opened_at: Mapped[datetime]
    updated_at: Mapped[datetime] = mapped_column(index=True)
    resolution: Mapped[str] = mapped_column(String(16), index=True)
    last_topic: Mapped[str] = mapped_column(String(24))
    last_mode: Mapped[str] = mapped_column(String(12))
    turn_count: Mapped[int]
    excerpt: Mapped[str | None] = mapped_column(String(160))


class ConversationTurn(Base):
    __tablename__ = "conversation_turns"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), index=True)
    created_at: Mapped[datetime]
    transcript: Mapped[str | None]
    response: Mapped[str | None]
    intent: Mapped[str] = mapped_column(String(24))
    source: Mapped[str] = mapped_column(String(12))
    mode: Mapped[str] = mapped_column(String(12))
    elapsed_ms: Mapped[int]
    transcription_ms: Mapped[int | None]
    synthesis_ms: Mapped[int | None]
