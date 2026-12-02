"""Pydantic input validation for every contract tool (extra args forbidden)."""
import re
from pydantic import BaseModel, ConfigDict, Field, field_validator

_EMAIL = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")
_SAFE = r"^[\w.\-/ ]{1,100}$"


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoArgs(_M): pass
class RepoState(_M):
    repo: str = Field(pattern=_SAFE)
    state: str = Field("open", pattern="^(open|closed|all)$")
class PgRun(_M):
    name: str = Field(pattern=r"^[\w]{1,64}$")
    params: dict = Field(default_factory=dict, max_length=10)
class Search(_M):
    query: str = Field(min_length=1, max_length=200)
    limit: int = Field(5, ge=1, le=20)
class DriveRead(_M):
    file_id: str = Field(pattern=r"^[\w\-]{1,100}$")
    max_chars: int = Field(2000, ge=1, le=4000)
class Limit(_M):
    limit: int = Field(5, ge=1, le=20)
class Orders(_M):
    customer_id: str | None = Field(None, pattern=r"^[\w\-]{1,50}$")
    limit: int = Field(5, ge=1, le=20)
class Draft(_M):
    to: str = Field(max_length=200)
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)

    @field_validator("to")
    @classmethod
    def _to(cls, v):
        if not _EMAIL.match(v):
            raise ValueError("invalid recipient address")
        return v


TOOL_MODELS: dict[str, type[_M]] = {
    "github_list_repos": NoArgs, "github_list_issues": RepoState, "github_list_prs": RepoState,
    "pg_run_named_query": PgRun, "pg_list_queries": NoArgs,
    "drive_search": Search, "drive_read": DriveRead,
    "gmail_search": Search, "gmail_create_draft": Draft,
    "api_get_customers": Limit, "api_get_orders": Orders,
}
WRITE_TOOLS = {"gmail_create_draft"}


def validate_args(tool: str, args: dict) -> dict:
    model = TOOL_MODELS[tool]
    return model.model_validate(args or {}).model_dump(exclude_none=False)
