import json
import logging
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from fastapi import APIRouter, HTTPException

from ..agents.receptionist import Receptionist
from ..schemas.admin import (
    BusinessInput, ConversationDetail, ConversationSummary, FaqInput, KnowledgeOutput, Overview, ServicesInput,
)
from ..schemas.knowledge import CallAnswers
from ..services.booking_service import BookingService
from ..services.voice_pipeline import VoicePipeline
from .bookings import Limit, Offset

logger = logging.getLogger(__name__)


def knowledge(receptionist: Receptionist) -> KnowledgeOutput:
    return KnowledgeOutput(
        business=receptionist.business,
        services=[service.model_copy(update={"id": key}) for key, service in receptionist.services.items()],
        faq=list(receptionist.faqs.values()),
    )


def save_knowledge(pipeline: VoicePipeline, section: str, value) -> KnowledgeOutput:
    with pipeline.knowledge_lock:
        current = pipeline.receptionist
        directory = pipeline.knowledge_dir
        try:
            receptionist = Receptionist(
                directory, current.classifier, overrides={section: value}, sessions=current.sessions,
                language=current.language,
                knowledge=current.knowledge,
            )
            bookings = BookingService(
                pipeline.bookings.database, receptionist.business, receptionist.services, clock=pipeline.bookings.clock,
            )
        except ValueError as exc:
            raise HTTPException(422, "The updated knowledge is invalid. Check the service IDs and business settings.") from exc

        temp_path = None
        try:
            with NamedTemporaryFile(dir=directory, suffix=".tmp", mode="w", encoding="utf-8", delete=False) as handle:
                temp_path = Path(handle.name)
                json.dump(value, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
            os.replace(temp_path, directory / f"{section}.json")
        except OSError as exc:
            raise HTTPException(503, "The knowledge file could not be saved. Check its permissions.") from exc
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
        pipeline.activate(receptionist, bookings)
        return knowledge(receptionist)


def admin_routes(pipeline: VoicePipeline) -> APIRouter:
    router = APIRouter(prefix="/admin", tags=["admin"])
    activity = pipeline.activity

    @router.get("/overview")
    def overview() -> Overview:
        return activity.overview(pipeline.bookings)

    @router.get("/conversations")
    def conversations(limit: Limit = 50, offset: Offset = 0) -> list[ConversationSummary]:
        return activity.list(limit=limit, offset=offset)

    @router.get("/conversations/{identifier}")
    def conversation(identifier: str) -> ConversationDetail:
        return activity.detail(identifier)

    @router.get("/knowledge")
    def get_knowledge() -> KnowledgeOutput:
        return knowledge(pipeline.receptionist)

    @router.put("/knowledge/business")
    def business(payload: BusinessInput) -> KnowledgeOutput:
        return save_knowledge(pipeline, "business", payload.model_dump(mode="json"))

    @router.put("/knowledge/services")
    def services(payload: ServicesInput) -> KnowledgeOutput:
        return save_knowledge(pipeline, "services", payload.model_dump(mode="json")["services"])

    @router.put("/knowledge/faq")
    def faq(payload: FaqInput) -> KnowledgeOutput:
        return save_knowledge(pipeline, "faq", payload.model_dump(mode="json")["faq"])

    @router.get("/knowledge/answers")
    def call_answers() -> CallAnswers:
        index = pipeline.receptionist.knowledge
        if index is None:
            raise HTTPException(503, "Semantic knowledge is unavailable.")
        try:
            return index.entries()
        except (OSError, ValueError, KeyError, ImportError) as exc:
            raise HTTPException(503, "The knowledge index could not be read.") from exc

    @router.put("/knowledge/answers")
    def save_call_answers(payload: CallAnswers) -> CallAnswers:
        index = pipeline.receptionist.knowledge
        if index is None or payload.answers and not index.model.ready:
            raise HTTPException(503, "Install the local embedding model before saving call answers. See the project README.")
        try:
            index.replace(payload)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except Exception as exc:
            logger.warning("event=knowledge_index_write_failed error=%s", type(exc).__name__)
            raise HTTPException(503, "The knowledge index could not be updated. The prior answers are still available.") from exc
        return payload

    return router
