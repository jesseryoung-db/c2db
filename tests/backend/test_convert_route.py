"""The /convert route turns a ConversionError into a clean HTTP 422 with a
structured detail body, while still returning ConvertOut on success."""

import pytest
from fastapi import HTTPException

from c2db.backend.models import ConvertIn
from c2db.backend.router import convert_sql


def test_convert_route_success():
    out = convert_sql(ConvertIn(sql="SELECT NVL(a, 0) FROM t", source_dialect="oracle"))
    assert "COALESCE" in out.converted_sql


def test_convert_route_surfaces_structured_error():
    body = ConvertIn(
        sql="SELECT SUM(x) OVER (ORDER BY d RESET WHEN x = 0) FROM t",
        source_dialect="teradata",
    )
    with pytest.raises(HTTPException) as excinfo:
        convert_sql(body)

    exc = excinfo.value
    assert exc.status_code == 422
    detail = exc.detail
    assert isinstance(detail, dict)
    assert detail["error_type"] == "ParseError"
    assert detail["stage"] == "transpile"
    assert detail["source_dialect"] == "teradata"
    assert detail["sql"] == body.sql
    assert detail["message"]
    assert detail["locations"]
