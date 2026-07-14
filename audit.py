"""
Append-only audit log.

Knowledge applied:
- Every gate design needs a tamper-evident, append-only record of who
  drafted, who approved/rejected, and who executed what. This is the
  piece that turns "the human clicked approve" into something you can
  show an auditor or a postmortem six months later.
- We separate the audit event *from* the Draft object itself: the Draft
  is mutable working state; the audit log is the immutable history of
  everything that ever happened to it.
"""
from dataclasses import dataclass, field
from datetime import datetime
import json


@dataclass
class AuditEvent:
    draft_id: str
    tool_name: str
    event: str          # "drafted" | "approved" | "rejected" | "executed" | "expired" | "blocked"
    actor: str           # who triggered this event
    detail: str = ""
    timestamp: datetime = field(default_factory=datetime.utcnow)

    def to_line(self) -> str:
        return json.dumps({
            "ts": self.timestamp.isoformat(),
            "draft_id": self.draft_id,
            "tool": self.tool_name,
            "event": self.event,
            "actor": self.actor,
            "detail": self.detail,
        })


class AuditLog:
    def __init__(self):
        self._events: list[AuditEvent] = []

    def record(self, **kwargs) -> AuditEvent:
        ev = AuditEvent(**kwargs)
        self._events.append(ev)
        print(f"[AUDIT] {ev.to_line()}")
        return ev

    def all(self) -> list[AuditEvent]:
        return list(self._events)
