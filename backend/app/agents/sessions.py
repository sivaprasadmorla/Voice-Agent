from collections import OrderedDict
from dataclasses import dataclass, field
from secrets import token_urlsafe
from threading import Lock
from time import monotonic
from typing import TYPE_CHECKING

from ..services.errors import SessionNotFound
from .intents import Route

if TYPE_CHECKING:
    from .appointment_dialogue import BookingDraft


@dataclass
class ConversationSession:
    touched_at: float
    route: Route | None = None
    booking: "BookingDraft | None" = None
    last_language: str | None = None
    knowledge_topics: tuple[str, ...] = ()
    offered_topic: str | None = None
    lock: Lock = field(default_factory=Lock)


class SessionStore:
    def __init__(self, *, capacity: int = 256, idle_seconds: int = 1800):
        self._sessions: OrderedDict[str, ConversationSession] = OrderedDict()
        self._lock = Lock()
        self._capacity = capacity
        self._idle_seconds = idle_seconds

    def _expire(self, now: float) -> None:
        while self._sessions:
            oldest = next(iter(self._sessions.values()))
            if now - oldest.touched_at < self._idle_seconds:
                break
            self._sessions.popitem(last=False)

    def create(self) -> str:
        token = token_urlsafe(24)
        with self._lock:
            now = monotonic()
            self._expire(now)
            if len(self._sessions) == self._capacity:
                self._sessions.popitem(last=False)
            self._sessions[token] = ConversationSession(now)
        return token

    def get(self, token: str) -> ConversationSession:
        with self._lock:
            now = monotonic()
            self._expire(now)
            session = self._sessions.get(token)
            if session is None:
                raise SessionNotFound("This conversation session expired or does not exist. Start a new session.")
            session.touched_at = now
            self._sessions.move_to_end(token)
            return session
