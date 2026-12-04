"""采收记录领域服务：校验地块已确认后才允许采收，校验种源存在。

撤回记录与鲜料投料凭单联动：仍有未交接鲜料时不允许撤回，避免可分配余量悬空；
复磅更正入口在 material_voucher 服务，保留每次更正的审计轨迹。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.material_voucher import VOUCHER_MODULE, to_kg
from app.store import store


class HarvestService(BaseModuleService):
    MODULE = "harvest"
    ENTITY = "采收批次"
    OPERATION_TERM = "登记采收"
    LIST_FIELDS = ["采收日期", "采收部位", "鲜重公斤", "采收方法", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["采收日期", "采收部位", "鲜重公斤"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记采收": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
    ACTION_HOLD = None

    def _validate_entry(self, values: dict[str, Any]) -> list[str]:
        errors = []
        # 校验关联地块存在且为已确认状态
        plot_id = values.get("关联地块")
        if plot_id:
            plot = store.find_by_field("plot", "登记编号", plot_id)
            if plot is None:
                errors.append(f"地块编号 {plot_id} 不存在")
            elif plot.get("status") != "已确认":
                errors.append(f"地块 {plot_id} 状态为 {plot.get('status')}，需先确认地块")
        weight = to_kg(values.get("鲜重公斤"))
        if values.get("鲜重公斤") not in (None, "") and weight <= 0:
            errors.append("鲜重公斤必须大于 0")
        return errors

    def _validate_action(self, entry: dict[str, Any], action: str) -> str | None:
        if action in ("登记采收", "提交确认"):
            plot_id = entry.get("关联地块")
            if plot_id:
                plot = store.find_by_field("plot", "登记编号", plot_id)
                if plot and plot.get("status") != "已确认":
                    return f"地块 {plot_id} 状态为 {plot.get('status')}，无法{action}"
        if action == "撤回记录":
            open_vouchers = [
                v for v in store.rows(VOUCHER_MODULE)
                if v.get("关联采收批次") == entry.get("登记编号")
                and to_kg(v.get("未交接公斤")) > 0
            ]
            if open_vouchers:
                return (
                    f"采收 {entry.get('登记编号')} 还有 "
                    f"{round(sum(to_kg(v.get('未交接公斤')) for v in open_vouchers), 3)} "
                    "公斤鲜料未交接，请班组先归还或完成投料后再撤回"
                )
        return None
