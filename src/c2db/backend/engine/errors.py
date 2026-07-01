from __future__ import annotations

from sqlglot.errors import SqlglotError

_LOCATION_FIELDS = (
    "description",
    "line",
    "col",
    "start_context",
    "highlight",
    "end_context",
)


class ConversionError(Exception):
    """A conversion that cannot be completed, with enough detail to explain why.

    Raised when sqlglot cannot transpile or parse the input. Carries structured
    fields so the API can surface a clear message to the user and a later
    diagnose step can feed the specifics to an LLM.
    """

    def __init__(
        self,
        message: str,
        *,
        error_type: str,
        stage: str,
        source_dialect: str,
        sql: str,
        locations: list[dict] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.error_type = error_type
        self.stage = stage
        self.source_dialect = source_dialect
        self.sql = sql
        self.locations = locations or []

    def to_detail(self) -> dict:
        return {
            "message": self.message,
            "error_type": self.error_type,
            "stage": self.stage,
            "source_dialect": self.source_dialect,
            "sql": self.sql,
            "locations": self.locations,
        }


def conversion_error(
    exc: SqlglotError, *, stage: str, source_dialect: str, sql: str
) -> ConversionError:
    """Wrap a sqlglot error, lifting its structured location details."""
    locations = [
        {field: item.get(field) for field in _LOCATION_FIELDS}
        for item in getattr(exc, "errors", None) or []
    ]
    return ConversionError(
        str(exc),
        error_type=type(exc).__name__,
        stage=stage,
        source_dialect=source_dialect,
        sql=sql,
        locations=locations,
    )
