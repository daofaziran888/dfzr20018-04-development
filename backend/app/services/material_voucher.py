"""鲜料投料凭单领域服务：加工班组领料看板、投料核销、归还调拨与采收复磅。

核心约束（与采收记录模块联动）：
- 每笔投料必须回到原采收编号，凭单分别留存「已用公斤」（已核销投产）和
  「未交接公斤」（已领但尚未完成交接、仍可归还调拨）。
- 两个班组领取和归还后的合计预留量不能超过采收批次当时有效的可分配重量。
- 未确认采收没有可领重量；已撤回采收禁止新领料，但其旧凭单仍可查到
  已经实际用于加工的重量。
- 复磅更正后的有效重量不能低于已经核销投产的重量（已进切制的无法回退）；
  超额预留转为缺口，未交接部分归还后重新进入可分配余量。
- 投料登记带幂等键：提交中断后重开加工草稿重试不会重复核销。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

VOUCHER_MODULE = "material_voucher"
HARVEST_MODULE = "harvest"
PROCESSING_MODULE = "processing"

VOUCHER_STATUSES = ["待交接", "部分已投", "已结清"]
HARVEST_CONFIRMED = "已确认"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def to_kg(value: Any) -> float:
    """把界面/种子里的重量统一转成公斤浮点，非法值按 0 处理。"""
    if value is None or value == "":
        return 0.0
    try:
        return round(float(value), 3)
    except (TypeError, ValueError):
        return 0.0


def _voucher_status(voucher: dict[str, Any]) -> str:
    if to_kg(voucher.get("未交接公斤")) <= 0:
        return "已结清"
    if to_kg(voucher.get("已用公斤")) > 0:
        return "部分已投"
    return "待交接"


class MaterialVoucherService(BaseModuleService):
    """鲜料投料凭单模块。写动作只走本类的专用方法，不走通用登记路由。"""

    MODULE = VOUCHER_MODULE
    ENTITY = "鲜料投料凭单"
    OPERATION_TERM = "领取投料"
    LIST_FIELDS = [
        "凭单编号", "加工班组", "关联采收批次", "关联加工批次",
        "领取公斤", "已用公斤", "未交接公斤", "状态", "领取时间",
        "负责人", "备注说明",
    ]
    REQUIRED_FIELDS = ["加工班组", "关联采收批次", "领取公斤"]
    STATUS_ORDER = VOUCHER_STATUSES
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS: list[str] = []
    ACTION_HOLD = None

    # ---- 配额计算 ------------------------------------------------------

    def _vouchers_of(self, harvest_no: str) -> list[dict[str, Any]]:
        return [
            row for row in store.rows(VOUCHER_MODULE)
            if str(row.get("关联采收批次", "")) == str(harvest_no)
        ]

    def allocation(self, harvest: dict[str, Any]) -> dict[str, Any]:
        """按采收批次汇总鲜料配额：有效重量、已核销、未交接、可分配余量与缺口。"""
        harvest_no = harvest.get("登记编号", "")
        effective = to_kg(harvest.get("鲜重公斤")) if harvest.get("status") == HARVEST_CONFIRMED else 0.0
        vouchers = self._vouchers_of(harvest_no)
        used = round(sum(to_kg(v.get("已用公斤")) for v in vouchers), 3)
        unhanded = round(sum(to_kg(v.get("未交接公斤")) for v in vouchers), 3)
        claimed = round(used + unhanded, 3)
        available = round(effective - claimed, 3)
        # 缺口只对已确认批次有意义：撤回批次的已投重量是历史事实，不算超额预留
        if harvest.get("status") == HARVEST_CONFIRMED:
            shortage = round(max(0.0, claimed - effective), 3)
        else:
            shortage = 0.0
        return {
            "采收id": harvest.get("id"),
            "采收编号": harvest_no,
            "采收日期": harvest.get("采收日期", ""),
            "采收部位": harvest.get("采收部位", ""),
            "采收状态": harvest.get("status", ""),
            "生效版本": harvest.get("生效版本", ""),
            "有效鲜重公斤": effective,
            "已核销公斤": used,
            "未交接公斤": unhanded,
            "已预留合计公斤": claimed,
            "可分配余量公斤": max(0.0, available),
            "缺口公斤": shortage,
            "允许领料": harvest.get("status") == HARVEST_CONFIRMED and available > 0,
            "不可领取原因": self._block_reason(harvest, available),
            "凭单数": len(vouchers),
            "最近复磅": (harvest.get("复磅记录") or [])[-1] if harvest.get("复磅记录") else None,
        }

    @staticmethod
    def _block_reason(harvest: dict[str, Any], available: float) -> str:
        status = harvest.get("status")
        if status == "待确认" or status == "草稿":
            return "采收未确认，没有可领重量"
        if status == "已撤回":
            return "采收已撤回，停止新领料（旧凭单实际投产重量仍可查）"
        if available <= 0:
            return "可分配余量为 0，需等待未交接料归还调拨"
        return ""

    def board(self) -> dict[str, Any]:
        """领料看板：按批次展示鲜料余量，供加工班组从待办领取投料。"""
        batches = [self.allocation(h) for h in store.rows(HARVEST_MODULE)]
        return {
            "generated_at": _now(),
            "total_batches": len(batches),
            "claimable_batches": sum(1 for b in batches if b["允许领料"]),
            "total_available_kg": round(sum(b["可分配余量公斤"] for b in batches), 3),
            "total_shortage_kg": round(sum(b["缺口公斤"] for b in batches), 3),
            "batches": batches,
        }

    def todo(self, team: str, need_kg: float | None = None) -> dict[str, Any]:
        """班组待办：我的未结清凭单，以及每个批次何时才有足量。"""
        need = to_kg(need_kg)
        my_vouchers = [
            v for v in store.rows(VOUCHER_MODULE)
            if v.get("加工班组") == team and v.get("status") != "已结清"
        ]
        my_open = []
        for v in my_vouchers:
            harvest = store.find_by_field(HARVEST_MODULE, "登记编号", v.get("关联采收批次", ""))
            my_open.append({
                "凭单编号": v.get("凭单编号"),
                "采收编号": v.get("关联采收批次"),
                "加工批次": v.get("关联加工批次"),
                "领取公斤": to_kg(v.get("领取公斤")),
                "已用公斤": to_kg(v.get("已用公斤")),
                "未交接公斤": to_kg(v.get("未交接公斤")),
                "状态": v.get("status"),
                "领取时间": v.get("领取时间"),
                "批次可分配余量": self.allocation(harvest)["可分配余量公斤"] if harvest else 0.0,
            })

        ready: list[dict[str, Any]] = []
        waiting: list[dict[str, Any]] = []
        if need > 0:
            for harvest in store.rows(HARVEST_MODULE):
                info = self.allocation(harvest)
                releasable = round(sum(
                    to_kg(v.get("未交接公斤"))
                    for v in self._vouchers_of(harvest.get("登记编号", ""))
                    if v.get("加工班组") != team
                ), 3)
                if info["允许领料"] and info["可分配余量公斤"] >= need:
                    ready.append({
                        "采收编号": info["采收编号"],
                        "可分配余量公斤": info["可分配余量公斤"],
                        "需求公斤": need,
                    })
                elif info["采收状态"] == HARVEST_CONFIRMED:
                    gap = round(need - info["可分配余量公斤"], 3)
                    waiting.append({
                        "采收编号": info["采收编号"],
                        "需求公斤": need,
                        "当前可分配余量公斤": info["可分配余量公斤"],
                        "缺口公斤": max(0.0, gap),
                        "可归还调拨公斤": releasable,
                        "提示": (
                            f"当前可分配 {info['可分配余量公斤']} 公斤，缺 {max(0.0, gap)} 公斤；"
                            f"该批次另有 {releasable} 公斤未交接料，归还调拨后可领"
                        ),
                    })
                # 未确认/已撤回批次本身不允许领料，看板行已说明原因，待办不再重复排队
        return {
            "加工班组": team,
            "需求公斤": need,
            "generated_at": _now(),
            "我的待办凭单": my_open,
            "可领取批次": ready,
            "等待足量批次": waiting,
        }

    # ---- 写动作（均在跨模块事务内执行） --------------------------------

    def claim(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        """班组从待办领取投料，生成鲜料投料凭单。"""
        team = str(values.get("加工班组") or "").strip()
        harvest_no = str(values.get("关联采收批次") or "").strip()
        qty = to_kg(values.get("领取公斤"))
        errors: list[str] = []
        if not team:
            errors.append("加工班组不能为空")
        if not harvest_no:
            errors.append("关联采收批次不能为空")
        if qty <= 0:
            errors.append("领取公斤必须大于 0")
        processing_no = values.get("关联加工批次")
        with store.edit_many(VOUCHER_MODULE, HARVEST_MODULE, PROCESSING_MODULE):
            harvest = store.find_by_field(HARVEST_MODULE, "登记编号", harvest_no)
            if harvest is None:
                errors.append(f"采收批次 {harvest_no} 不存在")
            if errors:
                return None, errors
            assert harvest is not None
            if harvest.get("status") != HARVEST_CONFIRMED:
                return None, [self._block_reason(harvest, 0.0) or "该采收批次当前不可领料"]
            if processing_no:
                draft = store.find_by_field(PROCESSING_MODULE, "登记编号", str(processing_no))
                if draft is None:
                    return None, [f"加工批次 {processing_no} 不存在，无法挂靠投料凭单"]
            info = self.allocation(harvest)
            if qty > info["可分配余量公斤"]:
                return None, [
                    f"领取 {qty} 公斤超过采收 {harvest_no} 当前可分配余量 "
                    f"{info['可分配余量公斤']} 公斤（有效 {info['有效鲜重公斤']} - "
                    f"已核销 {info['已核销公斤']} - 未交接 {info['未交接公斤']}）"
                ]
            rows = store.rows(VOUCHER_MODULE)
            new_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            voucher = {
                "id": new_id,
                "凭单编号": f"MV-{new_id:04d}",
                "加工班组": team,
                "关联采收批次": harvest_no,
                "关联加工批次": str(processing_no) if processing_no else "",
                "领取公斤": qty,
                "已用公斤": 0.0,
                "未交接公斤": qty,
                "状态": "待交接",
                "status": "待交接",
                "pending": True,
                "abnormal": False,
                "领取时间": _now(),
                "负责人": str(values.get("负责人") or "").strip(),
                "备注说明": str(values.get("备注说明") or "").strip(),
                "投料记录": [],
                "流转记录": [
                    {"时间": _now(), "动作": "领取投料", "数量公斤": qty,
                     "说明": f"班组 {team} 从采收 {harvest_no} 领取鲜料"}
                ],
                "幂等登记": {},
            }
            rows.append(voucher)
            return voucher, []

    def feed(
        self, voucher_id: int, payload: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, list[str], bool]:
        """产地加工登记实用公斤：凭鲜料投料凭单核销，并把实投公斤及原批次入加工草稿。

        带幂等键：响应中断后用同一幂等键重试，直接回放首次结果，不重复核销。
        返回 (凭单, 错误, 是否幂等重放)。
        """
        qty = to_kg(payload.get("实投公斤"))
        idem_key = str(payload.get("幂等键") or "").strip()
        if qty <= 0:
            return None, ["实投公斤必须大于 0"], False
        if not idem_key:
            return None, ["缺少幂等键，无法保证中断重试时不重复核销"], False
        with store.edit_many(VOUCHER_MODULE, HARVEST_MODULE, PROCESSING_MODULE):
            voucher = store.find(VOUCHER_MODULE, voucher_id)
            if voucher is None:
                return None, [f"鲜料投料凭单 {voucher_id} 不存在"], False
            replay = voucher.setdefault("幂等登记", {}).get(idem_key)
            if replay is not None:
                # 提交投料后响应中断、重新打开原加工草稿重试：已用重量保留且不重复入账
                return voucher, [], True
            if voucher.get("status") == "已结清":
                return None, ["凭单已结清，未交接数量为 0，不能继续投料"], False
            unhanded = to_kg(voucher.get("未交接公斤"))
            if qty > unhanded:
                return None, [
                    f"实投 {qty} 公斤超过凭单未交接数量 {unhanded} 公斤，已核销的料不能再领"
                ], False
            harvest = store.find_by_field(
                HARVEST_MODULE, "登记编号", voucher.get("关联采收批次", "")
            )
            if harvest is None or harvest.get("status") not in (HARVEST_CONFIRMED, "已撤回"):
                return None, ["原采收批次失效，投料无法回到原采收编号入账"], False

            used = round(to_kg(voucher.get("已用公斤")) + qty, 3)
            voucher["已用公斤"] = used
            voucher["未交接公斤"] = round(to_kg(voucher.get("领取公斤")) - used, 3)
            voucher["status"] = _voucher_status(voucher)
            voucher["状态"] = voucher["status"]
            voucher["pending"] = voucher["status"] != "已结清"

            draft = self._ensure_processing_draft(voucher, payload)
            line = {
                "凭单编号": voucher.get("凭单编号"),
                "采收编号": voucher.get("关联采收批次"),
                "实投公斤": qty,
                "登记时间": _now(),
                "幂等键": idem_key,
                "加工班组": voucher.get("加工班组"),
            }
            draft.setdefault("投料明细", []).append(line)
            draft["已投鲜料公斤"] = round(
                to_kg(draft.get("已投鲜料公斤")) + qty, 3
            )
            draft.setdefault("幂等登记", {})[idem_key] = {
                "凭单编号": voucher.get("凭单编号"), "实投公斤": qty, "时间": line["登记时间"],
            }
            voucher.setdefault("投料记录", []).append(line)
            voucher["关联加工批次"] = draft.get("登记编号", "")
            voucher.setdefault("流转记录", []).append(
                {"时间": _now(), "动作": "投料核销", "数量公斤": qty,
                 "说明": f"实投进入加工批次 {draft.get('登记编号')}（原批次 {voucher.get('关联采收批次')}）"}
            )
            voucher["幂等登记"][idem_key] = {
                "实投公斤": qty, "加工批次": draft.get("登记编号"), "时间": line["登记时间"],
            }
            return voucher, [], False

    def _ensure_processing_draft(
        self, voucher: dict[str, Any], payload: dict[str, Any]
    ) -> dict[str, Any]:
        """找到凭单挂靠的加工草稿；没有则当场开一张同班组草稿，实投与原批次一同入账。"""
        rows = store.rows(PROCESSING_MODULE)
        draft = None
        processing_no = voucher.get("关联加工批次")
        if processing_no:
            draft = store.find_by_field(PROCESSING_MODULE, "登记编号", str(processing_no))
        if draft is not None:
            return draft
        new_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
        draft = {
            "id": new_id,
            "加工方法": str(payload.get("加工方法") or "待补录"),
            "加工日期": str(payload.get("加工日期") or _now()[:10]),
            "成品名称": str(payload.get("成品名称") or "待补录（鲜料投料草稿）"),
            "出品率": "",
            "登记编号": f"PROC-{new_id:03d}",
            "负责人": voucher.get("负责人") or voucher.get("加工班组"),
            "生效版本": "V0.1",
            "备注说明": f"加工班组 {voucher.get('加工班组')} 投料自动建草稿",
            "关联采收批次": voucher.get("关联采收批次"),
            "加工班组": voucher.get("加工班组"),
            "已投鲜料公斤": 0.0,
            "投料明细": [],
            "幂等登记": {},
            "status": "草稿",
            "pending": True,
            "abnormal": False,
        }
        rows.append(draft)
        return draft

    def return_goods(
        self, voucher_id: int, qty: float, remark: str = ""
    ) -> tuple[dict[str, Any] | None, list[str]]:
        """归还未交接鲜料：数量退回原采收批次的可分配余量，供其他班组调拨。"""
        qty = to_kg(qty)
        if qty <= 0:
            return None, ["归还公斤必须大于 0"]
        with store.edit_many(VOUCHER_MODULE, HARVEST_MODULE):
            voucher = store.find(VOUCHER_MODULE, voucher_id)
            if voucher is None:
                return None, [f"鲜料投料凭单 {voucher_id} 不存在"]
            unhanded = to_kg(voucher.get("未交接公斤"))
            if qty > unhanded:
                return None, [
                    f"归还 {qty} 公斤超过凭单未交接数量 {unhanded} 公斤，已核销投产部分不能归还"
                ]
            voucher["领取公斤"] = round(to_kg(voucher.get("领取公斤")) - qty, 3)
            voucher["未交接公斤"] = round(unhanded - qty, 3)
            voucher["status"] = _voucher_status(voucher)
            voucher["状态"] = voucher["status"]
            voucher["pending"] = voucher["status"] != "已结清"
            voucher.setdefault("流转记录", []).append(
                {"时间": _now(), "动作": "归还调拨", "数量公斤": qty,
                 "说明": f"退回采收 {voucher.get('关联采收批次')} 可分配余量。{remark}".strip()}
            )
            return voucher, []

    def reweigh(
        self, harvest_id: int, new_weight: float, reason: str
    ) -> tuple[dict[str, Any] | None, list[str]]:
        """复磅更正采收总重：保留审计轨迹；已投产重量仍可核查，超额预留转为缺口。"""
        new_weight = to_kg(new_weight)
        if new_weight < 0:
            return None, ["复磅重量不能为负数"]
        if not reason.strip():
            return None, ["复磅更正必须填写原因"]
        with store.edit_many(HARVEST_MODULE, VOUCHER_MODULE):
            harvest = store.find(HARVEST_MODULE, harvest_id)
            if harvest is None:
                return None, [f"采收批次 {harvest_id} 不存在"]
            if harvest.get("status") != HARVEST_CONFIRMED:
                return None, [f"采收 {harvest.get('登记编号')} 状态为 {harvest.get('status')}，仅已确认批次可复磅"]
            info = self.allocation(harvest)
            if new_weight < info["已核销公斤"]:
                return None, [
                    f"复磅后 {new_weight} 公斤低于已核销投产 {info['已核销公斤']} 公斤，"
                    "已进入切制的重量无法回退，请先核对称重单"
                ]
            old_weight = to_kg(harvest.get("鲜重公斤"))
            harvest.setdefault("复磅记录", []).append({
                "时间": _now(),
                "原重量公斤": old_weight,
                "新重量公斤": new_weight,
                "更正原因": reason,
                "原生效版本": harvest.get("生效版本", ""),
            })
            harvest["鲜重公斤"] = str(new_weight)
            harvest["生效版本"] = self._bump_version(harvest.get("生效版本", "V1.0"))
            harvest["复磅记录"][-1]["新生效版本"] = harvest["生效版本"]
            return {"采收批次": harvest, "配额": self.allocation(harvest)}, []

    @staticmethod
    def _bump_version(version: str) -> str:
        try:
            numeric = float(str(version).upper().removeprefix("V"))
            return f"V{numeric + 0.1:.1f}"
        except ValueError:
            return f"{version}.1"

    # ---- 通用登记入口禁用：领料必须走 claim 配额校验 --------------------

    def create_entry(self, values: dict[str, Any]):  # type: ignore[override]
        return None, ["鲜料投料凭单不能直接登记，请通过领料看板的「领取投料」生成"]
