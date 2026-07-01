from __future__ import annotations

import re

from databricks.sdk.service.sql import (
    ExecuteStatementRequestOnWaitTimeout,
    StatementState,
)

from ..core.sql import Sql

WAIT_TIMEOUT = "50s"

# A valid EXPLAIN returns the physical plan; an invalid one comes back SUCCEEDED
# with this marker as the first plan line, followed by the error and the
# unresolved logical plan tree.
_PLAN_ERROR_MARKER = "Error occurred during query planning"

# Databricks error conditions look like [TABLE_OR_VIEW_NOT_FOUND] or
# [UNRESOLVED_COLUMN.WITH_SUGGESTION] — letters, digits, underscores and dots.
_ERROR_CODE = re.compile(r"\[([A-Z0-9_.]+)\]")


def build_explain(sql: str) -> str:
    return f"EXPLAIN {sql.rstrip().rstrip(';')}"


def parse_result(resp) -> dict:
    state = resp.status.state

    # The statement itself failed (e.g. a parse error EXPLAIN can't even plan).
    if state == StatementState.FAILED:
        err = resp.status.error
        message = err.message if err else "Statement failed."
        fallback = str(err.error_code) if err and err.error_code else None
        return {"ok": False, "errors": [_error(message, fallback)], "details": None}

    if state != StatementState.SUCCEEDED:
        return {
            "ok": False,
            "errors": [{"code": str(state), "message": f"Statement ended in state {state}."}],
            "details": None,
        }

    # EXPLAIN succeeded — but a planning error (unresolved table/column, etc.) is
    # reported inside the plan text, not as a FAILED state.
    plan = _plan_text(resp)
    if _PLAN_ERROR_MARKER in plan:
        return {"ok": False, "errors": [_error(_planning_error(plan))], "details": None}

    return {"ok": True, "errors": [], "details": "The query is valid Databricks SQL."}


def validate(sql: Sql, converted_sql: str) -> dict:
    resp = sql.execute_statement(
        statement=build_explain(converted_sql),
        wait_timeout=WAIT_TIMEOUT,
        on_wait_timeout=ExecuteStatementRequestOnWaitTimeout.CANCEL,
    )
    return parse_result(resp)


def _plan_text(resp) -> str:
    rows = getattr(resp.result, "data_array", None) if resp.result else None
    if not rows:
        return ""
    return "\n".join((row[0] or "") for row in rows if row)


def _planning_error(plan: str) -> str:
    """Pull the human-readable error out of an EXPLAIN plan, dropping the
    "Error occurred during query planning:" prefix and the logical-plan tree."""
    after = plan.split(_PLAN_ERROR_MARKER, 1)[1].lstrip(": \n")
    lines: list[str] = []
    for line in after.splitlines():
        stripped = line.strip()
        if stripped.startswith(("'", "+-", "+ ", ":-", ":+")):  # logical plan tree
            break
        lines.append(line)
    return "\n".join(lines).strip() or after.strip()


def _error(message: str, fallback_code: str | None = None) -> dict:
    match = _ERROR_CODE.search(message or "")
    return {"code": match.group(1) if match else fallback_code, "message": message}
