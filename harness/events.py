"""Optional structured runtime event observer interface."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable
import uuid


@dataclass(frozen=True)
class RuntimeEvent:
    """Structured runtime observability event with safe metadata."""

    event_type: str
    session_id: str
    timestamp: str
    duration_ms: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


EventObserver = Callable[[RuntimeEvent], None]


class EventBus:
    """Non-intrusive event emitter that never alters runtime control flow."""

    def __init__(
        self,
        session_id: str | None = None,
        observers: list[EventObserver] | None = None,
    ) -> None:
        self.session_id = session_id or uuid.uuid4().hex[:12]
        self._observers: list[EventObserver] = list(observers or [])

    def subscribe(self, observer: EventObserver) -> None:
        self._observers.append(observer)

    def emit(
        self,
        event_type: str,
        duration_ms: float | None = None,
        **metadata: Any,
    ) -> None:
        if not self._observers:
            return
        event = RuntimeEvent(
            event_type=event_type,
            session_id=self.session_id,
            timestamp=datetime.now(timezone.utc).isoformat(),
            duration_ms=round(duration_ms, 2) if duration_ms is not None else None,
            metadata=metadata,
        )
        for observer in list(self._observers):
            try:
                observer(event)
            except Exception:
                # Observers are strictly passive and must never disrupt runtime execution.
                pass
