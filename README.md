# MCP Human-in-the-Loop Gate: draft → approve → execute

A minimal, runnable project demonstrating how to gate risky/write actions
behind mandatory human approval when an LLM agent is calling tools over
something like MCP (Model Context Protocol).

```
python3 demo.py
```

## The problem this solves

An agent with MCP tools can, in principle, call anything it's given: read
a table, but also `DELETE FROM`, deploy to prod, rotate credentials. Two
different failure modes make that dangerous:

1. **Model error** — a plausible-sounding but wrong plan gets executed
   with no checkpoint.
2. **Prompt injection** — content the agent reads (a webpage, a ticket,
   a tool result) contains instructions telling it to take a harmful
   action, and the agent complies because it can't always tell
   instructions-in-data from instructions-from-its-operator.

Human-in-the-loop (HITL) gating doesn't try to make the model more
careful. It removes the *capability* to cause harm unilaterally, by
making the dangerous action require a second signal that only a human can
provide.

## The core pattern: draft → approve → execute

| Phase | Who acts | Side effects | Code |
|---|---|---|---|
| **Draft** | Agent | None. Pure data — a proposed `(tool, params)` pair | `Gate.draft()` |
| **Approve/Reject** | Human only | Changes state, still no side effects | `HumanReviewChannel` |
| **Execute** | Agent triggers, gate enforces | The real, possibly irreversible action | `Gate.execute()` |

The key design decision is **where the enforcement lives**. It's tempting
to put the check in the agent's prompt ("always ask before deleting
data"). That's a suggestion, not a control — models don't reliably follow
it under adversarial input. Here, enforcement lives in `Gate.execute()`,
which re-reads state from `ApprovalStore` every time and physically
raises `PermissionError` if it isn't `APPROVED`. The agent's cooperation
isn't required for the gate to hold.

## Tool exposure patterns explored

This is the part that's specific to MCP/tool-based agents, as opposed to
HITL in general:

**1. Direct exposure (safe tools)**
Read-only tools (`get_table_row_count`, `list_users`) are registered
as-is. In real MCP terms these are the tools you'd annotate
`readOnlyHint: true` — a host is allowed to auto-invoke them.
See `tools/safe_tools.py` + the safe-tool branch in `server.py`.

**2. Proxy/gate exposure (risky tools)**
The real functions in `tools/risky_tools.py` (`deploy_service`,
`delete_table_rows`, `rotate_prod_credentials`) are **never** registered
as agent-callable tools. Instead the agent only sees
`draft_deploy_service`, `draft_delete_table_rows`, etc., plus
`list_pending_drafts` and `execute_draft`. There is no code path in
`server.py` that lets a tool call reach the real function without
passing through `Gate`. This is the pattern a real MCP *gateway/proxy*
implements: it sits between the agent's client and the actual MCP
server, rewrites the advertised tool list, and turns one dangerous tool
into two safe-looking ones.

**3. Split trust boundary (approval authority)**
`approve()` / `reject()` exist only on `HumanReviewChannel`, a
completely separate object from `AgentToolRegistry`. This isn't just an
access-control check inside one class — the capability is architecturally
absent from whatever the agent talks to. In production this channel
would be its own MCP server (or plain internal API) mounted only into a
Slack approval bot or an admin CLI, never into the agent's session. This
is what makes the gate resistant to prompt injection: there's no
instruction an attacker could smuggle into agent context that results in
a tool call the agent doesn't have.

**4. (Not implemented here, worth knowing) MCP elicitation**
Newer MCP has an `elicitation` capability where a *server* can pause
mid-tool-call and ask the connected client to collect input from a human
before continuing, rather than the client needing a separate draft/execute
API. It's a valid alternative implementation of the same idea — the
difference is where the pause lives (inside one call vs. split across
two calls with persisted state). The draft/execute split used here is
usually preferable for genuinely risky ops because it survives client
disconnects, gives you a durable audit trail, and lets approval happen
asynchronously (e.g., a human approves from their phone an hour later).

## Other mechanisms worth calling out

- **State machine, not booleans** (`core/models.py`): `DraftState` +
  `LEGAL_TRANSITIONS` prevent illegal moves like re-approving a rejected
  draft or executing twice. Booleans (`approved: bool`) can't express
  "already executed, don't run again" as cleanly.
- **TTL / expiry** (`Draft.is_expired`, checked in
  `ApprovalStore.get()`): an approval granted an hour ago for a
  fast-moving prod incident shouldn't still be valid to execute a day
  later. Risk level drives TTL (`core/gate.py`'s `RISK_REGISTRY`) —
  destructive ops get the shortest window.
- **Re-check at execution time, not at approval time**
  (`Gate.execute()`): the gate doesn't trust a flag passed in by the
  caller ("trust me, it's approved"); it asks the store fresh every time.
- **Append-only audit log** (`core/audit.py`): every transition —
  including *blocked* attempts — is recorded. The blocked-attempt log
  lines are themselves valuable signal (an agent or user repeatedly
  trying to execute unapproved actions is worth alerting on).
- **Human-readable summaries** (`TOOL_SUMMARY` in
  `tools/risky_tools.py`): a reviewer approves `"DELETE FROM prod_orders
  WHERE created_at < '2023-01-01'"`, not `{"table": "prod_orders",
  "where": "created_at < '2023-01-01'"}`. Reviewer fatigue from
  low-quality prompts is a real way these systems fail in practice.

## File map

```
core/
  models.py           Draft, DraftState, RiskLevel, legal transitions
  audit.py            append-only AuditEvent log
  approval_store.py   single source of truth; create/approve/reject/execute-mark
  gate.py             wires risky tools to risk levels + enforces approval at execute time
tools/
  safe_tools.py       read-only, exposed directly
  risky_tools.py      real write implementations, only reachable via Gate
server.py             AgentToolRegistry -- the ONLY interface the agent/LLM talks to
human_review.py       HumanReviewChannel -- separate interface, human-only
demo.py                runs the full flow, including a blocked shortcut attempt
```

## Extending this toward production

- Swap `ApprovalStore`'s in-memory dict for a real DB with row locking
  (concurrent approve/execute races matter).
- Add identity/auth to `approve()`/`reject()` (who is "sre-oncall-jane",
  really?) and require N-of-M approvers for `DESTRUCTIVE`.
- Wire `AgentToolRegistry` to an actual MCP server (`mcp` Python SDK) and
  `HumanReviewChannel` to a Slack app or small internal web UI.
- Add per-tool JSON-schema validation on `params` before drafting, so a
  malformed draft never even reaches a human reviewer's queue.
