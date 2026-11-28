<template>
  <section class="audit-panel" data-testid="port-call-release-panel">
    <header class="audit-head">
      <div>
        <h3>港口放行核对</h3>
        <p class="audit-desc">放行只消费指向该挂靠编号的港次审核结果；实际放行前先核对哪次挂靠已办。</p>
      </div>
      <span class="protocol-badge" data-testid="release-protocol">{{ protocolLabel }}</span>
    </header>

    <label class="create-field">
      <span>挂靠编号</span>
      <input v-model="portCallInput" data-testid="release-port-call-id" placeholder="例如 3" inputmode="numeric" />
    </label>
    <div class="page-actions audit-actions">
      <button class="btn" type="button" data-testid="query-port-call-audit" :disabled="busy" @click="query">
        放行前核对
      </button>
      <button
        class="btn primary"
        type="button"
        data-testid="release-port-call"
        :disabled="busy || !canRelease"
        @click="release"
      >
        港口放行
      </button>
    </div>

    <p v-if="hint" class="audit-hint" data-testid="release-hint">{{ hint }}</p>

    <div v-if="packet" class="audit-review" data-testid="port-call-audit-review">
      <p class="audit-marker" data-testid="port-call-marker">{{ review.marker }}</p>
      <p class="audit-sub" data-testid="port-call-release-state">
        当前挂靠状态：{{ packet.port_call?.status ?? '—' }} · 可放行：{{ canRelease ? '是' : '否' }}
      </p>
      <table class="data-table">
        <thead>
          <tr>
            <th>办理单号</th>
            <th>挂靠编号</th>
            <th>来源协议</th>
            <th>状态</th>
            <th>签发时间</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in packet.audit_results" :key="item.id" :data-testid="`port-call-result-${item.id}`">
            <td>{{ item['办理单号'] ?? '—' }}</td>
            <td>{{ item['挂靠编号'] ?? '—' }}</td>
            <td>{{ item['来源协议'] }}</td>
            <td>{{ item['状态'] }}</td>
            <td>{{ item['签发时间'] ?? '—' }}</td>
          </tr>
          <tr v-if="!packet.audit_results.length">
            <td colspan="5" class="empty-state">该挂靠没有指向它的港次审核结果</td>
          </tr>
        </tbody>
      </table>
      <p v-if="review.related.length" class="audit-sub" data-testid="port-call-related">
        同港其他挂靠审核结果：
        <span v-for="item in review.related" :key="item.id">
          办理单 {{ item['办理单号'] }} · 挂靠 {{ item['挂靠编号'] }} · {{ item['状态'] }}
        </span>
      </p>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { loadAuditProtocol, loadPortCallAudit, releasePortCall } from '@/api/audit-protocol'
import type { AuditProtocolInfo, PortCallAuditPacket } from '@/data/types'
import { portCallReview } from '@/domain/clearance'

const protocol = ref<AuditProtocolInfo | null>(null)
const packet = ref<PortCallAuditPacket | null>(null)
const portCallInput = ref('')
const busy = ref(false)
const hint = ref('')

const protocolLabel = computed(() =>
  protocol.value ? protocol.value['协议版本'] : '读取中…',
)
const review = computed(() => portCallReview(packet.value))
const canRelease = computed(() => Boolean(packet.value?.['可放行']))

async function refreshPacket(id: number) {
  try {
    packet.value = await loadPortCallAudit(id)
  } catch {
    packet.value = null
  }
}

async function query() {
  const id = Number(portCallInput.value)
  if (!Number.isInteger(id) || id <= 0) {
    hint.value = '请先填写有效的挂靠编号'
    return
  }
  busy.value = true
  try {
    await refreshPacket(id)
    hint.value = packet.value?.['放行说明'] ?? ''
  } catch (error) {
    hint.value = error instanceof Error ? error.message : '核对失败'
  } finally {
    busy.value = false
  }
}

async function release() {
  const id = Number(portCallInput.value)
  if (!Number.isInteger(id) || id <= 0) {
    hint.value = '请先填写有效的挂靠编号'
    return
  }
  busy.value = true
  try {
    const result = await releasePortCall(id)
    await refreshPacket(id)
    hint.value = result.message
  } catch (error) {
    hint.value = error instanceof Error ? error.message : '港口放行失败'
  } finally {
    busy.value = false
  }
}

onMounted(async () => {
  try {
    protocol.value = await loadAuditProtocol()
  } catch {
    protocol.value = null
  }
})
</script>
