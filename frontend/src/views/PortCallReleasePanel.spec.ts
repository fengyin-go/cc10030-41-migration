import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import PortCallReleasePanel from './PortCallReleasePanel.vue'

vi.mock('@/api/audit-protocol', () => ({
  loadAuditProtocol: vi.fn(async () => ({
    ok: true,
    '协议版本': 'v2',
    protocol: 'v2',
    new_protocol_enabled: true,
    supported_protocols: ['v1', 'v2'],
    legacy_entry: { method: '', path: '', action: '', description: '' },
    new_entry: { method: '', path: '', required: [], description: '' },
    result_query: { by_declaration: '', by_port_call: '', results: '' },
    rollback_compatible: true,
    message: '',
  })),
  loadPortCallAudit: vi.fn(),
  releasePortCall: vi.fn(),
}))

import * as api from '@/api/audit-protocol'

function portCall(status: string) {
  return {
    id: 4,
    '挂靠编号': 4,
    '航次编号': 3,
    '挂靠港口': '上海港',
    '预计到港': '2026-12-03',
    '实际到港': null,
    status,
    '代理人员': null,
  }
}

function result(portCallId: number, status = '已签发') {
  return {
    id: 1,
    '办理单号': 'BL-20261128-0001',
    handle_no: 'BL-20261128-0001',
    '申报单号': 10,
    declaration_id: 10,
    '航次编号': 3,
    '申报类型': '进出口',
    '申报港口': '上海港',
    '挂靠编号': portCallId,
    port_call_id: portCallId,
    '来源协议': 'v1',
    protocol: 'v1',
    '状态': status,
    status,
    '签发时间': '2026-11-28T10:00:00',
    '放行时间': null,
    '备注说明': '',
    '挂靠记录': null,
    issued: true,
    consumed: status === '已消费',
    effective: status === '已签发',
  }
}

describe('PortCallReleasePanel', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    ;vi.mocked(api.loadPortCallAudit).mockResolvedValue({
      ok: true,
      protocol: 'v2',
      port_call: portCall('已确认'),
      '挂靠编号': 4,
      audit_results: [result(4)],
      effective_result: result(4),
      '已办挂靠编号': 4,
      '同港其他挂靠审核': [],
      '可放行': true,
      '放行说明': '可凭已签发的港次审核结果放行',
    })
  })

  it('enables release only when the bound result exists', async () => {
    const wrapper = mount(PortCallReleasePanel)
    await flushPromises()
    await wrapper.get('[data-testid="release-port-call-id"]').setValue('4')
    await wrapper.get('[data-testid="query-port-call-audit"]').trigger('click')
    await flushPromises()

    expect(wrapper.get('[data-testid="port-call-marker"]').text()).toContain('可凭')
    expect(wrapper.get('[data-testid="release-port-call"]').attributes('disabled')).toBeUndefined()
  })

  it('blocks release for a port call with no bound result and shows the handled one', async () => {
    ;vi.mocked(api.loadPortCallAudit).mockResolvedValue({
      ok: true,
      protocol: 'v2',
      port_call: portCall('已确认'),
      '挂靠编号': 5,
      audit_results: [],
      effective_result: null,
      '已办挂靠编号': null,
      '同港其他挂靠审核': [result(4)],
      '可放行': false,
      '放行说明': '挂靠编号 5 没有指向它的港次审核结果；同港已办的是 挂靠 4',
    })
    const wrapper = mount(PortCallReleasePanel)
    await flushPromises()
    await wrapper.get('[data-testid="release-port-call-id"]').setValue('5')
    await wrapper.get('[data-testid="query-port-call-audit"]').trigger('click')
    await flushPromises()

    expect(wrapper.get('[data-testid="release-port-call"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[data-testid="port-call-marker"]').text()).toContain('同港已办')
    expect(wrapper.get('[data-testid="port-call-related"]').text()).toContain('挂靠 4')
  })

  it('releases and refreshes the port call state', async () => {
    ;vi.mocked(api.releasePortCall).mockResolvedValue({
      ok: true,
      message: '港口挂靠 4 已凭办理单 BL-20261128-0001 签发的港次审核结果放行',
    })
    ;vi.mocked(api.loadPortCallAudit)
      .mockResolvedValueOnce({
        ok: true,
        protocol: 'v2',
        port_call: portCall('已确认'),
        '挂靠编号': 4,
        audit_results: [result(4)],
        effective_result: result(4),
        '已办挂靠编号': 4,
        '同港其他挂靠审核': [],
        '可放行': true,
        '放行说明': '可凭已签发的港次审核结果放行',
      })
      .mockResolvedValueOnce({
        ok: true,
        protocol: 'v2',
        port_call: portCall('已离港'),
        '挂靠编号': 4,
        audit_results: [result(4, '已消费')],
        effective_result: result(4, '已消费'),
        '已办挂靠编号': 4,
        '同港其他挂靠审核': [],
        '可放行': false,
        '放行说明': '挂靠编号 4 已凭办理单 BL-20261128-0001 签发的港次审核结果放行离港',
      })

    const wrapper = mount(PortCallReleasePanel)
    await flushPromises()
    await wrapper.get('[data-testid="release-port-call-id"]').setValue('4')
    await wrapper.get('[data-testid="query-port-call-audit"]').trigger('click')
    await flushPromises()
    await wrapper.get('[data-testid="release-port-call"]').trigger('click')
    await flushPromises()

    expect(api.releasePortCall).toHaveBeenCalledWith(4)
    expect(wrapper.get('[data-testid="release-hint"]').text()).toContain('已凭办理单')
    expect(wrapper.get('[data-testid="port-call-release-state"]').text()).toContain('已离港')
  })
})
