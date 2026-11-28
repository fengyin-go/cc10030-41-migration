<template>
  <section class="audit-panel" data-testid="clearance-audit-panel">
    <header class="audit-head">
      <div>
        <h3>
          审核协议
          <span class="protocol-badge" data-testid="protocol-version">{{ protocolLabel }}</span>
        </h3>
        <p class="audit-desc">{{ protocolMessage }}</p>
      </div>
      <button class="btn" type="button" data-testid="refresh-protocol" @click="refreshProtocol">
        刷新协议
      </button>
    </header>

    <div class="audit-grid">
      <label class="create-field">
        <span>申报单号</span>
        <input
          v-model="declarationInput"
          data-testid="audit-declaration-id"
          placeholder="例如 3"
          inputmode="numeric"
        />
      </label>
      <label class="create-field">
        <span>挂靠编号（新版办理单必填）</span>
        <input
          v-model="portCallInput"
          data-testid="audit-port-call-id"
          placeholder="新版办理单指定已确认的挂靠编号"
          inputmode="numeric"
        />
      </label>
    </div>

    <div class="page-actions audit-actions">
      <button class="btn" type="button" data-testid="legacy-audit" :disabled="busy" @click="submitLegacy">
        旧页审核申报
      </button>
      <button
        class="btn primary"
        type="button"
        data-testid="explicit-audit"
        :disabled="busy || !newEntryAvailable"
        @click="submitExplicit"
      >
        新版指定挂靠办理
      </button>
      <button class="btn ghost" type="button" data-testid="query-audit-result" :disabled="busy" @click="queryResult">
        按原申报单号查结果
      </button>
    </div>

    <p v-if="proposalHint" class="audit-hint" data-testid="audit-hint">{{ proposalHint }}</p>

    <div v-if="review" class="audit-review" data-testid="clearance-audit-review">
      <p class="audit-marker" data-testid="declaration-marker">{{ review.marker }}</p>
      <table class="data-table">
        <thead>
          <tr>
            <th>办理单号</th>
            <th>挂靠编号</th>
            <th>来源协议</th>
            <th>状态</th>
            <th>签发时间</th>
            <th>放行时间</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in review.results" :key="item.id" :data-testid="`audit-result-${item.id}`">
            <td>{{ item['办理单号'] ?? '—' }}</td>
            <td>{{ item['挂靠编号'] ?? '—' }}</td>
            <td>{{ item['来源协议'] }}</td>
            <td>{{ item['状态'] }}</td>
            <td>{{ item['签发时间'] ?? '—' }}</td>
            <td>{{ item['放行时间'] ?? '—' }}</td>
          </tr>
          <tr v-if="!review.results.length">
            <td colspan="6" class="empty-state">该申报单尚无港次审核结果</td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  auditByLegacyAction,
  auditWithPortCall,
  loadAuditProtocol,
  loadClearanceAudit,
} from '@/api/audit-protocol'
import type { AuditProtocolInfo, AuditActionResult, ClearanceAuditPacket } from '@/data/types'
import { declarationReview, legacyOutcomeHint, newEntryEnabled } from '@/domain/clearance'

const protocol = ref<AuditProtocolInfo | null>(null)
const packet = ref<ClearanceAuditPacket | null>(null)
const declarationInput = ref('')
const portCallInput = ref('')
const busy = ref(false)
const proposalHint = ref('')

const protocolLabel = computed(() => {
  if (!protocol.value) return '读取中…'
  return protocol.value.new_protocol_enabled ? '新版 v2' : '兼容旧版 v1'
})
const protocolMessage = computed(() => protocol.value?.message ?? '正在读取审核协议')
const newEntryAvailable = computed(() =>
  protocol.value ? newEntryEnabled(protocol.value['协议版本']) : true,
)
const review = computed(() => (packet.value ? declarationReview(packet.value) : null))

async function refreshProtocol() {
  try {
    protocol.value = await loadAuditProtocol()
  } catch {
    protocol.value = null
  }
}

async function queryResultFor(id: number) {
  try {
    packet.value = await loadClearanceAudit(id)
  } catch {
    packet.value = null
  }
}

async function queryResult() {
  const id = Number(declarationInput.value)
  if (!Number.isInteger(id) || id <= 0) {
    proposalHint.value = '请先填写有效的申报单号'
    return
  }
  busy.value = true
  try {
    packet.value = await loadClearanceAudit(id)
    proposalHint.value = packet.value.message
  } catch (error) {
    proposalHint.value = error instanceof Error ? error.message : '查询失败'
  } finally {
    busy.value = false
  }
}

async function applyOutcome(result: AuditActionResult, id: number) {
  proposalHint.value = legacyOutcomeHint(result.code, result.message)
  await queryResultFor(id)
}

async function submitLegacy() {
  const id = Number(declarationInput.value)
  if (!Number.isInteger(id) || id <= 0) {
    proposalHint.value = '请先填写有效的申报单号'
    return
  }
  busy.value = true
  try {
    const result = await auditByLegacyAction(id)
    await applyOutcome(result, id)
  } catch (error) {
    proposalHint.value = error instanceof Error ? error.message : '审核申报失败'
  } finally {
    busy.value = false
  }
}

async function submitExplicit() {
  const id = Number(declarationInput.value)
  const portCallId = Number(portCallInput.value)
  if (!Number.isInteger(id) || id <= 0) {
    proposalHint.value = '请先填写有效的申报单号'
    return
  }
  if (!Number.isInteger(portCallId) || portCallId <= 0) {
    proposalHint.value = '新版办理单必须填写已确认的挂靠编号'
    return
  }
  busy.value = true
  try {
    const result = await auditWithPortCall(id, portCallId)
    await applyOutcome(result, id)
  } catch (error) {
    proposalHint.value = error instanceof Error ? error.message : '办理审核失败'
  } finally {
    busy.value = false
  }
}

onMounted(refreshProtocol)
</script>
