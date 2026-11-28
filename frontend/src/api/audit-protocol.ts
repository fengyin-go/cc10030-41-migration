/** 通关审核协议的旧页/新页共用入口：协议信息、办理、结果查询与港口放行。 */
import { request } from './client'
import type {
  ActionResult,
  AuditActionResult,
  AuditProtocolInfo,
  ClearanceAuditPacket,
  PortCallAuditPacket,
  PortReleaseResult,
} from '@/data/types'

async function parse<T>(response: Response, fallback: string): Promise<T> {
  if (!response.ok) throw new Error(fallback)
  return (await response.json()) as T
}

/** 当前部署生效的审核协议与兼容入口说明。 */
export async function loadAuditProtocol(): Promise<AuditProtocolInfo> {
  const response = await request('/api/clearance/protocol')
  return await parse<AuditProtocolInfo>(response, '审核协议信息读取失败')
}

/** 旧页面入口：动作「审核申报」；后端只在这一挂靠可唯一识别时生效。 */
export async function auditByLegacyAction(
  clearanceId: number,
  action = '审核申报',
): Promise<AuditActionResult> {
  const response = await request(`/api/clearance/${clearanceId}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await parse<AuditActionResult>(response, '审核申报失败')
}

/** 新版办理单入口：明确指定已确认的挂靠编号。 */
export async function auditWithPortCall(
  clearanceId: number,
  portCallId: number,
  remark = '',
): Promise<AuditActionResult> {
  const response = await request(`/api/clearance/${clearanceId}/audit`, {
    method: 'POST',
    body: JSON.stringify({ 挂靠编号: portCallId, 备注说明: remark }),
  })
  return await parse<AuditActionResult>(response, '办理审核失败')
}

/** 按原申报单号查询港次审核结果：回滚后依然可用。 */
export async function loadClearanceAudit(
  clearanceId: number,
): Promise<ClearanceAuditPacket> {
  const response = await request(`/api/clearance/${clearanceId}/audit-result`)
  return await parse<ClearanceAuditPacket>(response, '港次审核结果读取失败')
}

/** 港口放行前核对：这条挂靠指向了哪条港次审核结果、同港哪次挂靠已办。 */
export async function loadPortCallAudit(
  portCallId: number,
): Promise<PortCallAuditPacket> {
  const response = await request(`/api/port_call/${portCallId}/audit-result`)
  return await parse<PortCallAuditPacket>(response, '港口挂靠审核结果读取失败')
}

/** 港口挂靠后续放行：只消费指向该挂靠编号的港次审核结果。 */
export async function releasePortCall(
  portCallId: number,
  remark = '',
): Promise<PortReleaseResult> {
  const response = await request(`/api/port_call/${portCallId}/release`, {
    method: 'POST',
    body: JSON.stringify({ 放行人员: '港口代理', 备注说明: remark }),
  })
  return await parse<PortReleaseResult>(response, '港口放行失败')
}

/** 港次审核结果全表（协议内部只读视图）。 */
export async function listAuditResults(
  status = '',
): Promise<{ items: import('@/data/types').AuditResult[]; total: number }> {
  const query = status ? `?status=${encodeURIComponent(status)}` : ''
  const response = await request(`/api/clearance/audit-results${query}`)
  return await parse(response, '港次审核结果列表读取失败')
}

export type { ActionResult }
