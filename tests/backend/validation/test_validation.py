"""Validation glue: build_explain / parse_result are pure; the routes wrap them
over fake SDK clients (no live warehouse)."""

from types import SimpleNamespace

from databricks.sdk.service.sql import StatementState

from c2db.backend.models import EditorLinkIn, EditorLinkOut, ValidateIn, ValidateOut
from c2db.backend.router import editor_link_route, validate_sql
from c2db.backend.validation.warehouse import build_explain, parse_result


def _resp(state, *, error=None, data=None):
    result = SimpleNamespace(data_array=data) if data is not None else None
    return SimpleNamespace(
        status=SimpleNamespace(state=state, error=error),
        result=result,
        manifest=None,
    )


def test_build_explain_wraps_and_strips_semicolon():
    assert build_explain("SELECT 1;  ") == "EXPLAIN SELECT 1"
    assert build_explain("SELECT 1") == "EXPLAIN SELECT 1"


def test_parse_result_failed_surfaces_error():
    err = SimpleNamespace(error_code="TABLE_OR_VIEW_NOT_FOUND", message="not found")
    out = parse_result(_resp(StatementState.FAILED, error=err))
    assert out["ok"] is False
    assert out["details"] is None
    assert out["errors"] == [{"code": "TABLE_OR_VIEW_NOT_FOUND", "message": "not found"}]


def test_parse_result_clean_plan_is_ok():
    out = parse_result(_resp(StatementState.SUCCEEDED, data=[["== Physical Plan =="]]))
    assert out["ok"] is True
    assert out["errors"] == []
    assert out["details"]


def test_parse_result_planning_error_strips_prefix_and_plan_tree():
    # Real shape: EXPLAIN succeeds but the plan column carries the error across
    # rows — a marker line, the [CODE] message, then the logical-plan tree.
    out = parse_result(
        _resp(
            StatementState.SUCCEEDED,
            data=[
                ["Error occurred during query planning: "],
                ["[TABLE_OR_VIEW_NOT_FOUND] The table or view `x` cannot be found. SQLSTATE: 42P01;"],
                ["'Project [*]"],
                ["+- 'UnresolvedRelation [x], [], false"],
            ],
        )
    )
    assert out["ok"] is False
    assert out["errors"][0]["code"] == "TABLE_OR_VIEW_NOT_FOUND"
    msg = out["errors"][0]["message"]
    assert "cannot be found" in msg
    assert "Project" not in msg and "UnresolvedRelation" not in msg


def test_parse_result_dotted_error_code():
    out = parse_result(
        _resp(
            StatementState.SUCCEEDED,
            data=[
                ["Error occurred during query planning: "],
                ["[UNRESOLVED_COLUMN.WITH_SUGGESTION] column `rownum` cannot be resolved."],
            ],
        )
    )
    assert out["ok"] is False
    assert out["errors"][0]["code"] == "UNRESOLVED_COLUMN.WITH_SUGGESTION"


def test_parse_result_non_terminal_state():
    out = parse_result(_resp(StatementState.CANCELED))
    assert out["ok"] is False
    assert out["errors"]


def _fake_sql(resp, calls):
    def execute_statement(**kwargs):
        calls.append(kwargs)
        return resp

    return SimpleNamespace(
        execute_statement=execute_statement,
        config=SimpleNamespace(warehouse_id="wh-123"),
    )


def test_validate_route_passes_explain_and_returns_validate_out():
    calls: list[dict] = []
    sql = _fake_sql(_resp(StatementState.SUCCEEDED, data=[["== Physical Plan =="]]), calls)
    out = validate_sql(ValidateIn(sql="SELECT 1"), sql)
    assert isinstance(out, ValidateOut)
    assert out.ok is True
    assert calls[0]["statement"] == "EXPLAIN SELECT 1"
    assert calls[0]["wait_timeout"] == "50s"


def _fake_user_ws(query_id: str, host: str):
    return SimpleNamespace(
        queries=SimpleNamespace(create=lambda **kw: SimpleNamespace(id=query_id)),
        config=SimpleNamespace(host=host),
    )


def test_editor_link_route_builds_url():
    user_ws = _fake_user_ws("q-789", "https://example.databricks.com/")
    sql = _fake_sql(None, [])
    out = editor_link_route(EditorLinkIn(sql="SELECT 1"), user_ws, sql)
    assert isinstance(out, EditorLinkOut)
    assert out.url == "https://example.databricks.com/sql/editor/q-789"
