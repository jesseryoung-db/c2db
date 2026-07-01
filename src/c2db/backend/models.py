from typing import Literal

from pydantic import BaseModel
from .. import __version__


class VersionOut(BaseModel):
    version: str

    @classmethod
    def from_metadata(cls):
        return cls(version=__version__)


class RuleInfo(BaseModel):
    name: str
    description: str


class RulesOut(BaseModel):
    rules: list[RuleInfo]


class ConvertIn(BaseModel):
    sql: str
    source_dialect: str
    excluded_rules: list[str] = []


class RuleChange(BaseModel):
    rule: str
    description: str
    messages: list[str]
    applied: bool = True


class ConvertOut(BaseModel):
    converted_sql: str
    changes: list[RuleChange]
    warnings: list[str]


class ConvertErrorLocation(BaseModel):
    description: str | None = None
    line: int | None = None
    col: int | None = None
    start_context: str | None = None
    highlight: str | None = None
    end_context: str | None = None


class ConvertErrorDetail(BaseModel):
    message: str
    error_type: str
    stage: str
    source_dialect: str
    sql: str
    locations: list[ConvertErrorLocation] = []


class ValidateIn(BaseModel):
    sql: str


class ValidateError(BaseModel):
    message: str
    code: str | None = None


class ValidateOut(BaseModel):
    ok: bool
    errors: list[ValidateError] = []
    details: str | None = None


class EditorLinkIn(BaseModel):
    sql: str


class EditorLinkOut(BaseModel):
    url: str


class DiagnoseIn(BaseModel):
    failure: Literal["conversion", "validation"]
    source_dialect: str
    source_sql: str

    # conversion-failure mode
    conversion_error: ConvertErrorDetail | None = None

    # validation-failure mode
    converted_sql: str | None = None
    validation_error: str | None = None
    changes: list[RuleChange] = []
    warnings: list[str] = []


class DiagnoseOut(BaseModel):
    explanation: str
    suggested_sql: str
