import logging
from datetime import UTC
from hashlib import sha256
from secrets import token_hex
from typing import TYPE_CHECKING

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from ..database.models import Appointment, Conversation, ConversationTurn
from ..database.store import Database, utc_now
from ..schemas.admin import ConversationDetail, ConversationSummary, Metrics, Overview, TurnLog
from ..schemas.booking import AppointmentStatus
from .errors import BookingNotFound, DatabaseBusy

if TYPE_CHECKING:
    from .booking_service import BookingService
    from .voice_pipeline import Turn

logger = logging.getLogger(__name__)


class ActivityLog:
    def __init__(self, database: Database, retain_text: bool):
        self.database = database
        self.retain_text = retain_text

    def record(
        self, session_id: str | None, mode: str, turn: "Turn", elapsed: int,
        transcription: int | None, synthesis: int | None,
    ) -> None:
        key = sha256(session_id.encode()).hexdigest()[:32] if session_id else token_hex(16)
        transcript = turn.transcript if self.retain_text else None
        response = turn.reply.message if self.retain_text else None
        try:
            with self.database.write() as db:
                now = utc_now()
                entry = db.get(Conversation, key)
                if entry is None:
                    entry = Conversation(id=key, opened_at=now, turn_count=0)
                    db.add(entry)
                entry.updated_at = now
                entry.resolution = turn.reply.resolution
                entry.last_topic = turn.reply.intent
                entry.last_mode = mode
                entry.turn_count += 1
                entry.excerpt = transcript[:160] if transcript is not None else None
                db.flush()
                db.add(ConversationTurn(
                    conversation_id=key, created_at=now, transcript=transcript,
                    response=response, intent=turn.reply.intent, source=turn.reply.source, mode=mode,
                    elapsed_ms=elapsed, transcription_ms=transcription, synthesis_ms=synthesis,
                ))
        except (DatabaseBusy, SQLAlchemyError) as exc:
            logger.warning("event=activity_log_unavailable error=%s", type(exc).__name__)

    def _summary(self, item: Conversation) -> ConversationSummary:
        return ConversationSummary(
            id=item.id, opened_at=item.opened_at.replace(tzinfo=UTC), updated_at=item.updated_at.replace(tzinfo=UTC),
            resolution=item.resolution, last_topic=item.last_topic, last_mode=item.last_mode,
            turn_count=item.turn_count, excerpt=item.excerpt if self.retain_text else None,
        )

    def list(self, *, limit: int, offset: int) -> list[ConversationSummary]:
        with self.database.read() as db:
            query = select(Conversation).order_by(Conversation.updated_at.desc(), Conversation.id).limit(limit).offset(offset)
            return [self._summary(row) for row in db.scalars(query)]

    def detail(self, identifier: str) -> ConversationDetail:
        with self.database.read() as db:
            entry = db.get(Conversation, identifier)
            if entry is None:
                raise BookingNotFound("That conversation was not found.")
            query = select(ConversationTurn).where(ConversationTurn.conversation_id == identifier).order_by(ConversationTurn.id)
            turns = [
                TurnLog(
                    created_at=row.created_at.replace(tzinfo=UTC), intent=row.intent, source=row.source, mode=row.mode,
                    transcript=row.transcript if self.retain_text else None,
                    response=row.response if self.retain_text else None, elapsed_ms=row.elapsed_ms,
                    transcription_ms=row.transcription_ms, synthesis_ms=row.synthesis_ms,
                )
                for row in db.scalars(query)
            ]
            return ConversationDetail(**self._summary(entry).model_dump(), turns=turns)

    def overview(self, bookings: "BookingService") -> Overview:
        with self.database.read() as db:
            totals = dict(db.execute(
                select(Conversation.resolution, func.count()).group_by(Conversation.resolution)
            ).tuples().all())
            confirmed = db.scalar(select(func.count()).select_from(Appointment).where(
                Appointment.status == AppointmentStatus.CONFIRMED
            ))
            count, mean, stt, tts = db.execute(select(
                func.count(), func.avg(ConversationTurn.elapsed_ms), func.avg(ConversationTurn.transcription_ms),
                func.avg(ConversationTurn.synthesis_ms),
            ).select_from(ConversationTurn)).one()
            activity = db.scalars(select(Conversation).order_by(Conversation.updated_at.desc()).limit(5)).all()
            appointments = db.scalars(select(Appointment).where(
                Appointment.status == AppointmentStatus.CONFIRMED, Appointment.starts_at >= bookings.clock(),
            ).order_by(Appointment.starts_at).limit(5)).all()
            return Overview(
                metrics=Metrics(
                    total_conversations=sum(totals.values()), confirmed_appointments=confirmed,
                    pending_enquiries=totals.get("pending", 0), unresolved_conversations=totals.get("unresolved", 0),
                    measured_turns=count, average_response_ms=round(mean) if mean is not None else None,
                    average_transcription_ms=round(stt) if stt is not None else None,
                    average_synthesis_ms=round(tts) if tts is not None else None,
                ),
                upcoming=[bookings.appointment_output(item) for item in appointments],
                activity=[self._summary(item) for item in activity], business_name=bookings.business.name,
                timezone=bookings.business.timezone, transcripts_enabled=self.retain_text,
            )
