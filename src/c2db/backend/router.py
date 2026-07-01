from databricks.sdk.service.iam import User as UserOut
from fastapi import HTTPException

from .agent import diagnose
from .core import Dependencies, create_router
from .engine import ConversionError, available_rules, convert
from .models import (
    ConvertErrorDetail,
    ConvertIn,
    ConvertOut,
    DiagnoseIn,
    DiagnoseOut,
    EditorLinkIn,
    EditorLinkOut,
    RuleInfo,
    RulesOut,
    ValidateIn,
    ValidateOut,
    VersionOut,
)
from .validation import editor_link, validate

router = create_router()


@router.get("/version", response_model=VersionOut, operation_id="version")
async def version():
    return VersionOut.from_metadata()


@router.get("/current-user", response_model=UserOut, operation_id="currentUser")
def me(user_ws: Dependencies.UserClient):
    return user_ws.current_user.me()


@router.get("/rules", response_model=RulesOut, operation_id="rules")
def rules() -> RulesOut:
    return RulesOut(rules=[RuleInfo(**r) for r in available_rules()])


@router.post(
    "/convert",
    response_model=ConvertOut,
    operation_id="convert",
    responses={422: {"model": ConvertErrorDetail}},
)
def convert_sql(body: ConvertIn) -> ConvertOut:
    try:
        result = convert(body.sql, body.source_dialect, body.excluded_rules)
    except ConversionError as e:
        raise HTTPException(
            status_code=422, detail=ConvertErrorDetail(**e.to_detail()).model_dump()
        ) from e
    return ConvertOut(**result)


@router.post("/validate", response_model=ValidateOut, operation_id="validate")
def validate_sql(body: ValidateIn, sql: Dependencies.Sql) -> ValidateOut:
    return ValidateOut(**validate(sql, body.sql))


@router.post("/editor-link", response_model=EditorLinkOut, operation_id="editorLink")
def editor_link_route(
    body: EditorLinkIn,
    user_ws: Dependencies.UserClient,
    sql: Dependencies.Sql,
) -> EditorLinkOut:
    return EditorLinkOut(url=editor_link(user_ws, sql.config.warehouse_id, body.sql))


@router.post("/diagnose", response_model=DiagnoseOut, operation_id="diagnose")
def diagnose_sql(
    body: DiagnoseIn,
    ws: Dependencies.Client,
    config: Dependencies.Config,
) -> DiagnoseOut:
    return DiagnoseOut(**diagnose(ws, config.diagnose_endpoint, body))
