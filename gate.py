"""
The Gate.

Knowledge applied:
- This is where "draft -> approve -> execute" actually gets wired to real
  functions. For each risky tool we register:
    * its risk level (drives TTL and, in a real system, how many
      approvers are required -- DESTRUCTIVE could require 2 reviewers)
    * a summarizer, so a human sees "DELETE FROM orders WHERE ..." instead
      of a raw params dict
    * the real implementation, which the gate -- and ONLY the gate --
      is allowed to call, and only after checking draft.state == APPROVED
- `execute()` re-checks state at call time rather than trusting a cached
  "already approved" flag passed in by the caller. Never trust the caller
  to tell you the state; ask the source of truth (the approval store).
  This defends against a compromised or confused agent calling execute
  on a stale reference.
"""
from .models import RiskLevel, DraftState
from .approval_store import ApprovalStore
from tools.risky_tools import TOOL_IMPL, TOOL_SUMMARY

# Risk registry: TTL shrinks and (in a real system) required-approver-count
# grows as risk increases. DESTRUCTIVE ops get the shortest approval window.
RISK_REGISTRY = {
    "deploy_service":          (RiskLevel.WRITE, 60),
    "delete_table_rows":       (RiskLevel.DESTRUCTIVE, 15),
    "rotate_prod_credentials": (RiskLevel.DESTRUCTIVE, 15),
}


class Gate:
    def __init__(self, store: ApprovalStore):
        self.store = store

    def draft(self, tool_name: str, params: dict, requested_by: str):
        if tool_name not in RISK_REGISTRY:
            raise ValueError(f"'{tool_name}' is not a registered risky tool")
        risk_level, ttl = RISK_REGISTRY[tool_name]
        summary = TOOL_SUMMARY[tool_name](params)
        return self.store.create(
            tool_name=tool_name, params=params, requested_by=requested_by,
            risk_level=risk_level, summary=summary, ttl_minutes=ttl,
        )

    def execute(self, draft_id: str, requested_by: str):
        draft = self.store.get(draft_id)

        if draft.state != DraftState.APPROVED:
            # This is the actual enforcement point. No matter who calls
            # execute(), or when, an un-approved draft simply cannot run.
            self.store.block(
                draft_id,
                reason=(f"execute() denied: draft is '{draft.state.value}', "
                        f"not 'approved' (requested by {requested_by})"),
            )
            raise PermissionError(
                f"Draft {draft_id} is not approved (state={draft.state.value}). "
                f"A human reviewer must approve it first."
            )

        fn = TOOL_IMPL[draft.tool_name]
        result = fn(**draft.params)
        self.store.mark_executed(draft_id, result)
        return result
