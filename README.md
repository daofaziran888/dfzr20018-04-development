# 中药材种植溯源管理平台

种植户、质检员和采购商协作管理中药材从种源选育、田间管理、采收加工到流通溯源的全链条数据，确保每批药材可追溯至具体地块与农事操作。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              业务模块配置
│   ├── src/views/MaterialBoard.vue  鲜料领料看板（按批次展示鲜料余量）
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/routers/material.py  鲜料领料看板：余量/待办/领取/投料/归还/复磅
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 种源管理 | `seed_source` | 种源档案 | 品种名称、种源产地、供应单位 |
| 地块台账 | `plot` | 种植地块 | 地块编号、面积亩数、土壤类型 |
| 农事记录 | `cultivation` | 农事台账 | 操作类型、操作日期、使用农资 |
| 农药施用 | `pesticide` | 施药记录 | 农药名称、稀释倍数、施用面积 |
| 施肥管理 | `fertilizer` | 施肥记录 | 肥料名称、施用量、施用方式 |
| 灌溉排涝 | `irrigation` | 灌溉记录 | 灌溉方式、用水量、灌溉时段 |
| 生长观测 | `growth` | 观测记录 | 观测日期、株高厘米、叶片数 |
| 采收记录 | `harvest` | 采收批次 | 采收日期、采收部位、鲜重公斤 |
| 鲜料投料凭单 | `material_voucher` | 投料凭单 | 凭单编号、加工班组、领取/已用/未交接公斤 |
| 产地加工 | `processing` | 加工记录 | 加工方法、加工日期、成品名称 |
| 质量检测 | `quality_test` | 检测报告 | 检测项目、检测标准、检测结果 |
| 仓储管理 | `warehouse` | 入库记录 | 批次编号、入库数量、仓储条件 |
| 溯源码 | `trace_code` | 溯源码 | 溯源码号、关联批次、生成日期 |
| 认证管理 | `certification` | 认证档案 | 认证类型、认证机构、发证日期 |
| 采购订单 | `purchase` | 订单 | 采购商、药材品种、订购数量 |
| 出库发运 | `shipment` | 发运单 | 发运批次、承运单位、发运日期 |
| 退货处理 | `return_order` | 退货单 | 退货原因、退货数量、申请日期 |
| 行情监测 | `price_trend` | 行情数据 | 药材品种、市场报价、报价日期 |
| 产量年报 | `annual_output` | 年报统计 | 统计年度、总产量公斤、平均亩产 |

## 鲜料领料看板

加工班组在「鲜料领料看板」（`/material-board`，后端 `/api/material/*`）按采收批次领取鲜料，
数据落在 `material_voucher` 模块，核心规则：

- **按批次余量**：看板逐批展示有效鲜重、已核销（已用）、未交接、可分配余量与缺口；
  未确认采收没有可领重量，已撤回采收停止新领料但旧凭单实际投产重量仍可查。
- **凭单两本账**：每笔投料必须回到原采收编号，凭单分别留存「已用公斤」（已核销投产）
  与「未交接公斤」（已领未交接、可归还调拨），状态为待交接/部分已投/已结清。
- **配额约束**：多个班组领取与归还后的预留合计不能超过采收当时有效的可分配重量，
  写操作在 `store.edit_many` 单事务内完成，`BEGIN IMMEDIATE` 串行并发领料。
- **投料幂等**：登记实用公斤必须带幂等键；响应中断后重开同一加工草稿重试，
  已用重量保留且不重复核销，实投公斤与原批次一同入加工草稿（`已投鲜料公斤`/`投料明细`）。
- **复磅更正**：复磅保留审计轨迹并递增生效版本；新重量不能低于已核销投产重量
  （已进切制无法回退），超额预留转为缺口，未交接料归还后余量重新释放。
- 待办接口 `/api/material/todo?team=班组&need_kg=数量` 返回未结清凭单、
  现有足量批次与等待批次的缺口/可归还调拨提示。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
