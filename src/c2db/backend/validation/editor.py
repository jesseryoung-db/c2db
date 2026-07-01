from __future__ import annotations

from databricks.sdk import WorkspaceClient
from databricks.sdk.service.sql import CreateQueryRequestQuery

DISPLAY_NAME = "c2db migration — converted query"
DESCRIPTION = "Draft created by the c2db SQL Migration Assistant. Edit and run freely."


def editor_link(user_ws: WorkspaceClient, warehouse_id: str, converted_sql: str) -> str:
    query = user_ws.queries.create(
        auto_resolve_display_name=True,
        query=CreateQueryRequestQuery(
            display_name=DISPLAY_NAME,
            warehouse_id=warehouse_id,
            description=DESCRIPTION,
            query_text=converted_sql,
        ),
    )
    host = user_ws.config.host.rstrip("/")
    return f"{host}/sql/editor/{query.id}"
