"""
Core data model.

Knowledge applied here:
- MCP tools carry *annotations* (per the MCP spec) like `readOnlyHint` and
  `destructiveHint` that tell a client/host whether invoking a tool is safe
  to auto-run. RiskLevel below is our concrete stand-in for that idea:
  SAFE ~ readOnlyHint=true (auto-execute), WRITE/DESTRUCTIVE ~ tools a
  well-behaved host should never auto-run without confirmation.
- The Draft object is the "intent" artifact at the center of the
  draft -> approve -> execute pattern. Nothing in the real world happens
  when a Draft is created — it's pure data. This is what makes the gate
  safe: creating a plan can never itself be the dangerous action.
- A finite state machine (DraftState) is used instead of ad-hoc booleans
  (`approved=True/False`) because we need to prevent illegal transitions,
  e.g. EXECUTED -> APPROVED, or approving something already REJECTED.
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
import uuid


class DraftState(str, Enum):
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXECUTED = "executed"
    EXPIRED = "expired"


class RiskLevel(str, Enum):
    SAFE = "safe"                 # read-only -> exposed directly, no gate
    WRITE = "write"                # mutating -> gated, needs 1 approval
    DESTRUCTIVE = "destructive"    # irreversible -> gated, stricter rules


# Which state transitions are legal. Anything not listed here is a bug
# or an attack (e.g. an agent trying to jump PENDING_APPROVAL -> EXECUTED).
LEGAL_TRANSITIONS = {
    DraftState.PENDING_APPROVAL: {DraftState.APPROVED, DraftState.REJECTED, DraftState.EXPIRED},
    DraftState.APPROVED: {DraftState.EXECUTED, DraftState.EXPIRED},
    DraftState.REJECTED: set(),
    DraftState.EXECUTED: set(),
    DraftState.EXPIRED: set(),
}


@dataclass
class Draft:
    tool_name: str
    params: dict
    requested_by: str          # which agent/session proposed this
    risk_level: RiskLevel
    summary: str                # human-readable description of the intent
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    state: DraftState = DraftState.PENDING_APPROVAL
    created_at: datetime = field(default_factory=datetime.utcnow)
    ttl_minutes: int = 30
    reviewer: str | None = None
    review_note: str | None = None
    result: object = None

    def is_expired(self) -> bool:
        return datetime.utcnow() > self.created_at + timedelta(minutes=self.ttl_minutes)

    def transition(self, new_state: DraftState):
        if new_state not in LEGAL_TRANSITIONS[self.state]:
            raise ValueError(
                f"Illegal transition for draft {self.id}: "
                f"{self.state.value} -> {new_state.value}"
            )
        self.state = new_state
