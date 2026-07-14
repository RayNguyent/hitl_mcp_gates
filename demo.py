"""
End-to-end demo of the draft -> approve -> execute workflow.

Run: python3 demo.py
"""
from core.audit import AuditLog
from core.approval_store import ApprovalStore
from server import AgentToolRegistry
from human_review import HumanReviewChannel


def section(title):
    print("\n" + "=" * 70)
    print(title)
    print("=" * 70)


def main():
    audit = AuditLog()
    store = ApprovalStore(audit)
    agent = AgentToolRegistry(audit, store)          # what the LLM can call
    human = HumanReviewChannel(store)                 # what only a human can call

    section("1. Agent lists available tools (note: no raw delete/deploy, no approve)")
    print(agent.list_tools())

    section("2. Agent calls a SAFE tool directly -- no gate, executes immediately")
    print("get_table_row_count(prod_orders_table_rows) ->",
          agent.call_tool("get_table_row_count", {"table": "prod_orders_table_rows"}))

    section("3. Agent DRAFTS a risky action (deleting rows) -- nothing happens yet")
    draft_result = agent.call_tool(
        "draft_delete_table_rows",
        {"table": "prod_orders", "where": "created_at < '2023-01-01'"},
    )
    print(draft_result)
    draft_id = draft_result["draft_id"]

    section("4. Agent tries to shortcut approval and execute immediately -- BLOCKED")
    try:
        agent.call_tool("execute_draft", {"draft_id": draft_id})
    except PermissionError as e:
        print(f"Blocked as expected: {e}")

    section("5. Human reviewer sees the pending queue via the SEPARATE review channel")
    for d in human.list_pending():
        print(f"  [{d.id}] {d.risk_level.value:11s} {d.summary}")

    section("6. Human approves it (this call is not reachable from agent.py at all)")
    human.approve(draft_id, reviewer="sre-oncall-jane", note="Confirmed with data eng, safe to purge.")

    section("7. Agent calls execute_draft again -- now it succeeds")
    result = agent.call_tool("execute_draft", {"draft_id": draft_id})
    print("Result:", result)

    section("8. Second risky action, this time REJECTED by the human")
    d2 = agent.call_tool("draft_rotate_prod_credentials", {"system": "payments-db"})
    print(d2)
    human.reject(d2["draft_id"], reviewer="sre-oncall-jane", note="Wrong on-call window, re-request in business hours.")
    try:
        agent.call_tool("execute_draft", {"draft_id": d2["draft_id"]})
    except PermissionError as e:
        print(f"Blocked as expected: {e}")

    section("9. Full audit trail")
    for ev in audit.all():
        print(" ", ev.to_line())


if __name__ == "__main__":
    main()
