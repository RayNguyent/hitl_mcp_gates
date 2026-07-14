"""
Safe / read-only tools.

Knowledge applied:
- These map to MCP tools annotated `readOnlyHint: true`. A well-behaved
  MCP host is allowed to auto-invoke these without asking a human, because
  by construction they cannot mutate state. In our registry (server.py)
  these are exposed with NO draft/execute split at all -- calling them
  IS running them, immediately.
- Keeping this list honest matters: the entire security model collapses
  if something with side effects gets miscategorized as "safe".
"""

_FAKE_DB = {
    "prod_users": ["alice", "bob", "carol"],
    "prod_orders_table_rows": 41822,
}


def get_table_row_count(table: str) -> int:
    return _FAKE_DB.get(table, 0)


def list_users(_: dict | None = None) -> list[str]:
    return _FAKE_DB["prod_users"]
