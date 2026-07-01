"""The engine raises a structured ConversionError when it cannot convert SQL.

These guarantee the detail a later diagnose step (and the UI) depends on:
a human message, the failing stage, the offending SQL, the source dialect, and
sqlglot's line/column location info.
"""

import pytest

from c2db.backend.engine import ConversionError, convert

RESET_WHEN = (
    "SELECT Store_ID, SUM(Sales_Amt) OVER ("
    "PARTITION BY Store_ID ORDER BY Sale_Date RESET WHEN Sales_Amt = 0"
    ") AS r FROM Retail_Sales QUALIFY r > 5000"
)


def test_reset_when_raises_structured_conversion_error():
    with pytest.raises(ConversionError) as excinfo:
        convert(RESET_WHEN, "teradata")

    err = excinfo.value
    assert err.stage == "transpile"
    assert err.error_type == "ParseError"
    assert err.source_dialect == "teradata"
    assert err.sql == RESET_WHEN
    assert "Expecting )" in err.message
    # sqlglot pinpoints the offending token for the diagnose step / UI.
    assert err.locations
    assert err.locations[0]["line"] == 1
    assert err.locations[0]["col"]


def test_to_detail_is_json_safe_and_complete():
    with pytest.raises(ConversionError) as excinfo:
        convert("SELECT 'unterminated FROM t", "oracle")

    detail = excinfo.value.to_detail()
    assert set(detail) == {
        "message",
        "error_type",
        "stage",
        "source_dialect",
        "sql",
        "locations",
    }
    assert detail["error_type"] == "TokenError"
    assert detail["sql"] == "SELECT 'unterminated FROM t"


def test_empty_sql_is_a_conversion_error_not_an_index_error():
    with pytest.raises(ConversionError) as excinfo:
        convert("   ", "oracle")
    assert excinfo.value.error_type == "ParseError"
    assert "No expression was parsed" in excinfo.value.message


def test_valid_sql_still_converts():
    result = convert("SELECT NVL(a, 0) FROM t", "oracle")
    assert "COALESCE" in result["converted_sql"]
