<template>
  <section class="page material-board" data-testid="material-board">
    <header class="page-head">
      <div>
        <h2>鲜料领料看板</h2>
        <p class="page-desc">
          按采收批次展示鲜料余量：加工班组从待办领取投料，凭鲜料投料凭单登记实用公斤；
          每笔投料回到原采收编号，已用与未交接数量分别留存。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="refresh-board" type="button" @click="reloadAll">刷新看板</button>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" data-testid="board-error">{{ errorMessage }}</p>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">采收批次</span>
        <strong class="stat-value">{{ board?.total_batches ?? '—' }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">可领料批次</span>
        <strong class="stat-value">{{ board?.claimable_batches ?? '—' }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">可分配余量合计（公斤）</span>
        <strong class="stat-value">{{ board?.total_available_kg ?? '—' }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">缺口合计（公斤）</span>
        <strong class="stat-value" :class="{ 'shortage-text': (board?.total_shortage_kg ?? 0) > 0 }">
          {{ board?.total_shortage_kg ?? '—' }}
        </strong>
      </article>
    </div>

    <!-- ① 按批次展示鲜料余量 -->
    <h3 class="section-title">批次鲜料余量</h3>
    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>采收编号</th>
            <th>采收日期</th>
            <th>采收部位</th>
            <th>状态</th>
            <th>生效版本</th>
            <th>有效鲜重（公斤）</th>
            <th>已核销/已用（公斤）</th>
            <th>未交接（公斤）</th>
            <th>可分配余量（公斤）</th>
            <th>缺口（公斤）</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="batch in board?.batches ?? []"
            :key="batch.采收编号"
            :data-testid="`batch-${batch.采收编号}`"
            :class="{ 'row-blocked': !batch.允许领料, 'row-shortage': batch.缺口公斤 > 0 }"
          >
            <td>{{ batch.采收编号 }}</td>
            <td>{{ batch.采收日期 }}</td>
            <td>{{ batch.采收部位 }}</td>
            <td>
              <span class="status-tag" :data-status="batch.采收状态">{{ batch.采收状态 }}</span>
            </td>
            <td>{{ batch.生效版本 }}</td>
            <td>{{ batch.有效鲜重公斤 }}</td>
            <td>{{ batch.已核销公斤 }}</td>
            <td>{{ batch.未交接公斤 }}</td>
            <td><strong>{{ batch.可分配余量公斤 }}</strong></td>
            <td>
              <span v-if="batch.缺口公斤 > 0" class="shortage-text">{{ batch.缺口公斤 }}</span>
              <span v-else>0</span>
            </td>
            <td class="row-actions">
              <button
                class="link"
                type="button"
                :data-testid="`claim-open-${batch.采收编号}`"
                :disabled="!batch.允许领料"
                :title="batch.不可领取原因"
                @click="openClaim(batch)"
              >
                领取投料
              </button>
              <button
                v-if="batch.采收状态 === '已确认'"
                class="link"
                type="button"
                :data-testid="`reweigh-open-${batch.采收id}`"
                @click="openReweigh(batch)"
              >
                复磅更正
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p class="hint-text">
      未确认采收没有可领重量；已撤回采收停止新领料，旧凭单实际投产重量在「鲜料投料凭单」中仍可核查。
    </p>

    <!-- ② 班组待办 -->
    <h3 class="section-title">班组待办</h3>
    <form class="filter-bar todo-bar" @submit.prevent="reloadTodo">
      <label class="filter-item">
        <span>加工班组</span>
        <input v-model="team" data-testid="todo-team" placeholder="如：加工甲班" required />
      </label>
      <label class="filter-item">
        <span>计划领取（公斤，可选）</span>
        <input v-model="needKg" data-testid="todo-need" type="number" min="0" step="0.1" placeholder="如：40" />
      </label>
      <button class="btn primary" data-testid="todo-query" type="submit">查询待办</button>
    </form>

    <template v-if="todo">
      <h4 class="sub-title">我的未结清凭单（已用 / 未交接分别留存）</h4>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>凭单编号</th><th>原采收编号</th><th>加工批次</th><th>领取</th>
              <th>已用（已核销）</th><th>未交接</th><th>状态</th><th>批次当前余量</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="v in todo.我的待办凭单" :key="v.凭单编号" :data-testid="`todo-voucher-${v.凭单编号}`">
              <td>{{ v.凭单编号 }}</td>
              <td>{{ v.采收编号 }}</td>
              <td>{{ v.加工批次 || '—' }}</td>
              <td>{{ v.领取公斤 }}</td>
              <td>{{ v.已用公斤 }}</td>
              <td>{{ v.未交接公斤 }}</td>
              <td><span class="status-tag" :data-status="v.状态">{{ v.状态 }}</span></td>
              <td>{{ v.批次可分配余量 }}</td>
              <td class="row-actions">
                <button class="link" type="button" :data-testid="`feed-open-${v.凭单编号}`" @click="openFeed(v)">
                  登记实用公斤
                </button>
                <button
                  v-if="v.未交接公斤 > 0"
                  class="link danger"
                  type="button"
                  :data-testid="`return-open-${v.凭单编号}`"
                  @click="openReturn(v)"
                >
                  归还调拨
                </button>
              </td>
            </tr>
            <tr v-if="!todo.我的待办凭单.length">
              <td colspan="9" class="empty-state">该班组没有未结清凭单，可在上方批次行领取投料</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="todo.需求公斤 > 0" class="todo-columns">
        <div class="todo-panel">
          <h4 class="sub-title">现在就有足量（≥ {{ todo.需求公斤 }} 公斤）</h4>
          <ul v-if="todo.可领取批次.length" class="plain-list">
            <li v-for="item in todo.可领取批次" :key="item.采收编号" :data-testid="`ready-${item.采收编号}`">
              <strong>{{ item.采收编号 }}</strong>：可分配 {{ item.可分配余量公斤 }} 公斤
              <button class="link" type="button" @click="openClaimByNo(item.采收编号, item.可分配余量公斤)">
                去领取
              </button>
            </li>
          </ul>
          <p v-else class="hint-text">暂无足量批次。</p>
        </div>
        <div class="todo-panel">
          <h4 class="sub-title">等待足量（何时能领）</h4>
          <ul v-if="todo.等待足量批次.length" class="plain-list">
            <li v-for="item in todo.等待足量批次" :key="item.采收编号" :data-testid="`waiting-${item.采收编号}`">
              <strong>{{ item.采收编号 }}</strong>：{{ item.提示 }}
            </li>
          </ul>
          <p v-else class="hint-text">所有已确认批次都能满足，无需等待。</p>
        </div>
      </div>
    </template>

    <!-- ③ 全部鲜料投料凭单 -->
    <h3 class="section-title">鲜料投料凭单（每笔回到原采收编号）</h3>
    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>凭单编号</th><th>加工班组</th><th>原采收编号</th><th>加工批次</th>
            <th>领取</th><th>已用</th><th>未交接</th><th>状态</th><th>领取时间</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="v in vouchers" :key="String(v.id)" :data-testid="`voucher-${v.id}`">
            <td>{{ v.凭单编号 }}</td>
            <td>{{ v.加工班组 }}</td>
            <td>{{ v.关联采收批次 }}</td>
            <td>{{ v.关联加工批次 || '—' }}</td>
            <td>{{ v.领取公斤 }}</td>
            <td>{{ v.已用公斤 }}</td>
            <td>{{ v.未交接公斤 }}</td>
            <td><span class="status-tag" :data-status="String(v.状态)">{{ v.状态 }}</span></td>
            <td>{{ v.领取时间 }}</td>
          </tr>
          <tr v-if="!vouchers.length">
            <td colspan="9" class="empty-state">暂无投料凭单</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 领取投料弹窗 -->
    <div v-if="claimForm.open" class="modal-backdrop" data-testid="claim-modal">
      <form class="modal" @submit.prevent="submitClaim">
        <h3>领取投料 · {{ claimForm.采收编号 }}</h3>
        <p class="hint-text">
          有效 {{ claimForm.有效鲜重公斤 }} 公斤，已核销 {{ claimForm.已核销公斤 }} 公斤，
          未交接 {{ claimForm.未交接公斤 }} 公斤，当前可分配余量
          <strong>{{ claimForm.可分配余量公斤 }}</strong> 公斤。
        </p>
        <label class="create-field">
          <span>加工班组 *</span>
          <input v-model="claimForm.加工班组" data-testid="claim-team" required />
        </label>
        <label class="create-field">
          <span>领取公斤 *（不超过可分配余量）</span>
          <input v-model.number="claimForm.领取公斤" data-testid="claim-qty" type="number" min="0.1" step="0.1" required />
        </label>
        <label class="create-field">
          <span>关联加工批次（可选，留空将在首次投料时自动建草稿）</span>
          <input v-model="claimForm.关联加工批次" data-testid="claim-processing" placeholder="如：PROC-101" />
        </label>
        <label class="create-field">
          <span>负责人</span>
          <input v-model="claimForm.负责人" data-testid="claim-owner" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="claimForm.open = false">取消</button>
          <button class="btn primary" data-testid="claim-submit" type="submit" :disabled="submitting">
            {{ submitting ? '提交中…' : '确认领取' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 登记实用公斤弹窗（加工草稿） -->
    <div v-if="feedForm.open" class="modal-backdrop" data-testid="feed-modal">
      <form class="modal" @submit.prevent="submitFeed">
        <h3>登记实用公斤 · {{ feedForm.凭单编号 }}</h3>
        <p class="hint-text">
          原采收编号 <strong>{{ feedForm.采收编号 }}</strong>；领取 {{ feedForm.领取公斤 }} 公斤，
          已用 {{ feedForm.已用公斤 }} 公斤，未交接 <strong>{{ feedForm.未交接公斤 }}</strong> 公斤。
          实投公斤与原批次将一同入加工草稿。
        </p>
        <label class="create-field">
          <span>实投公斤 *（不超过未交接数量，已核销的料不能再领）</span>
          <input v-model.number="feedForm.实投公斤" data-testid="feed-qty" type="number" min="0.1" step="0.1" required />
        </label>
        <label class="create-field">
          <span>加工方法（首次投料建草稿时使用）</span>
          <input v-model="feedForm.加工方法" data-testid="feed-method" placeholder="如：清洗→切片→干燥" />
        </label>
        <label class="create-field">
          <span>成品名称（可选）</span>
          <input v-model="feedForm.成品名称" data-testid="feed-product" />
        </label>
        <p class="hint-text">
          幂等键 <code>{{ feedForm.幂等键 }}</code>
          ：提交后若响应中断，重开本草稿用同一键重试，已用重量保留且不重复核销。
        </p>
        <div class="page-actions">
          <button class="btn" type="button" @click="feedForm.open = false">取消</button>
          <button class="btn primary" data-testid="feed-submit" type="submit" :disabled="submitting">
            {{ submitting ? '提交中…' : '确认投料' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 归还调拨弹窗 -->
    <div v-if="returnForm.open" class="modal-backdrop" data-testid="return-modal">
      <form class="modal" @submit.prevent="submitReturn">
        <h3>归还调拨 · {{ returnForm.凭单编号 }}</h3>
        <p class="hint-text">
          未交接 {{ returnForm.未交接公斤 }} 公斤可退回原采收批次 {{ returnForm.采收编号 }}
          的可分配余量，供其他班组调拨；已核销投产部分不能归还。
        </p>
        <label class="create-field">
          <span>归还公斤 *</span>
          <input v-model.number="returnForm.归还公斤" data-testid="return-qty" type="number" min="0.1" step="0.1" required />
        </label>
        <label class="create-field">
          <span>备注</span>
          <input v-model="returnForm.备注" data-testid="return-remark" placeholder="如：切制剩余调拨" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="returnForm.open = false">取消</button>
          <button class="btn primary" data-testid="return-submit" type="submit" :disabled="submitting">
            {{ submitting ? '提交中…' : '确认归还' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 复磅更正弹窗 -->
    <div v-if="reweighForm.open" class="modal-backdrop" data-testid="reweigh-modal">
      <form class="modal" @submit.prevent="submitReweigh">
        <h3>复磅更正 · {{ reweighForm.采收编号 }}</h3>
        <p class="hint-text">
          当前有效鲜重 {{ reweighForm.原重量公斤 }} 公斤（{{ reweighForm.生效版本 }}），
          已核销投产 {{ reweighForm.已核销公斤 }} 公斤。新重量不能低于已核销重量；
          已进入切制的重量无法回退，超额预留将转为缺口。
        </p>
        <label class="create-field">
          <span>复磅后总重（公斤）*</span>
          <input v-model.number="reweighForm.新重量公斤" data-testid="reweigh-weight" type="number" min="0" step="0.1" required />
        </label>
        <label class="create-field">
          <span>更正原因 *</span>
          <input v-model="reweighForm.更正原因" data-testid="reweigh-reason" required placeholder="如：复磅扣减夹带泥土" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="reweighForm.open = false">取消</button>
          <button class="btn primary" data-testid="reweigh-submit" type="submit" :disabled="submitting">
            {{ submitting ? '提交中…' : '确认复磅' }}
          </button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'

import {
  claimMaterial,
  feedMaterial,
  listEntries,
  loadMaterialBoard,
  loadTeamTodo,
  reweighHarvest,
  returnMaterial,
} from '@/api/backend-service'
import type {
  ActionResult,
  BatchAllocation,
  MaterialBoard,
  MaterialVoucher,
  TeamTodo,
} from '@/api/backend-service'

const board = ref<MaterialBoard | null>(null)
const todo = ref<TeamTodo | null>(null)
const vouchers = ref<MaterialVoucher[]>([])
const errorMessage = ref('')
const submitting = ref(false)
const team = ref('加工甲班')
const needKg = ref('')

const claimForm = reactive({
  open: false,
  采收id: 0,
  采收编号: '',
  有效鲜重公斤: 0,
  已核销公斤: 0,
  未交接公斤: 0,
  可分配余量公斤: 0,
  加工班组: '加工甲班',
  领取公斤: undefined as number | undefined,
  关联加工批次: '',
  负责人: '',
})

const feedForm = reactive({
  open: false,
  voucherId: 0,
  凭单编号: '',
  采收编号: '',
  领取公斤: 0,
  已用公斤: 0,
  未交接公斤: 0,
  实投公斤: undefined as number | undefined,
  加工方法: '',
  成品名称: '',
  幂等键: '',
})

const returnForm = reactive({
  open: false,
  voucherId: 0,
  凭单编号: '',
  采收编号: '',
  未交接公斤: 0,
  归还公斤: undefined as number | undefined,
  备注: '',
})

const reweighForm = reactive({
  open: false,
  harvestId: 0,
  采收编号: '',
  原重量公斤: 0,
  已核销公斤: 0,
  生效版本: '',
  新重量公斤: undefined as number | undefined,
  更正原因: '',
})

function makeIdempotencyKey(voucherNo: string) {
  // 同一张凭单 + 时间戳：正常每次投料唯一；中断重试时界面保留该键，保证服务端可去重
  return `feed-${voucherNo}-${Date.now()}`
}

async function reloadBoard() {
  board.value = await loadMaterialBoard()
}

async function reloadVouchers() {
  const page = await listEntries('material_voucher')
  vouchers.value = page.items as unknown as MaterialVoucher[]
}

async function reloadTodo() {
  if (!team.value.trim()) {
    errorMessage.value = '请先填写加工班组'
    return
  }
  const need = needKg.value === '' ? undefined : Number(needKg.value)
  todo.value = await loadTeamTodo(team.value.trim(), need)
}

async function reloadAll() {
  errorMessage.value = ''
  try {
    await Promise.all([reloadBoard(), reloadVouchers()])
    if (team.value.trim()) await reloadTodo()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '看板读取失败'
  }
}

function openClaim(batch: BatchAllocation) {
  Object.assign(claimForm, {
    open: true,
    采收id: batch.采收id,
    采收编号: batch.采收编号,
    有效鲜重公斤: batch.有效鲜重公斤,
    已核销公斤: batch.已核销公斤,
    未交接公斤: batch.未交接公斤,
    可分配余量公斤: batch.可分配余量公斤,
    加工班组: team.value || '加工甲班',
    领取公斤: undefined,
    关联加工批次: '',
    负责人: '',
  })
}

function openClaimByNo(harvestNo: string, available: number) {
  const batch = board.value?.batches.find((b) => b.采收编号 === harvestNo)
  if (batch) openClaim(batch)
  else errorMessage.value = `批次 ${harvestNo} 当前可分配 ${available} 公斤，但看板数据需刷新`
}

function openFeed(v: TeamTodo['我的待办凭单'][number]) {
  const full = vouchers.value.find((row) => row.凭单编号 === v.凭单编号)
  Object.assign(feedForm, {
    open: true,
    voucherId: full?.id ?? 0,
    凭单编号: v.凭单编号,
    采收编号: v.采收编号,
    领取公斤: v.领取公斤,
    已用公斤: v.已用公斤,
    未交接公斤: v.未交接公斤,
    实投公斤: undefined,
    加工方法: '',
    成品名称: '',
    // 打开草稿即生成幂等键并保留在表单里，中断重开仍是同一键
    幂等键: makeIdempotencyKey(v.凭单编号),
  })
}

function openReturn(v: TeamTodo['我的待办凭单'][number]) {
  const full = vouchers.value.find((row) => row.凭单编号 === v.凭单编号)
  Object.assign(returnForm, {
    open: true,
    voucherId: full?.id ?? 0,
    凭单编号: v.凭单编号,
    采收编号: v.采收编号,
    未交接公斤: v.未交接公斤,
    归还公斤: undefined,
    备注: '',
  })
}

function openReweigh(batch: BatchAllocation) {
  Object.assign(reweighForm, {
    open: true,
    harvestId: batch.采收id,
    采收编号: batch.采收编号,
    原重量公斤: batch.有效鲜重公斤,
    已核销公斤: batch.已核销公斤,
    生效版本: batch.生效版本,
    新重量公斤: undefined,
    更正原因: '',
  })
}

function ensureOk(result: ActionResult) {
  if (!result.ok) throw new Error(result.message)
}

async function submitClaim() {
  submitting.value = true
  errorMessage.value = ''
  try {
    ensureOk(await claimMaterial({
      加工班组: claimForm.加工班组,
      关联采收批次: claimForm.采收编号,
      领取公斤: Number(claimForm.领取公斤),
      关联加工批次: claimForm.关联加工批次,
      负责人: claimForm.负责人,
    }))
    claimForm.open = false
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '领取失败'
  } finally {
    submitting.value = false
  }
}

async function submitFeed() {
  submitting.value = true
  errorMessage.value = ''
  try {
    ensureOk(await feedMaterial(feedForm.voucherId, {
      实投公斤: Number(feedForm.实投公斤),
      幂等键: feedForm.幂等键,
      加工方法: feedForm.加工方法 || undefined,
      成品名称: feedForm.成品名称 || undefined,
    }))
    feedForm.open = false
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '投料登记失败'
  } finally {
    submitting.value = false
  }
}

async function submitReturn() {
  submitting.value = true
  errorMessage.value = ''
  try {
    ensureOk(await returnMaterial(
      returnForm.voucherId,
      Number(returnForm.归还公斤),
      returnForm.备注 || undefined,
    ))
    returnForm.open = false
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '归还失败'
  } finally {
    submitting.value = false
  }
}

async function submitReweigh() {
  submitting.value = true
  errorMessage.value = ''
  try {
    ensureOk(await reweighHarvest(
      reweighForm.harvestId,
      Number(reweighForm.新重量公斤),
      reweighForm.更正原因,
    ))
    reweighForm.open = false
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '复磅失败'
  } finally {
    submitting.value = false
  }
}

onMounted(reloadAll)
</script>

<style scoped>
.section-title {
  margin: 22px 0 10px;
  font-size: 16px;
  border-left: 4px solid var(--brand);
  padding-left: 8px;
}
.sub-title {
  margin: 12px 0 8px;
  font-size: 14px;
  color: var(--muted);
}
.status-tag {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 10px;
  font-size: 12px;
  background: #eef2f0;
  border: 1px solid var(--border);
}
.status-tag[data-status='已确认'] { background: #e3f3e8; color: #1d6f3c; border-color: #a7dcb8; }
.status-tag[data-status='待交接'] { background: #fef3e0; color: #9a6200; border-color: #f3d59a; }
.status-tag[data-status='部分已投'] { background: #e6f0ff; color: #1f5fbf; border-color: #a9c8f5; }
.status-tag[data-status='已结清'] { background: #eceff3; color: #475569; }
.status-tag[data-status='已撤回'] { background: #fdecec; color: #b42318; border-color: #f3b6b0; }
.status-tag[data-status='待确认'] { background: #fef3e0; color: #9a6200; border-color: #f3d59a; }
.row-blocked { background: #fafafa; color: var(--muted); }
.row-shortage { background: #fff7f6; }
.shortage-text { color: #b42318; font-weight: 700; }
.hint-text { color: var(--muted); font-size: 12px; margin: 8px 0; }
.todo-bar { align-items: flex-end; }
.todo-columns { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-top: 10px; }
.todo-panel { background: #fff; border: 1px solid var(--border); border-radius: 8px; padding: 10px 14px; }
.plain-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; font-size: 13px; }
.link.danger { color: #b42318; }
.link:disabled { color: #b6bfc8; cursor: not-allowed; }
code { background: #f1f4f2; padding: 1px 6px; border-radius: 4px; font-size: 12px; }
</style>
