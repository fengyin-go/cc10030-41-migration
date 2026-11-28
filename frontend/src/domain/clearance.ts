/** 通关申报审核协议的纯前端领域逻辑：两版入口、冲突提示与放行前核对。 */
import type { AuditResult, ClearanceAuditPacket, PortCallAuditPacket } from '@/data/types'

export type AuditVersion = 'v1' | 'v2'

export const AUDIT_STATUS_LABELS: Record<string, string> = {
  '审核中': '审核中',
  '已签发': '已签发',
  '已消费': '已放行消费',
  '已撤销': '已撤销',
}

/** 当前部署是否允许新版办理单指定挂靠编号。 */
export function newEntryEnabled(version: string): boolean {
  return version !== 'v1'
}

/** 港次审核结果的稳定展示文案：办理单 + 挂靠编号 + 来源协议。 */
export function auditLabel(result: AuditResult | null | undefined): string {
  if (!result) return '尚无港次审核结果'
  return `办理单 ${result['办理单号'] ?? '—'} · 挂靠 ${result['挂靠编号'] ?? '—'} · ${result['来源协议']} · ${
    AUDIT_STATUS_LABELS[result['状态']] ?? result['状态']
  }`
}

/** 冲突返回里的已办凭据，渲染成一句可核对的话。 */
export function conflictHint(
  existing:
    | { '办理单号': string | null; '挂靠编号': number | null; '来源协议': string | null }
    | null
    | undefined,
): string {
  if (!existing) return ''
  return `同一次审核已办：办理单 ${existing['办理单号'] ?? '—'}，挂靠编号 ${
    existing['挂靠编号'] ?? '—'
  }，来源协议 ${existing['来源协议'] ?? '—'}`
}

/** 申报端复查：一眼看出哪次挂靠已办、结果是否可继续查询。 */
export function declarationReview(packet: ClearanceAuditPacket | null): {
  marker: string
  results: AuditResult[]
  canQuery: boolean
} {
  if (!packet) return { marker: '', results: [], canQuery: false }
  const results = packet.audit_results ?? []
  const effective = packet.effective_result
  return {
    marker: effective
      ? `本次申报已办挂靠编号 ${effective['挂靠编号']}（${auditLabel(effective)}）`
      : results.length
        ? '历史港次审核结果已撤销，可重新指定挂靠编号办理'
        : '尚无港次审核结果',
    results,
    canQuery: Boolean(packet['已签发']),
  }
}

/** 挂靠端放行前核对：是否可放行、同港哪次挂靠已办。 */
export function portCallReview(packet: PortCallAuditPacket | null): {
  canRelease: boolean
  marker: string
  related: AuditResult[]
} {
  if (!packet) return { canRelease: false, marker: '', related: [] }
  const effective = packet.effective_result
  return {
    canRelease: Boolean(packet['可放行']),
    marker: effective
      ? `可凭 ${auditLabel(effective)} 放行`
      : packet['放行说明'] ?? '尚无港次审核结果，不能放行',
    related: packet['同港其他挂靠审核'] ?? [],
  }
}

/** 旧页「审核申报」结果的提示：失败时明确说明是否为唯一识别问题。 */
export function legacyOutcomeHint(code: string | undefined, message: string): string {
  if (!code) return message
  if (code === 'AMBIGUOUS_PORT_CALL') {
    return `旧请求不生效：${message}`
  }
  if (code === 'NO_PORT_CALL') {
    return `旧请求不生效：${message}`
  }
  if (code === 'CONFLICT' || code === 'ALREADY_HANDLED') {
    return `办理冲突：${message}`
  }
  if (code === 'PROTOCOL_ROLLED_BACK') {
    return `已回滚到旧版入口：${message}`
  }
  return message
}
