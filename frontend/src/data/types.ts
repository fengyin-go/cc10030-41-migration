/** 纯前端数据层的公共类型：与全栈版后端返回的结构保持一致，换回后端时页面不用改。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
  code?: string
  protocol?: string
}

export type AuditResult = {
  id: number
  '办理单号': string | null
  handle_no: string | null
  '申报单号': number | null
  declaration_id: number | null
  '航次编号': string | number | null
  '申报类型': string | null
  '申报港口': string | null
  '挂靠编号': number | null
  port_call_id: number | null
  '来源协议': string
  protocol: string
  '状态': string
  status: string
  '签发时间': string | null
  '放行时间': string | null
  '备注说明': string | null
  '挂靠记录': PortCallSummary | null
  issued: boolean
  consumed: boolean
  effective: boolean
}

export type PortCallSummary = {
  id: number
  '挂靠编号': number
  '航次编号': string | number | null
  '挂靠港口': string | null
  '预计到港': string | null
  '实际到港': string | null
  status: string
  '代理人员': string | null
}

export type DeclarationSummary = {
  id: number
  '申报单号': number
  '航次编号': string | number | null
  '申报类型': string | null
  '申报港口': string | null
  '海关编号': string | null
  status: string
  '挂靠编号': number | string | null
  '办理单号': string | null
}

export type AuditMarker = {
  '办理单号': string | null
  '挂靠编号': number | null
  '状态'?: string | null
  '来源协议': string | null
  当前?: boolean
}

export type ClearanceAuditPacket = {
  ok: boolean
  protocol: string
  new_protocol_enabled: boolean
  '查询依据': string
  '申报单号': number
  declaration: DeclarationSummary | null
  audit_results: AuditResult[]
  '结果': AuditResult[]
  effective_result: AuditResult | null
  issued_result: AuditResult | null
  '已签发': boolean
  message: string
  markers: AuditMarker[]
}

export type PortCallAuditPacket = {
  ok: boolean
  code?: string
  message?: string
  protocol: string
  port_call: PortCallSummary
  '挂靠编号': number
  audit_results: AuditResult[]
  effective_result: AuditResult | null
  '已办挂靠编号': number | null
  '同港其他挂靠审核': AuditResult[]
  '可放行': boolean
  '放行说明': string
}

export type AuditProtocolInfo = {
  ok: boolean
  '协议版本': string
  protocol: string
  new_protocol_enabled: boolean
  supported_protocols: string[]
  legacy_entry: {
    method: string
    path: string
    action: string
    description: string
  }
  new_entry: {
    method: string
    path: string
    required: string[]
    description: string
  }
  result_query: {
    by_declaration: string
    by_port_call: string
    results: string
  }
  rollback_compatible: boolean
  message: string
}

export type AuditActionResult = ActionResult & {
  audit_result?: AuditResult
  existing?: AuditMarker & { '申报单号'?: number | null; port_call?: PortCallSummary | null }
  candidates?: { '挂靠编号': number; '挂靠港口': string | null }[]
  '挂靠编号'?: number
  '办理单号'?: string
  audit_packet?: ClearanceAuditPacket
}

export type PortReleaseResult = ActionResult & {
  audit_result?: AuditResult | null
  audit_results?: AuditResult[]
  port_call?: PortCallSummary
  related_results?: AuditResult[]
  '核对'?: {
    '可放行': boolean
    '放行说明': string
    '同港其他挂靠审核': AuditResult[]
  }
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
