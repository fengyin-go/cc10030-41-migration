import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import ClearanceAuditPanel from './ClearanceAuditPanel.vue'

const protocol = {
  ok: true,
  '协议版本': 'v2',
  protocol: 'v2',
  new_protocol_enabled: true,
  supported_protocols: ['v1', 'v2'],
  legacy_entry: { method: 'POST', path: '/api/clearance/{id}/actions', action: '审核申报', description: '' },
  new_entry: { method: 'POST', path: '/api/clearance/{id}/audit', required: ['挂靠编号'], description: '' },
  result_query: { by_declaration: '', by_port_call: '', results: '' },
  rollback_compatible: true,
  message: '新版审核协议生效中',
}

vi.mock('@/api/audit-protocol', () => ({
  loadAuditProtocol: vi.fn(async () => protocol),
  auditByLegacyAction: vi.fn(),
  auditWithPortCall: vi.fn(),
  loadClearanceAudit: vi.fn(),
}))

import * as api from '@/api/audit-protocol'

function packet(overrides: Record<string, unknown> = {}) {
  return {
    ok: true,
    protocol: 'v2',
    new_protocol_enabled: true,
    '查询依据': '原申报单号',
    '申报单号': 10,
    declaration: null,
    audit_results: [],
    '结果': [],
    effective_result: null,
    issued_result: null,
    '已签发': false,
    message: '该申报单尚无港次审核结果',
    markers: [],
    ...overrides,
  }
}

const issued = {
  id: 1,
  '办理单号': 'BL-20261128-0001',
  handle_no: 'BL-20261128-0001',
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
}

describe('ClearanceAuditPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    ;vi.mocked(api.loadAuditProtocol).mockResolvedValue(protocol)
    ;vi.mocked(api.loadClearanceAudit).mockResolvedValue(packet())
  })

  it('shows the active protocol and both entries', async () => {
    const wrapper = mount(ClearanceAuditPanel)
    await flushPromises()
    expect(wrapper.get('[data-testid="protocol-version"]').text()).toBe('新版 v2')
    expect(wrapper.find('[data-testid="legacy-audit"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="explicit-audit"]').exists()).toBe(true)
  })

  it('submits the explicit port call and surfaces the conflict', async () => {
    ;vi.mocked(api.auditWithPortCall).mockResolvedValue({
      ok: false,
      code: 'CONFLICT',
      message: '办理冲突：同一次审核已由「v1」入口办理',
      existing: { '办理单号': 'BL-20261128-0001', '挂靠编号': 4, '来源协议': 'v1' },
    })
    ;vi.mocked(api.loadClearanceAudit).mockResolvedValue(
      packet({
        audit_results: [issued],
        effective_result: issued,
        issued_result: issued,
        '已签发': true,
        message: '已按原申报单号查询到港次审核结果',
      }),
    )

    const wrapper = mount(ClearanceAuditPanel)
    await flushPromises()
    await wrapper.get('[data-testid="audit-declaration-id"]').setValue('10')
    await wrapper.get('[data-testid="audit-port-call-id"]').setValue('5')
    await wrapper.get('[data-testid="explicit-audit"]').trigger('click')
    await flushPromises()

    expect(api.auditWithPortCall).toHaveBeenCalledWith(10, 5)
    expect(wrapper.get('[data-testid="audit-hint"]').text()).toContain('办理冲突')
    expect(wrapper.get('[data-testid="declaration-marker"]').text()).toContain('已办挂靠编号 4')
    expect(wrapper.get('[data-testid="audit-result-1"]').text()).toContain('BL-20261128-0001')
  })

  it('keeps the legacy result queryable after rollback', async () => {
    ;vi.mocked(api.loadAuditProtocol).mockResolvedValue({
      ...protocol,
      '协议版本': 'v1',
      protocol: 'v1',
      new_protocol_enabled: false,
      message: '已回滚到旧版兼容入口',
    })
    ;vi.mocked(api.loadClearanceAudit).mockResolvedValue(
      packet({
        protocol: 'v1',
        new_protocol_enabled: false,
        audit_results: [issued],
        effective_result: null,
        issued_result: issued,
        '已签发': true,
        message: '已按原申报单号查询到港次审核结果',
      }),
    )
    const wrapper = mount(ClearanceAuditPanel)
    await flushPromises()
    expect(wrapper.get('[data-testid="protocol-version"]').text()).toBe('兼容旧版 v1')
    expect(
      wrapper.get('[data-testid="explicit-audit"]').attributes('disabled'),
    ).toBeDefined()

    await wrapper.get('[data-testid="audit-declaration-id"]').setValue('10')
    await wrapper.get('[data-testid="query-audit-result"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-testid="audit-result-1"]').text()).toContain('BL-20261128-0001')
  })

  it('blocks the explicit entry without a port call number', async () => {
    const wrapper = mount(ClearanceAuditPanel)
    await flushPromises()
    await wrapper.get('[data-testid="audit-declaration-id"]').setValue('10')
    await wrapper.get('[data-testid="explicit-audit"]').trigger('click')
    await flushPromises()
    expect(api.auditWithPortCall).not.toHaveBeenCalled()
    expect(wrapper.get('[data-testid="audit-hint"]').text()).toContain('必须填写已确认的挂靠编号')
  })
})
