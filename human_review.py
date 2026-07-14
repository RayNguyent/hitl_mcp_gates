"""
Human review channel.

Knowledge applied:
- This is a physically separate interface from AgentToolRegistry. In a
  real deployment this would be its own MCP server/tool exposed only to
  a trusted client (an internal admin CLI, a Slack app with an
  interactive "Approve/Reject" button, a small internal web UI) that a
  human operates -- never mounted into the same client/session as the
  LLM agent.
- Because it's a different object entirely (not just different methods
  on the same class), there is no way for prompt injection, a jailbreak,
  or agent misbehavior to reach approve()/reject() -- those code paths
  simply don't exist in the agent's process/tool space.
"""
from core.approval_store import ApprovalStore


class HumanReviewChannel:
    def __init__(self, store: ApprovalStore):
        self.store = store

    def list_pending(self):
        return self.store.list_pending()

    def approve(self, draft_id: str, reviewer: str, note: str = ""):
        return self.store.approve(draft_id, reviewer, note)

    def reject(self, draft_id: str, reviewer: str, note: str = ""):
        return self.store.reject(draft_id, reviewer, note)
