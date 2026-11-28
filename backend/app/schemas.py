"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None
    code: str | None = None
    protocol: str | None = None
    audit_result: dict[str, Any] | None = None
    existing: dict[str, Any] | None = None
    candidates: list[dict[str, Any]] | None = None
    port_call_id: int | None = Field(default=None, alias="挂靠编号")
    handle_no: str | None = Field(default=None, alias="办理单号")

    model_config = {"populate_by_name": True}

    def __init__(self, **data: Any) -> None:
        # 路由层会把协议细节作为额外字段透传，这里只保留模型里声明过的键。
        allowed = set(type(self).model_fields)
        super().__init__(**{
            key: value for key, value in data.items()
            if key in allowed and value is not None
        })


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None


class AuditPayload(BaseModel):
    """新版办理单：明确指定已确认的挂靠编号，可带办理单号与备注。"""
    port_call_id: int | str | None = Field(default=None, alias="挂靠编号")
    handle_no: str | None = Field(default=None, alias="办理单号")
    remark: str | None = Field(default=None, alias="备注说明")

    model_config = {"populate_by_name": True}


class ReleasePayload(BaseModel):
    operator: str | None = Field(default=None, alias="放行人员")
    remark: str | None = Field(default=None, alias="备注说明")

    model_config = {"populate_by_name": True}
