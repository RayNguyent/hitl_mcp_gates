"""
Approval store: the single source of truth for draft state.

Knowledge applied:
- This is the "gate" itself. Both the agent-facing tool registry and the
  human-facing review channel talk to the *same* store, but through
  different, narrower interfaces (see server.py vs human_review.py).
  That split -- one shared source of truth, two asymmetric access
  surfaces -- is the actual mechanism that makes human-in-the-loop
  enforceable rather than just a convention the agent is trusted to obey.
- approve()/reject() are only ever called from the human channel in this
  project. The store doesn't *technically* care who calls it (a real
  system would add auth/identity checks here), but the point is that the
  agent's tool registry (server.py) simply never wires these methods up
  to anything the model can call.
- expire_stale() models TTL: an approval that sits un-executed for too
  long should not remain valid forever (systems drift, the human context
  that justified approval may no longer hold).
"""
from .models import Draft, DraftState, RiskLevel
from .audit import AuditLog


class ApprovalStore:
    def __init__(self, audit: AuditLog):
        self._drafts: dict[str, Draft] = {}
        self._audit = audit

    def create(self, tool_name: str, params: dict, requested_by: str,
               risk_level: RiskLevel, summary: str, ttl_minutes: int = 30) -> Draft:
        draft = Draft(
            tool_name=tool_name, params=params, requested_by=requested_by,
            risk_level=risk_level, summary=summary, ttl_minutes=ttl_minutes,
        )
        self._drafts[draft.id] = draft
        self._audit.record(draft_id=draft.id, tool_name=tool_name, event="drafted",
                            actor=requested_by, detail=summary)
        return draft

    def get(self, draft_id: str) -> Draft:
        if draft_id not in self._drafts:
            raise KeyError(f"No such draft: {draft_id}")
        draft = self._drafts[draft_id]
        if draft.state == DraftState.PENDING_APPROVAL and draft.is_expired():
            draft.transition(DraftState.EXPIRED)
            self._audit.record(draft_id=draft.id, tool_name=draft.tool_name,
                                event="expired", actor="system")
        return draft

    def list_pending(self) -> list[Draft]:
        return [d for d in self._drafts.values()
                if self.get(d.id).state == DraftState.PENDING_APPROVAL]

    # --- Human-channel-only operations ---
    def approve(self, draft_id: str, reviewer: str, note: str = "") -> Draft:
        draft = self.get(draft_id)
        draft.transition(DraftState.APPROVED)
        draft.reviewer = reviewer
        draft.review_note = note
        self._audit.record(draft_id=draft_id, tool_name=draft.tool_name,
                            event="approved", actor=reviewer, detail=note)
        return draft

    def reject(self, draft_id: str, reviewer: str, note: str = "") -> Draft:
        draft = self.get(draft_id)
        draft.transition(DraftState.REJECTED)
        draft.reviewer = reviewer
        draft.review_note = note
        self._audit.record(draft_id=draft_id, tool_name=draft.tool_name,
                            event="rejected", actor=reviewer, detail=note)
        return draft

    # --- Execution-side operation ---
    def mark_executed(self, draft_id: str, result) -> Draft:
        draft = self.get(draft_id)
        draft.transition(DraftState.EXECUTED)
        draft.result = result
        self._audit.record(draft_id=draft_id, tool_name=draft.tool_name,
                            event="executed", actor="system", detail=str(result))
        return draft

    def block(self, draft_id: str, reason: str):
        draft = self._drafts.get(draft_id)
        tool = draft.tool_name if draft else "unknown"
        self._audit.record(draft_id=draft_id, tool_name=tool, event="blocked",
                            actor="system", detail=reason)
