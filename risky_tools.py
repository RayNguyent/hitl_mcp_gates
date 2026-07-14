"""
Risky tools: the real underlying implementations of write/destructive
actions.

Knowledge applied:
- These functions are intentionally NEVER registered directly as agent
  tools anywhere in this project. They are only ever invoked from inside
  the gate (core/gate.py), after a Draft has reached DraftState.APPROVED.
  This is the "tool exposure pattern" the task asks about: the dangerous
  capability exists in the codebase, but the *tool the model can see and
  call* is a wrapper, not this.
- Each function also declares a `summarize()` counterpart used to build
  the human-readable text a reviewer sees -- reviewers should never have
  to read raw JSON params to figure out what they're approving.
"""


def deploy_service(service: str, version: str) -> str:
    # Pretend this actually rolls out a new container version.
    return f"Deployed {service} to version {version}."


def delete_table_rows(table: str, where: str) -> str:
    # Pretend this actually runs a DELETE against production.
    return f"Deleted rows from '{table}' matching WHERE {where}."


def rotate_prod_credentials(system: str) -> str:
    return f"Rotated credentials for '{system}'."


TOOL_IMPL = {
    "deploy_service": deploy_service,
    "delete_table_rows": delete_table_rows,
    "rotate_prod_credentials": rotate_prod_credentials,
}

TOOL_SUMMARY = {
    "deploy_service": lambda p: f"Deploy '{p['service']}' -> version {p['version']}",
    "delete_table_rows": lambda p: f"DELETE FROM {p['table']} WHERE {p['where']}",
    "rotate_prod_credentials": lambda p: f"Rotate credentials for system '{p['system']}'",
}
