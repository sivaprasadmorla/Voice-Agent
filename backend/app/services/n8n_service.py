import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from secrets import compare_digest, token_hex, token_urlsafe
from typing import Callable
from urllib.parse import urlsplit

import httpx
from pydantic import ValidationError
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from ..database.models import AutomationAttempt, NotificationJob, NotificationReceipt
from ..database.store import Database, utc_now
from ..schemas.automation import AttemptOutput, DeliveryAck, JobOutput, NotificationOutput, ReceiptInput
from .errors import BookingConflict, BookingNotFound

logger = logging.getLogger(__name__)
MAX_FAILURES = 5
CLAIM_LEASE = timedelta(seconds=45)
POLL_SECONDS = 2


@dataclass(frozen=True)
class Claim:
    event_id: str
    token: str
    payload: dict


class N8nService:
    def __init__(
        self, database: Database, webhook_url: str = "", secret: str = "", *,
        clock: Callable[[], datetime] = utc_now, transport: httpx.BaseTransport | None = None,
    ):
        self.database = database
        self.webhook_url = webhook_url
        self.secret = secret
        self.clock = clock
        self.transport = transport
        if webhook_url:
            url = urlsplit(webhook_url)
            if (url.scheme not in {"http", "https"} or url.hostname not in {"localhost", "127.0.0.1", "::1"}
                    or url.username or url.password):
                raise ValueError("VOICEDESK_N8N_WEBHOOK_URL must point to the local n8n instance.")

    @property
    def configured(self) -> bool:
        return bool(self.webhook_url and self.secret)

    def authorized(self, provided: str) -> bool:
        return bool(self.secret) and compare_digest(self.secret.encode(), provided.encode())

    def receive(self, receipt: ReceiptInput) -> DeliveryAck:
        with self.database.write() as db:
            existing = db.get(NotificationReceipt, receipt.event_id)
            if existing is not None:
                return DeliveryAck(event_id=existing.event_id, notification_id=existing.notification_id)
            job = db.get(NotificationJob, receipt.event_id)
            if job is None:
                raise BookingNotFound("No job matches that notification event.")
            if job.status != "sending":
                raise BookingConflict("This notification is not awaiting a receipt.")
            notification = NotificationReceipt(
                event_id=receipt.event_id, notification_id=f"ntf_{token_hex(16)}",
                title=receipt.title, message=receipt.message, created_at=self.clock(),
            )
            db.add(notification)
            return DeliveryAck(event_id=notification.event_id, notification_id=notification.notification_id)

    def _claim(self) -> Claim | None:
        with self.database.write() as db:
            now = self.clock()
            job = db.scalar(
                select(NotificationJob).where(or_(
                    and_(NotificationJob.status == "pending", NotificationJob.next_attempt_at <= now),
                    and_(NotificationJob.status == "sending", NotificationJob.lease_until <= now),
                )).order_by(NotificationJob.next_attempt_at, NotificationJob.event_id).limit(1)
            )
            if job is None:
                return None
            if job.status == "sending":
                receipt = db.get(NotificationReceipt, job.event_id)
                self._finish_job(db, job, now, "receipt_recovered" if receipt else "delivery_lease_expired", receipt is not None)
                return None
            job.status = "sending"
            job.claim_token = token_urlsafe(24)
            job.lease_until = now + CLAIM_LEASE
            job.attempts += 1
            job.updated_at = now
            return Claim(job.event_id, job.claim_token, job.payload)

    def _finish_job(self, db: Session, job: NotificationJob, now: datetime, detail: str, delivered: bool) -> None:
        job.claim_token = job.lease_until = None
        job.updated_at = now
        if delivered:
            job.status = "delivered"
            result = "delivered"
        else:
            job.failures += 1
            exhausted = job.failures >= MAX_FAILURES
            job.status = "failed" if exhausted else "pending"
            result = "failed" if exhausted else "retrying"
            job.next_attempt_at = now + timedelta(seconds=5 * 2 ** (job.failures - 1))
        db.add(AutomationAttempt(
            event_id=job.event_id, number=job.attempts, status=result, detail=detail, timestamp=now,
        ))

    def dispatch_one(self) -> bool:
        if not self.configured:
            return False
        claim = self._claim()
        if claim is None:
            return False
        ack = None
        try:
            with httpx.Client(timeout=5.0, trust_env=False, transport=self.transport) as client:
                response = client.post(self.webhook_url, json=claim.payload, headers={
                    "X-VoiceDesk-Secret": self.secret, "Idempotency-Key": claim.event_id,
                })
                response.raise_for_status()
                ack = DeliveryAck.model_validate_json(response.content)
                detail = "missing_or_mismatched_receipt"
        except httpx.HTTPStatusError as exc:
            detail = f"http_{exc.response.status_code}"
        except (httpx.HTTPError, ValidationError, ValueError) as exc:
            detail = type(exc).__name__
        with self.database.write() as db:
            job = db.get(NotificationJob, claim.event_id)
            if job is None or job.claim_token != claim.token:
                return True
            receipt = db.get(NotificationReceipt, claim.event_id)
            if receipt is not None:
                detail = (
                    "receipt_acknowledged"
                    if ack and (ack.event_id, ack.notification_id) == (receipt.event_id, receipt.notification_id)
                    else "receipt_recovered"
                )
            self._finish_job(db, job, self.clock(), detail, receipt is not None)
        return True

    async def run(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            try:
                await asyncio.to_thread(self.dispatch_one)
            except Exception as exc:
                logger.error("event=n8n_dispatch_failed error=%s", type(exc).__name__)
            try:
                await asyncio.wait_for(stop.wait(), timeout=POLL_SECONDS)
            except TimeoutError:
                pass

    def retry(self, event_id: str) -> JobOutput:
        with self.database.write() as db:
            job = db.get(NotificationJob, event_id)
            if job is None:
                raise BookingNotFound("No job matches that notification event.")
            if job.status != "failed":
                raise BookingConflict("Only failed notification jobs can be retried manually.")
            now = self.clock()
            job.status, job.failures, job.next_attempt_at, job.updated_at = "pending", 0, now, now
            return self._job(job)

    @staticmethod
    def _job(job: NotificationJob) -> JobOutput:
        return JobOutput(
            event_id=job.event_id, booking_reference=job.booking_reference, status=job.status,
            attempts=job.attempts, next_attempt_at=job.next_attempt_at.replace(tzinfo=UTC),
        )

    def jobs(self, *, limit: int, offset: int) -> list[JobOutput]:
        with self.database.read() as db:
            query = select(NotificationJob).order_by(NotificationJob.created_at.desc()).limit(limit).offset(offset)
            return [self._job(job) for job in db.scalars(query)]

    def attempts(self, *, limit: int, offset: int) -> list[AttemptOutput]:
        with self.database.read() as db:
            query = select(AutomationAttempt).order_by(AutomationAttempt.id.desc()).limit(limit).offset(offset)
            return [
                AttemptOutput(event_id=row.event_id, number=row.number, status=row.status,
                              detail=row.detail, timestamp=row.timestamp.replace(tzinfo=UTC))
                for row in db.scalars(query)
            ]

    def notifications(self, *, limit: int, offset: int) -> list[NotificationOutput]:
        with self.database.read() as db:
            query = select(NotificationReceipt).order_by(NotificationReceipt.created_at.desc()).limit(limit).offset(offset)
            return [
                NotificationOutput(event_id=row.event_id, notification_id=row.notification_id, title=row.title,
                                   message=row.message, created_at=row.created_at.replace(tzinfo=UTC))
                for row in db.scalars(query)
            ]
