"""鲜料领料看板专用接口：按批次展示余量、班组待办、领取/投料/归还/复磅。

路由层不做业务判断，全部校验和状态流转在 MaterialVoucherService 内完成。
路径统一挂在 /api/material 下，先于通用资源路由注册，不会被 /api/{module} 抢占。
"""
from __future__ import annotations

from fastapi import APIRouter, Query

from app.schemas import (
    ActionResult,
    ClaimVoucherPayload,
    FeedVoucherPayload,
    ReturnVoucherPayload,
    ReweighPayload,
)
from app.services.material_voucher import MaterialVoucherService

router = APIRouter(prefix="/api/material", tags=["鲜料领料看板"])
service = MaterialVoucherService()


def _result(voucher, errors: list[str]) -> ActionResult:
    if errors:
        return ActionResult(ok=False, message="；".join(errors), entry=voucher)
    return ActionResult(ok=True, message="操作成功", entry=voucher)


@router.get("/board")
def material_board() -> dict:
    """按采收批次展示鲜料余量的领料看板。"""
    return service.board()


@router.get("/todo")
def material_todo(
    team: str = Query(..., description="加工班组名称"),
    need_kg: float | None = Query(default=None, description="本次计划领取的公斤数"),
) -> dict:
    """班组待办：未结清凭单，以及各批次何时才有足量。"""
    return service.todo(team.strip(), need_kg)


@router.post("/vouchers", response_model=ActionResult)
def claim_voucher(payload: ClaimVoucherPayload) -> ActionResult:
    """班组从待办领取投料，生成鲜料投料凭单（分别留存已用/未交接数量）。"""
    voucher, errors = service.claim(payload.values)
    if errors:
        return ActionResult(ok=False, message="；".join(errors))
    return ActionResult(ok=True, message="投料凭单已生成，待交接", entry=voucher)


@router.post("/vouchers/{voucher_id}/feed", response_model=ActionResult)
def feed_voucher(voucher_id: int, payload: FeedVoucherPayload) -> ActionResult:
    """凭鲜料投料凭单登记实用公斤，实投公斤及原批次一同入加工草稿。"""
    voucher, errors, replayed = service.feed(voucher_id, payload.model_dump())
    if errors:
        return ActionResult(ok=False, message="；".join(errors), entry=voucher)
    if replayed:
        return ActionResult(
            ok=True,
            message="检测到重复提交（响应中断重试），已用重量保留且未重复核销，回放首次登记结果",
            entry=voucher,
        )
    return ActionResult(ok=True, message="实用公斤已核销并入账加工草稿", entry=voucher)


@router.post("/vouchers/{voucher_id}/return", response_model=ActionResult)
def return_voucher(voucher_id: int, payload: ReturnVoucherPayload) -> ActionResult:
    """归还未交接鲜料，退回原采收批次可分配余量供调拨。"""
    voucher, errors = service.return_goods(voucher_id, payload.归还公斤, payload.备注 or "")
    if errors:
        return ActionResult(ok=False, message="；".join(errors))
    return ActionResult(ok=True, message="未交接鲜料已归还，余量已释放", entry=voucher)


@router.post("/harvests/{harvest_id}/reweigh", response_model=ActionResult)
def reweigh_harvest(harvest_id: int, payload: ReweighPayload) -> ActionResult:
    """复磅更正采收总重，已投产重量仍可核查，超额预留转为缺口。"""
    result, errors = service.reweigh(harvest_id, payload.新重量公斤, payload.更正原因)
    if errors:
        return ActionResult(ok=False, message="；".join(errors))
    return ActionResult(ok=True, message="复磅更正完成，已记录审计轨迹", entry=result)
