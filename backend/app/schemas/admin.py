import re
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AwareDatetime, BaseModel, field_validator, model_validator

from ..agents.receptionist import Business, DAYS, FAQ, Service
from .booking import AppointmentOutput, RequestModel

Resolution = Literal["resolved", "pending", "unresolved"]


class KnowledgeOutput(BaseModel):
    business: Business
    services: list[Service]
    faq: list[FAQ]


class BusinessInput(Business, RequestModel):
    @model_validator(mode="after")
    def validate_settings(self):
        if not all(value.strip() for value in (self.name, self.team, self.price_unit, self.emergency_response)):
            raise ValueError("Business name, team, price unit and emergency response are required.")
        if len(self.name) > 120 or not re.fullmatch(r"[A-Z]{3}", self.currency):
            raise ValueError("Use a business name up to 120 characters and a three-letter currency code.")
        if any(day not in DAYS for day in self.working_days) or len(set(self.working_days)) != len(self.working_days):
            raise ValueError("Choose distinct days from Monday through Sunday.")
        if self.opens_at is not None and (
            self.opens_at.tzinfo or self.closes_at.tzinfo or self.opens_at >= self.closes_at
        ):
            raise ValueError("Closing time must be later than opening time on the same day.")
        try:
            ZoneInfo(self.timezone)
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise ValueError("Use a valid IANA timezone such as Asia/Kolkata.") from exc
        return self


class ServicesInput(RequestModel):
    services: list[Service]

    @field_validator("services")
    @classmethod
    def validate_services(cls, items):
        if not items:
            raise ValueError("Keep at least one service.")
        ids = [item.id for item in items]
        if None in ids or len(ids) != len(set(ids)):
            raise ValueError("Every service needs a distinct ID.")
        if any(not item.name.strip() or len(item.name) > 80 or item.duration_minutes > 1440 for item in items):
            raise ValueError("Enter service names up to 80 characters and durations up to 1,440 minutes.")
        return items


class FaqInput(RequestModel):
    faq: list[FAQ]

    @field_validator("faq")
    @classmethod
    def validate_faq(cls, items):
        if any(not item.answer.strip() or not item.phrases or any(not phrase.strip() for phrase in item.phrases)
               for item in items):
            raise ValueError("Each FAQ needs at least one matching phrase and an answer.")
        return items


class TurnLog(BaseModel):
    created_at: AwareDatetime
    transcript: str | None
    response: str | None
    intent: str
    source: str
    mode: str
    elapsed_ms: int
    transcription_ms: int | None
    synthesis_ms: int | None


class ConversationSummary(BaseModel):
    id: str
    opened_at: AwareDatetime
    updated_at: AwareDatetime
    resolution: Resolution
    last_topic: str
    last_mode: str
    turn_count: int
    excerpt: str | None


class ConversationDetail(ConversationSummary):
    turns: list[TurnLog]


class Metrics(BaseModel):
    total_conversations: int
    confirmed_appointments: int
    pending_enquiries: int
    unresolved_conversations: int
    measured_turns: int
    average_response_ms: int | None
    average_transcription_ms: int | None
    average_synthesis_ms: int | None


class Overview(BaseModel):
    metrics: Metrics
    upcoming: list[AppointmentOutput]
    activity: list[ConversationSummary]
    business_name: str
    timezone: str
    transcripts_enabled: bool
