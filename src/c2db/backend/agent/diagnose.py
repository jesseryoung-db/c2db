import re

from databricks.sdk import WorkspaceClient
from databricks.sdk.service.serving import ChatMessage, ChatMessageRole

from ..models import DiagnoseIn

SYSTEM_PROMPT = """\
You are a Databricks SQL migration assistant. A query is being migrated from a \
source dialect to Databricks SQL and it failed — either during conversion (the \
parser could not produce Databricks SQL) or during validation (the converted \
query was rejected by a Databricks SQL Warehouse). Given the available context, \
explain the root cause in plain language and provide a corrected Databricks SQL \
query.

Rules:
- Keep the explanation concise and concrete: name the exact construct or \
identifier at fault and why it failed on Databricks.
- Produce valid Databricks SQL. Prefer the smallest change that works; do not \
restructure parts of the query that are fine.
- If the fix depends on something you can't know (a real catalog name, a true \
table mapping), state the assumption you're making.
- Respond with your explanation first, then the corrected query as ONE fenced \
code block tagged ```sql. Output exactly one such block."""

_SQL_BLOCK = re.compile(r"```sql\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def build_messages(body: DiagnoseIn) -> list[ChatMessage]:
    """Assemble the system + mode-specific user message. Pure — no SDK calls."""
    parts = [f"Failure stage: {body.failure}", f"Source dialect: {body.source_dialect}"]

    if body.failure == "conversion":
        parts.append(f"\nSource query that failed to convert:\n{body.source_sql}")
        err = body.conversion_error
        if err:
            parts.append(
                f"\nConverter error ({err.stage} / {err.error_type}):\n{err.message}"
            )
            for loc in err.locations:
                where = ", ".join(
                    f"{k}={v}"
                    for k, v in (("line", loc.line), ("col", loc.col))
                    if v is not None
                )
                snippet = "".join(
                    filter(None, (loc.start_context, loc.highlight, loc.end_context))
                )
                if where or snippet:
                    parts.append(f"  at {where}: {snippet}".rstrip())
    else:  # validation
        parts.append(f"\nFailed Databricks SQL:\n{body.converted_sql}")
        parts.append(f"\nWarehouse error:\n{body.validation_error}")
        if body.source_sql:
            parts.append(f"\nOriginal source query:\n{body.source_sql}")
        applied = [c for c in body.changes if c.applied]
        if applied:
            log = "\n".join(
                f"- {c.description}"
                + (f": {'; '.join(c.messages)}" if c.messages else "")
                for c in applied
            )
            parts.append(f"\nWhat the converter did:\n{log}")
        if body.warnings:
            parts.append(
                "\nConverter warnings:\n" + "\n".join(f"- {w}" for w in body.warnings)
            )

    return [
        ChatMessage(role=ChatMessageRole.SYSTEM, content=SYSTEM_PROMPT),
        ChatMessage(role=ChatMessageRole.USER, content="\n".join(parts)),
    ]


def parse_reply(content: str, fallback_sql: str) -> dict:
    """Split the model reply into explanation + suggested_sql. Pure.

    The suggested query is the (single) ```sql fenced block. The explanation is
    the surrounding prose with that block removed. If no fenced block is present,
    the whole reply is the explanation and we fall back to `fallback_sql`."""
    match = _SQL_BLOCK.search(content)
    if not match:
        return {"explanation": content.strip(), "suggested_sql": fallback_sql}
    suggested_sql = match.group(1).strip()
    explanation = (content[: match.start()] + content[match.end() :]).strip()
    return {"explanation": explanation, "suggested_sql": suggested_sql}


def diagnose(ws: WorkspaceClient, endpoint: str, body: DiagnoseIn) -> dict:
    resp = ws.serving_endpoints.query(
        name=endpoint,
        messages=build_messages(body),
        temperature=0.0,
        max_tokens=1500,
    )
    choices = resp.choices or []
    message = choices[0].message if choices else None
    content = (message.content if message else None) or ""
    # Fall back to whatever SQL the user has: the converted query (validation
    # mode) or the original source (conversion mode, where no Databricks SQL exists).
    fallback = body.converted_sql or body.source_sql
    return parse_reply(content, fallback_sql=fallback)
