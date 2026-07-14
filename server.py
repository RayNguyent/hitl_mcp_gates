"""
Agent-facing tool registry (simulating what an MCP server exposes to a
client/LLM agent via tools/list and tools/call).

Knowledge applied (tool exposure pattern #1 - the core of this project):
- Safe tools are exposed 1:1: calling the tool IS the action.
- Risky tools are NEVER exposed 1:1. Instead the agent only ever sees:
    draft_<tool>(params)   -> creates a Draft, returns id + summary
    list_pending_drafts()  -> visibility into the queue
    execute_draft(id)      -> attempts to run it (gate re-checks approval)
  The real `deploy_service`, `delete_table_rows`, etc. are not reachable
  through this registry at all -- there is no code path from
  AgentToolRegistry to tools/risky_tools.py that skips the Gate.
- Crucially, `approve_draft` / `reject_draft` are ABSENT from this
  registry. An LLM agent -- however it's prompted, including via
  injected instructions in tool results -- has no tool call available to
  it that grants approval. That capability only exists in
  human_review.py, wired to a completely separate entry point (e.g. a
  CLI, a Slack approval bot, an internal admin panel) that a human, not
  the model, drives.
- In real MCP terms, this maps to: tool annotations describe intent
  (`readOnlyHint`), but you should not rely on annotations alone for
  enforcement -- the host/gateway must structurally prevent the model
  from ever being offered the dangerous tool, or from completing it
  without going through the approval side-channel. This is often
  implemented as an MCP *gateway/proxy* that mutates the tool list a
  downstream server advertises before it reaches the agent.
"""
from core.audit import AuditLog
from core.approval_store import ApprovalStore
from core.gate import Gate
from tools import safe_tools


class AgentToolRegistry:
    """This is the only object the agent/LLM ever talks to."""

    def __init__(self, audit: AuditLog, store: ApprovalStore):
        self.gate = Gate(store)
        self.store = store
        # Safe tools: name -> callable, invoked directly, no gate.
        self._safe_tools = {
            "get_table_row_count": safe_tools.get_table_row_count,
            "list_users": safe_tools.list_users,
        }

    def list_tools(self) -> list[str]:
        from core.gate import RISK_REGISTRY
        risky = [f"draft_{name}" for name in RISK_REGISTRY]
        return list(self._safe_tools) + risky + ["list_pending_drafts", "execute_draft"]

    def call_tool(self, name: str, args: dict, caller: str = "agent"):
        if name in self._safe_tools:
            return self._safe_tools[name](**args)

        if name == "list_pending_drafts":
            return [
                {"id": d.id, "tool": d.tool_name, "summary": d.summary, "state": d.state.value}
                for d in self.store.list_pending()
            ]

        if name == "execute_draft":
            return self.gate.execute(args["draft_id"], requested_by=caller)

        if name.startswith("draft_"):
            tool_name = name[len("draft_"):]
            draft = self.gate.draft(tool_name, args, requested_by=caller)
            return {
                "draft_id": draft.id,
                "state": draft.state.value,
                "summary": draft.summary,
                "message": "Awaiting human approval. Call list_pending_drafts or "
                           "wait, then execute_draft once approved.",
            }

        raise ValueError(f"Unknown or unexposed tool: '{name}'")
