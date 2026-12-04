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


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None


class ClaimVoucherPayload(BaseModel):
    """班组从领料看板领取投料。"""
    values: dict[str, Any] = Field(default_factory=dict)


class FeedVoucherPayload(BaseModel):
    """产地加工登记实用公斤；幂等键保证中断重试不重复核销。"""
    实投公斤: float
    幂等键: str
    加工方法: str | None = None
    加工日期: str | None = None
    成品名称: str | None = None


class ReturnVoucherPayload(BaseModel):
    """归还未交接鲜料，退回原采收批次可分配余量。"""
    归还公斤: float
    备注: str | None = None


class ReweighPayload(BaseModel):
    """采收复磅更正：新总重与更正原因，服务侧保留审计轨迹。"""
    新重量公斤: float
    更正原因: str
