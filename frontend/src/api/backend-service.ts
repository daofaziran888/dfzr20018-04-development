import { fetchJson, postJson } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult, CrossModuleResult } from '@/data/types'

export { moduleMeta }
export type { ActionResult }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const result: PageResult = await fetchJson(`/api/${key}?${query}`)
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  return await postJson(`/api/${key}`, { values })
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  return await postJson(`/api/${key}/${id}/actions`, { action })
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await fetch(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  return await fetchJson('/api/overview')
}

/** 跨模块关联查询：查询 target 模块中引用 source 模块中 sourceId 的记录 */
export async function crossModuleQuery(
  sourceModule: string,
  sourceId: number,
  targetModule: string,
  linkField?: string,
): Promise<CrossModuleResult> {
  const params = new URLSearchParams()
  if (linkField) params.set('link_field', linkField)
  const query = params.toString()
  return await fetchJson(`/api/cross/${sourceModule}/${sourceId}/${targetModule}${query ? '?' + query : ''}`)
}

/** 查看模块的跨模块引用关系 */
export async function moduleReferences(module: string): Promise<{
  module: string
  entity: string
  references_out: Record<string, string>
  referenced_by: { module: string; via_field: string }[]
}> {
  return await fetchJson(`/api/refs/${module}`)
}

/** 全程链路追踪：从任意模块的记录出发，获取完整上下游链路 */
export async function traceEntryChain(
  module: string,
  entryId: number,
): Promise<{
  entry: { module: string; id: number; data: Record<string, unknown> }
  upstream: { module: string; field: string; value: string; data: Record<string, unknown> }[]
  downstream: { module: string; field: string; value: string; data: Record<string, unknown> }[]
  upstream_count: number
  downstream_count: number
}> {
  return await fetchJson(`/api/trace/${module}/${entryId}`)
}

/** 全链路完整性校验：检查所有三条业务链路的跨模块引用是否都有效 */
export async function checkChains(): Promise<
  Record<string, { entries: number; errors: string[]; status: string }> & {
    _summary: { total_chains: number; total_errors: number; all_valid: boolean }
  }
> {
  return await fetchJson('/api/chains/check')
}
// ===== 鲜料领料看板 =====

export type BatchAllocation = {
  采收id: number
  采收编号: string
  采收日期: string
  采收部位: string
  采收状态: string
  生效版本: string
  有效鲜重公斤: number
  已核销公斤: number
  未交接公斤: number
  已预留合计公斤: number
  可分配余量公斤: number
  缺口公斤: number
  允许领料: boolean
  不可领取原因: string
  凭单数: number
  最近复磅: { 时间: string; 原重量公斤: number; 新重量公斤: number; 更正原因: string } | null
}

export type MaterialBoard = {
  generated_at: string
  total_batches: number
  claimable_batches: number
  total_available_kg: number
  total_shortage_kg: number
  batches: BatchAllocation[]
}

export type TeamTodo = {
  加工班组: string
  需求公斤: number
  generated_at: string
  我的待办凭单: {
    凭单编号: string
    采收编号: string
    加工批次: string
    领取公斤: number
    已用公斤: number
    未交接公斤: number
    状态: string
    领取时间: string
    批次可分配余量: number
  }[]
  可领取批次: { 采收编号: string; 可分配余量公斤: number; 需求公斤: number }[]
  等待足量批次: {
    采收编号: string
    需求公斤: number
    当前可分配余量公斤: number
    缺口公斤: number
    可归还调拨公斤: number
    提示: string
  }[]
}

export type MaterialVoucher = EntryRow & {
  凭单编号: string
  加工班组: string
  关联采收批次: string
  关联加工批次: string
  领取公斤: number
  已用公斤: number
  未交接公斤: number
  投料记录: { 凭单编号: string; 采收编号: string; 实投公斤: number; 登记时间: string; 幂等键: string }[]
  流转记录: { 时间: string; 动作: string; 数量公斤: number; 说明: string }[]
}

/** 按采收批次展示鲜料余量的领料看板 */
export async function loadMaterialBoard(): Promise<MaterialBoard> {
  return await fetchJson('/api/material/board')
}

/** 班组待办：未结清凭单与各批次何时有足量 */
export async function loadTeamTodo(team: string, needKg?: number): Promise<TeamTodo> {
  const params = new URLSearchParams({ team })
  if (needKg !== undefined && Number.isFinite(needKg)) params.set('need_kg', String(needKg))
  return await fetchJson(`/api/material/todo?${params.toString()}`)
}

/** 班组从待办领取投料，生成鲜料投料凭单 */
export async function claimMaterial(
  values: Record<string, string | number>,
): Promise<ActionResult> {
  return await postJson('/api/material/vouchers', { values })
}

/** 凭鲜料投料凭单登记实用公斤（幂等键保证中断重试不重复核销） */
export async function feedMaterial(
  voucherId: number,
  payload: { 实投公斤: number; 幂等键: string; 加工方法?: string; 加工日期?: string; 成品名称?: string },
): Promise<ActionResult> {
  return await postJson(`/api/material/vouchers/${voucherId}/feed`, payload)
}

/** 归还未交接鲜料，释放原采收批次可分配余量 */
export async function returnMaterial(
  voucherId: number,
  归还公斤: number,
  备注?: string,
): Promise<ActionResult> {
  return await postJson(`/api/material/vouchers/${voucherId}/return`, { 归还公斤, 备注 })
}

/** 采收复磅更正：已投产重量仍可核查，超额预留转为缺口 */
export async function reweighHarvest(
  harvestId: number,
  新重量公斤: number,
  更正原因: string,
): Promise<ActionResult> {
  return await postJson(`/api/material/harvests/${harvestId}/reweigh`, { 新重量公斤, 更正原因 })
}
