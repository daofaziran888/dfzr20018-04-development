"""鲜料领料看板全场景验证：覆盖领取、投料幂等、归还调拨、复磅更正与撤回约束。

运行：WORKBENCH_DB=runtime/test-scenario.sqlite3 .venv/bin/python tests/test_material_flow.py
使用独立数据库，不污染开发库。
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.material_voucher import MaterialVoucherService, to_kg  # noqa: E402
from app.services.harvest import HarvestService  # noqa: E402
from app.store import store  # noqa: E402

svc = MaterialVoucherService()
harvest_svc = HarvestService()
failures: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    print(f"{'PASS' if condition else 'FAIL'} - {name} {detail}")
    if not condition:
        failures.append(name)


def find_batch(board: dict, no: str) -> dict:
    return next(b for b in board["batches"] if b["采收编号"] == no)


# 1. 初始看板：100kg 批次甲班已领 60 未交接，余量 40
board = svc.board()
b4 = find_batch(board, "HARV-004")
check("初始有效重量100", b4["有效鲜重公斤"] == 100.0, str(b4))
check("初始未交接60", b4["未交接公斤"] == 60.0)
check("初始可分配余量40", b4["可分配余量公斤"] == 40.0)
check("初始允许领料", b4["允许领料"] is True)

# 2. 未确认采收没有可领重量
b5 = find_batch(board, "HARV-005")
check("未确认采收无余量", b5["有效鲜重公斤"] == 0.0 and b5["可分配余量公斤"] == 0.0)
check("未确认原因提示", "未确认" in b5["不可领取原因"])

# 3. 已撤回采收：旧凭单已用 35 仍可查，禁止新领料
b6 = find_batch(board, "HARV-006")
check("撤回批次有效重量为0", b6["有效鲜重公斤"] == 0.0)
check("撤回批次已核销保留35", b6["已核销公斤"] == 35.0)
check("撤回批次禁止领料", b6["允许领料"] is False and "撤回" in b6["不可领取原因"])
v, errs = svc.claim({"加工班组": "加工乙班", "关联采收批次": "HARV-006", "领取公斤": 10})
check("撤回批次领料被拒", v is None and errs)

# 4. 乙班待办：计划领 40，HARV-004 恰好足量；领 41 则进入等待并提示缺口/可归还调拨
todo40 = svc.todo("加工乙班", 40)
check("乙班待办有足量批次", any(x["采收编号"] == "HARV-004" for x in todo40["可领取批次"]))
todo41 = svc.todo("加工乙班", 41)
wait = next(x for x in todo41["等待足量批次"] if x["采收编号"] == "HARV-004")
check("待办显示缺口1", wait["缺口公斤"] == 1.0, str(wait))
check("待办提示可归还调拨60", wait["可归还调拨公斤"] == 60.0)

# 5. 乙班领取剩余 40：合计预留 100，不超过有效重量
v_yi, errs = svc.claim({"加工班组": "加工乙班", "关联采收批次": "HARV-004", "领取公斤": 40})
check("乙班领取40成功", v_yi is not None and not errs, str(errs))
b4 = find_batch(svc.board(), "HARV-004")
check("领取后余量为0", b4["可分配余量公斤"] == 0.0 and b4["未交接公斤"] == 100.0)

# 6. 超额领取被拒：两个班组合计不能超过当时有效可分配重量
v_over, errs = svc.claim({"加工班组": "加工丙班", "关联采收批次": "HARV-004", "领取公斤": 1})
check("超额领料被拒", v_over is None and "可分配余量" in "；".join(errs), str(errs))

# 7. 甲班凭 MV-0001 登记实用公斤（部分货进入切制）
mv1 = store.find_by_field("material_voucher", "凭单编号", "MV-0001")
v1, errs, replayed = svc.feed(mv1["id"], {"实投公斤": 25, "幂等键": "idem-feed-1",
                                "加工方法": "清洗→切片", "成品名称": "党参片"})
check("甲班投料25成功", v1 is not None and not errs and not replayed, str(errs))
check("凭单已用25", to_kg(v1["已用公斤"]) == 25.0)
check("凭单未交接35", to_kg(v1["未交接公斤"]) == 35.0)
check("凭单转部分已投", v1["status"] == "部分已投")

# 8. 幂等：响应中断后重试，已用重量保留且不重复核销
v1b, errs, replayed = svc.feed(mv1["id"], {"实投公斤": 25, "幂等键": "idem-feed-1"})
check("幂等重放不重复核销", to_kg(v1b["已用公斤"]) == 25.0 and not errs and replayed)
check("加工草稿仍只有一条明细", len(store.find_by_field("processing", "登记编号", "PROC-101")["投料明细"]) == 1)
draft = store.find_by_field("processing", "登记编号", "PROC-101")
check("加工草稿保留已投25", to_kg(draft["已投鲜料公斤"]) == 25.0)
check("投料明细带原采收编号",
      draft["投料明细"][0]["采收编号"] == "HARV-004" and draft["投料明细"][0]["实投公斤"] == 25.0)
check("加工草稿幂等登记存在", "idem-feed-1" in draft["幂等登记"])

# 9. 已核销的料不能再领：再投超过未交接数量被拒
v_bad, errs, _ = svc.feed(mv1["id"], {"实投公斤": 36, "幂等键": "idem-feed-2"})
check("超未交接投料被拒", v_bad is None and "未交接" in "；".join(errs))

# 10. 复磅 100 -> 90：已投 25 低于 90 可更正；总预留 100 产生 10 公斤缺口
res, errs = svc.reweigh(next(h["id"] for h in store.rows("harvest") if h["登记编号"] == "HARV-004"),
                        90, "复磅扣减夹带泥土")
check("复磅到90成功", res is not None and not errs, str(errs))
b4 = find_batch(svc.board(), "HARV-004")
check("复磅后有效90", b4["有效鲜重公斤"] == 90.0)
check("复磅后已核销仍25可核查", b4["已核销公斤"] == 25.0)
check("复磅后缺口10", b4["缺口公斤"] == 10.0)
check("复磅后余量0", b4["可分配余量公斤"] == 0.0)
h4 = store.find_by_field("harvest", "登记编号", "HARV-004")
check("复磅审计轨迹保留", len(h4["复磅记录"]) == 1 and h4["生效版本"] == "V1.1")

# 11. 复磅低于已核销投产重量被拒（已进切制不可回退）
res, errs = svc.reweigh(h4["id"], 20, "错误称重单")
check("复磅低于已核销被拒", res is None and "已核销" in "；".join(errs))

# 12. 甲班归还剩余未交接 35 中可调拨的部分 -> 余量释放，缺口按比例消解
v1_after, errs = svc.return_goods(mv1["id"], 35, "切制剩余调拨")
check("归还35成功", v1_after is not None and not errs, str(errs))
check("归还后甲班凭单已结清", v1_after["status"] == "已结清" and to_kg(v1_after["未交接公斤"]) == 0)
b4 = find_batch(svc.board(), "HARV-004")
# 有效90，已核销25，乙班未交接40，预留65 -> 余量25，缺口0
check("归还后余量释放25", b4["可分配余量公斤"] == 25.0, str(b4))
check("归还后缺口清零", b4["缺口公斤"] == 0.0)

# 13. 乙班此时可从待办查到足量 25 公斤的领取窗口
todo25 = svc.todo("加工丙班", 25)
check("归还后待办出现足量批次",
      any(x["采收编号"] == "HARV-004" and x["可分配余量公斤"] >= 25 for x in todo25["可领取批次"]))

# 14. 乙班投料 40 全部投产，凭单结清，已投计入原采收批次
mv2_id = v_yi["id"]
v2, errs, _ = svc.feed(mv2_id, {"实投公斤": 40, "幂等键": "idem-yi-feed"})
check("乙班40全部投产", v2 is not None and v2["status"] == "已结清" and not errs, str(errs))
b4 = find_batch(svc.board(), "HARV-004")
check("最终已核销65", b4["已核销公斤"] == 65.0)
check("最终未交接0", b4["未交接公斤"] == 0.0)
check("最终余量25", b4["可分配余量公斤"] == 25.0)

# 15. 采收撤回约束：仍有未交接凭单的批次不能撤回（构造新领料后撤回）
v_z, _ = svc.claim({"加工班组": "加工丁班", "关联采收批次": "HARV-004", "领取公斤": 5})
entry, msg = harvest_svc.run_action(h4["id"], "撤回记录")
check("有未交接料时撤回被拒", entry is None and "未交接" in msg, msg)
svc.return_goods(v_z["id"], 5)
# 乙班已结清、甲班已结清、丁班已归还 -> 无未交接，但已核销 65；撤回仍允许（规则只挡未交接）
entry, msg = harvest_svc.run_action(h4["id"], "撤回记录")
check("无未交接料时撤回放行", entry is not None and entry["status"] == "已撤回", msg)
# 撤回后旧凭单实际投产重量仍可查
b4 = find_batch(svc.board(), "HARV-004")
check("撤回后已核销65仍可查", b4["已核销公斤"] == 65.0 and b4["允许领料"] is False)

# 16. 通用登记入口被禁用，必须走看板领取
v_direct, errs = svc.create_entry({"加工班组": "x", "关联采收批次": "HARV-004", "领取公斤": 1})
check("通用登记入口禁用", v_direct is None and "领料看板" in errs[0])

print()
if failures:
    print(f"{len(failures)} 项失败：{failures}")
    sys.exit(1)
print("全部场景验证通过")
