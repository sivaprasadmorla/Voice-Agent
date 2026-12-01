from enum import StrEnum
from typing import Protocol

from pydantic import BaseModel, ConfigDict


class Intent(StrEnum):
    GREETING = "greeting"
    HOURS = "hours"
    SERVICES = "services"
    FAQ = "faq"
    APPOINTMENT = "appointment"
    ESCALATION = "escalation"
    MEDICAL = "medical"
    EMERGENCY = "emergency"
    UNSUPPORTED = "unsupported"


class Route(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    intent: Intent
    keys: tuple[str, ...]


class IntentClassifier(Protocol):
    def classify(
        self,
        message: str,
        *,
        services: dict[str, list[str]],
        faqs: dict[str, list[str]],
        previous: Route | None,
    ) -> Route | None: ...
