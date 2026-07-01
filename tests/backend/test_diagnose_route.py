"""The /diagnose route passes the configured endpoint through to the agent and
returns a DiagnoseOut."""

from types import SimpleNamespace

from c2db.backend.core._config import AppConfig
from c2db.backend.models import DiagnoseIn, DiagnoseOut
from c2db.backend.router import diagnose_sql


def _fake_ws(reply: str):
    def query(*, name, messages, temperature, max_tokens):
        message = SimpleNamespace(content=reply)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    return SimpleNamespace(serving_endpoints=SimpleNamespace(query=query))


def test_diagnose_route_returns_diagnose_out():
    ws = _fake_ws("It failed because X.\n```sql\nSELECT 1\n```")
    config = AppConfig(diagnose_endpoint="databricks-claude-3-7-sonnet")
    body = DiagnoseIn(
        failure="conversion",
        source_dialect="oracle",
        source_sql="SELECT * FROM dual WHERE",
    )

    out = diagnose_sql(body, ws, config)

    assert isinstance(out, DiagnoseOut)
    assert out.suggested_sql == "SELECT 1"
    assert "failed because X" in out.explanation
