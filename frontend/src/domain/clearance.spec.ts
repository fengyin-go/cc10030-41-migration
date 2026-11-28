import { describe, expect, it } from 'vitest'

import {
  auditLabel,
  conflictHint,
  declarationReview,
  legacyOutcomeHint,
  newEntryEnabled,
  portCallReview,
} from './clearance'
import type { AuditResult, ClearanceAuditPacket, PortCallAuditPacket } from '@/data/types'

function result(overrides: Partial<AuditResult> = {}): AuditResult {
  return {
    id: 1,
    '办理单号': 'BL-1',
    handle_no: 'BL-1',
    '申报单号': 10,
    declaration_id: 10,
    '航次编号': 3,
    '申报类型': '进出口',
    '申报港口': '上海港',
    '挂靠编号': 4,
    port_call_id: 4,
    '来源协议': 'v1',
    protocol: 'v1',
    '状态': '已签发',
    status: '已签发',
    '签发时间': '2026-11-28T10:00:00',
    '放行时间': null,
    '备注说明': '',
    '挂靠记录': null,
    issued: true,
    consumed: false,
    effective: true,
    ...overrides,
  }
}

describe('clearance audit domain', () => {
  it('only disables the new entry when protocol is rolled back to v1', () => {
    expect(newEntryEnabled('v2')).toBe(true)
    expect(newEntryEnabled('v1')).toBe(false)
  })

  it('labels a result with handle, port call and protocol', () => {
    expect(auditLabel(result())).toBe('办理单 BL-1 · 挂靠 4 · v1 · 已签发')
    expect(auditLabel(null)).toBe('尚无港次审核结果')
  })

  it('shows which port call was handled from a conflict payload', () => {
    expect(
      conflictHint({ '办理单号': 'BL-1', '挂靠编号': 4, '来源协议': 'v1' }),
    ).toContain('办理单 BL-1')
    expect(conflictHint(null)).toBe('')
  })

  it('declaration review marks the effective result and keeps results queryable', () => {
    const packet: ClearanceAuditPacket = {
      ok: true,
      protocol: 'v2',
      new_protocol_enabled: true,
      '查询依据': '原申报单号',
      '申报单号': 10,
      declaration: null,
      audit_results: [result()],
      '结果': [result()],
      effective_result: result(),
      issued_result: result(),
      '已签发': true,
      message: '已按原申报单号查询到港次审核结果',
      markers: [],
    }
    const review = declarationReview(packet)
    expect(review.marker).toContain('已办挂靠编号 4')
    expect(review.canQuery).toBe(true)
    expect(review.results).toHaveLength(1)
  })

  it('declaration review handles revoked-only history', () => {
    const revoked = result({ '状态': '已撤销', status: '已撤销', effective: false, issued: false })
    const packet: ClearanceAuditPacket = {
      ok: true,
      protocol: 'v2',
      new_protocol_enabled: true,
      '查询依据': '原申报单号',
      '申报单号': 10,
      declaration: null,
      audit_results: [revoked],
      '结果': [revoked],
      effective_result: null,
      issued_result: null,
      '已签发': false,
      message: '该申报单尚无港次审核结果',
      markers: [],
    }
    expect(declarationReview(packet).marker).toContain('已撤销')
    expect(declarationReview(packet).canQuery).toBe(false)
  })

  it('port call review only allows release when a bound result exists', () => {
    const releasable: PortCallAuditPacket = {
      ok: true,
      protocol: 'v2',
      port_call: {
        id: 4,
        '挂靠编号': 4,
        '航次编号': 3,
        '挂靠港口': '上海港',
        '预计到港': '2026-12-03',
        '实际到港': null,
        status: '已确认',
        '代理人员': null,
      },
      '挂靠编号': 4,
      audit_results: [result()],
      effective_result: result(),
      '已办挂靠编号': 4,
      '同港其他挂靠审核': [],
      '可放行': true,
      '放行说明': '可凭已签发的港次审核结果放行',
    }
    expect(portCallReview(releasable).canRelease).toBe(true)

    const blocked: PortCallAuditPacket = {
      ...releasable,
      audit_results: [],
      effective_result: null,
      '已办挂靠编号': null,
      '同港其他挂靠审核': [result()],
      '可放行': false,
      '放行说明': '挂靠编号 5 没有指向它的港次审核结果；同港已办的是 挂靠 4',
    }
    const review = portCallReview(blocked)
    expect(review.canRelease).toBe(false)
    expect(review.marker).toContain('同港已办')
    expect(review.related).toHaveLength(1)
  })

  it('explains legacy failure reasons', () => {
    expect(legacyOutcomeHint('AMBIGUOUS_PORT_CALL', '多条挂靠')).toContain('旧请求不生效')
    expect(legacyOutcomeHint('CONFLICT', '已办')).toContain('办理冲突')
    expect(legacyOutcomeHint(undefined, '审核完成')).toBe('审核完成')
  })
})
