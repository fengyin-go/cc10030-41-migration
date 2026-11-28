"""通关申报审核协议：旧版「审核申报」与新版「指定挂靠编号」的兼容、冲突与消费。

业务背景
--------
旧页面提交的是「审核申报」动作，只带申报单信息，不带挂靠编号，因此只能由
后端在同航次、同申报港口下反查唯一一条「已确认」的港口挂靠。新版办理单
则明确指定挂靠编号，可以处理同港多条挂靠。两个版本在上线切换期同时存在，
同一次审核只能生效一次，因此所有审核都落到同一张港次审核结果表里做去重。

港次审核结果 (``store.rows("_port_audit")``) 不依赖任何入口版本：
- 旧协议 v1 通过动作「审核申报」签发；
- 新协议 v2 通过 ``POST /api/clearance/{id}/audit`` 签发；
- 回滚到 v1 后仍可按原申报单号查询这里已经签发的结果；
- 港口挂靠「放行」只消费明确指向该挂靠编号的结果。

状态：审核中 / 已签发 / 已消费 / 已撤销。
"""
from __future__ import annotations

import os
from datetime import datetime
from typing import Any

from app.store import store

PROTOCOL_V1 = "v1"
PROTOCOL_V2 = "v2"
AUDIT_TABLE = "_port_audit"

LEGACY_ACTION = "审核申报"
AUDIT_ISSUED = "已签发"
AUDIT_CONSUMED = "已消费"
AUDIT_REVOKED = "已撤销"
AUDIT_PENDING = "审核中"
ACTIVE_AUDIT_STATUSES = (AUDIT_PENDING, AUDIT_ISSUED)
CLOSED_AUDIT_STATUSES = (AUDIT_CONSUMED, AUDIT_REVOKED)


def current_protocol() -> str:
    """当前部署生效的审核协议版本。

    默认是 v2（新办理单可指定挂靠编号）。把环境变量 ``AUDIT_PROTOCOL``
    （或 ``AUDIT_PROTOCOL_MODE``）设为 ``v1`` / ``legacy`` / ``rollback``
    即可回滚到兼容入口；旧入口和结果查询在两种模式下都可用。
    """
    raw = (
        os.environ.get("AUDIT_PROTOCOL")
        or os.environ.get("AUDIT_PROTOCOL_MODE")
        or PROTOCOL_V2
    ).strip().casefold()
    if raw in {"v1", "1", "legacy", "compat", "rollback", "旧版", "兼容"}:
        return PROTOCOL_V1
    return PROTOCOL_V2


def new_protocol_enabled() -> bool:
    return current_protocol() == PROTOCOL_V2


def protocol_info() -> dict[str, Any]:
    active = current_protocol()
    return {
        "ok": True,
        "协议版本": active,
        "protocol": active,
        "new_protocol_enabled": active == PROTOCOL_V2,
        "supported_protocols": [PROTOCOL_V1, PROTOCOL_V2],
        "legacy_entry": {
            "method": "POST",
            "path": "/api/clearance/{id}/actions",
            "action": LEGACY_ACTION,
            "description": "旧页面兼容入口：挂靠可唯一识别时继续生效并签发港次审核结果",
        },
        "new_entry": {
            "method": "POST",
            "path": "/api/clearance/{id}/audit",
            "required": ["挂靠编号"],
            "description": "新版办理单入口：明确指定已确认的挂靠编号",
        },
        "result_query": {
            "by_declaration": "/api/clearance/{id}/audit-result",
            "by_port_call": "/api/port_call/{id}/audit-result",
            "results": "/api/clearance/audit-results",
        },
        "rollback_compatible": True,
        "message": (
            "新版审核协议生效中"
            if active == PROTOCOL_V2
            else "已回滚到旧版兼容入口；已签发的港次审核结果仍可按原申报单号查询"
        ),
    }


# --------------------------------------------------------------------------- #
# 基础工具
# --------------------------------------------------------------------------- #
def normalize(value: Any) -> str:
    return str(value or "").strip().casefold()


def _normalize_id(value: Any) -> str:
    text = normalize(value)
    if text.endswith(".0") and text[:-2].isdigit():
        return text[:-2]
    return text


def as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    try:
        text = str(value).strip()
        if text.isdigit():
            return int(text)
        as_float = float(text)
        if as_float.is_integer():
            return int(as_float)
    except (TypeError, ValueError):
        return None
    return None


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def business_key(clearance: dict[str, Any]) -> str:
    """同一次审核的业务键：同航次 + 同申报港口 + 同申报类型。"""
    return "|".join([
        _normalize_id(clearance.get("航次编号")),
        normalize(clearance.get("申报港口")),
        normalize(clearance.get("申报类型")),
    ])


def declaration_id_of(audit: dict[str, Any]) -> int | None:
    return as_int(audit.get("申报单号"))


def port_call_id_of(audit: dict[str, Any]) -> int | None:
    return as_int(audit.get("挂靠编号"))


def _table() -> list[dict[str, Any]]:
    return store.rows(AUDIT_TABLE)


def _port_call_summary(port_call: dict[str, Any] | None) -> dict[str, Any] | None:
    if port_call is None:
        return None
    return {
        "id": port_call.get("id"),
        "挂靠编号": port_call.get("id"),
        "航次编号": port_call.get("航次编号"),
        "挂靠港口": port_call.get("挂靠港口"),
        "预计到港": port_call.get("预计到港"),
        "实际到港": port_call.get("实际到港"),
        "status": port_call.get("status"),
        "代理人员": port_call.get("代理人员"),
    }


def _declaration_summary(clearance: dict[str, Any] | None) -> dict[str, Any] | None:
    if clearance is None:
        return None
    return {
        "id": clearance.get("id"),
        "申报单号": clearance.get("id"),
        "航次编号": clearance.get("航次编号"),
        "申报类型": clearance.get("申报类型"),
        "申报港口": clearance.get("申报港口"),
        "海关编号": clearance.get("海关编号"),
        "status": clearance.get("status"),
        "挂靠编号": clearance.get("挂靠编号"),
        "办理单号": clearance.get("办理单号"),
    }


def serialize_audit(audit: dict[str, Any]) -> dict[str, Any]:
    """把港次审核结果整理成前后端都可读的结构（中英文键同时给出）。"""
    port_call = store.find("port_call", port_call_id_of(audit) or -1)
    status = audit.get("status", "")
    return {
        "id": audit.get("id"),
        "办理单号": audit.get("办理单号"),
        "handle_no": audit.get("办理单号"),
        "申报单号": declaration_id_of(audit),
        "declaration_id": declaration_id_of(audit),
        "航次编号": audit.get("航次编号"),
        "申报类型": audit.get("申报类型"),
        "申报港口": audit.get("申报港口"),
        "挂靠编号": port_call_id_of(audit),
        "port_call_id": port_call_id_of(audit),
        "来源协议": audit.get("来源协议"),
        "protocol": audit.get("来源协议"),
        "状态": status,
        "status": status,
        "签发时间": audit.get("签发时间"),
        "放行时间": audit.get("放行时间"),
        "撤销时间": audit.get("撤销时间"),
        "备注说明": audit.get("备注说明"),
        "业务键": audit.get("业务键"),
        "挂靠记录": _port_call_summary(port_call),
        "issued": status in (AUDIT_ISSUED, AUDIT_CONSUMED),
        "consumed": status == AUDIT_CONSUMED,
        "effective": status in ACTIVE_AUDIT_STATUSES,
    }


# --------------------------------------------------------------------------- #
# 挂靠识别
# --------------------------------------------------------------------------- #
def confirmed_port_calls(clearance: dict[str, Any]) -> list[dict[str, Any]]:
    """同航次、同申报港口下所有已确认的挂靠，按编号排序。"""
    voyage = _normalize_id(clearance.get("航次编号"))
    port = normalize(clearance.get("申报港口"))
    candidates = [
        row for row in store.rows("port_call")
        if _normalize_id(row.get("航次编号")) == voyage
        and normalize(row.get("挂靠港口")) == port
        and row.get("status") == "已确认"
    ]
    candidates.sort(key=lambda row: as_int(row.get("id")) or 0)
    return candidates


def resolve_unique_port_call(clearance: dict[str, Any]) -> dict[str, Any]:
    """旧协议的唯一识别：必须恰好一条已确认挂靠，否则旧请求不生效。"""
    candidates = confirmed_port_calls(clearance)
    if len(candidates) == 1:
        return {
            "ok": True,
            "unique": True,
            "code": "UNIQUE",
            "port_call": candidates[0],
            "candidates": candidates,
            "message": f"已唯一识别挂靠编号 {candidates[0].get('id')}（{candidates[0].get('挂靠港口', '')}）",
        }
    if not candidates:
        return {
            "ok": False,
            "unique": False,
            "code": "NO_PORT_CALL",
            "port_call": None,
            "candidates": [],
            "message": (
                f"未找到航次 {clearance.get('航次编号', '')}、申报港口 "
                f"{clearance.get('申报港口', '')} 下已确认的港口挂靠，旧协议无法审核；"
                "请在新版办理单中指定已确认的挂靠编号"
            ),
        }
    ids = "、".join(str(row.get("id")) for row in candidates)
    return {
        "ok": False,
        "unique": False,
        "code": "AMBIGUOUS_PORT_CALL",
        "port_call": None,
        "candidates": candidates,
        "message": (
            f"同航次同申报港口存在多条已确认挂靠（编号 {ids}），旧请求无法唯一识别挂靠；"
            "旧协议只在挂靠可唯一识别时继续生效，请在新版办理单中指定挂靠编号"
        ),
    }


def validate_explicit_port_call(
    clearance: dict[str, Any], port_call_value: Any
) -> tuple[dict[str, Any] | None, str, str]:
    """校验新版办理单指定的挂靠编号：存在、已确认、属于同一航次和港口。"""
    port_call_id = as_int(port_call_value)
    if port_call_id is None:
        return None, "PORT_CALL_REQUIRED", "新版审核协议必须指定已确认的挂靠编号"
    port_call = store.find("port_call", port_call_id)
    if port_call is None:
        return None, "PORT_CALL_NOT_FOUND", f"挂靠编号 {port_call_id} 不存在"
    if port_call.get("status") != "已确认":
        return (
            None,
            "PORT_CALL_NOT_CONFIRMED",
            f"挂靠编号 {port_call_id} 当前为「{port_call.get('status', '')}」，必须先确认挂靠才能审核",
        )
    if _normalize_id(port_call.get("航次编号")) != _normalize_id(clearance.get("航次编号")):
        return (
            None,
            "PORT_CALL_VOYAGE_MISMATCH",
            f"挂靠编号 {port_call_id} 属于航次 {port_call.get('航次编号', '')}，"
            f"与申报航次 {clearance.get('航次编号', '')} 不一致",
        )
    if normalize(port_call.get("挂靠港口")) != normalize(clearance.get("申报港口")):
        return (
            None,
            "PORT_CALL_PORT_MISMATCH",
            f"挂靠编号 {port_call_id} 的港口为 {port_call.get('挂靠港口', '')}，"
            f"与申报港口 {clearance.get('申报港口', '')} 不一致",
        )
    return port_call, "", ""


# --------------------------------------------------------------------------- #
# 审核结果查询与冲突
# --------------------------------------------------------------------------- #
def audits_for_business(key: str, statuses: tuple[str, ...] | None = None) -> list[dict[str, Any]]:
    return [
        row for row in _table()
        if row.get("业务键") == key
        and (statuses is None or row.get("status") in statuses)
    ]


def audits_for_declaration(
    declaration_id: int, statuses: tuple[str, ...] | None = None
) -> list[dict[str, Any]]:
    return [
        row for row in _table()
        if declaration_id_of(row) == declaration_id
        and (statuses is None or row.get("status") in statuses)
    ]


def audits_for_port_call(port_call_id: int, statuses: tuple[str, ...] | None = None) -> list[dict[str, Any]]:
    return [
        row for row in _table()
        if port_call_id_of(row) == port_call_id
        and (statuses is None or row.get("status") in statuses)
    ]


def active_audit_for_declaration(declaration_id: int) -> dict[str, Any] | None:
    """同一张申报单当前生效中的港次审核结果。"""
    for row in audits_for_declaration(declaration_id, ACTIVE_AUDIT_STATUSES):
        return row
    return None


def _audit_marker(audit: dict[str, Any]) -> dict[str, Any]:
    return {
        "办理单号": audit.get("办理单号"),
        "申报单号": declaration_id_of(audit),
        "挂靠编号": port_call_id_of(audit),
        "状态": audit.get("status"),
        "来源协议": audit.get("来源协议"),
        "签发时间": audit.get("签发时间"),
        "port_call": _port_call_summary(store.find("port_call", port_call_id_of(audit) or -1)),
    }


def find_existing_audit(
    clearance: dict[str, Any],
    declaration_id: int,
    port_call_id: int | None,
    source_protocol: str,
) -> dict[str, Any] | None:
    """完全相同的重试（同入口、同申报单、同挂靠）返回原结果，保持幂等。"""
    for row in _table():
        if (
            declaration_id_of(row) == declaration_id
            and port_call_id_of(row) == port_call_id
            and row.get("来源协议") == source_protocol
            and row.get("status") in (AUDIT_ISSUED, AUDIT_CONSUMED, AUDIT_PENDING)
        ):
            return row
    return None


def detect_conflict(
    clearance: dict[str, Any],
    declaration_id: int,
    port_call_id: int | None,
    source_protocol: str,
) -> dict[str, Any] | None:
    """返回冲突描述；没有冲突返回 None。

    冲突按「同一次审核」界定：
    1. 完全相同的重试 -> 幂等，交给 find_existing_audit 处理；
    2. 同一张申报单已有生效中的审核，却换了挂靠或换了入口 -> 办理冲突，
       同一次审核不能由新旧两页分别生效；
    3. 同一张申报单的结果已放行消费，又换一条挂靠重办 -> 已办结冲突；
    4. 目标挂靠已被别的申报单绑定 -> 一条挂靠只能对应一条审核结果。
    """
    for audit in audits_for_declaration(declaration_id):
        status = audit.get("status")
        if status in ACTIVE_AUDIT_STATUSES:
            if (
                port_call_id_of(audit) == port_call_id
                and audit.get("来源协议") == source_protocol
            ):
                return None
            return {
                "code": "CONFLICT",
                "message": (
                    "办理冲突：同一次审核已由"
                    f"「{audit.get('来源协议')}」入口（办理单 {audit.get('办理单号')}）"
                    f"绑定挂靠编号 {port_call_id_of(audit)} 办理，"
                    "同一次审核不能由新旧两页分别生效；请直接查询该港次审核结果"
                ),
                "existing": _audit_marker(audit),
            }
        if status == AUDIT_CONSUMED:
            if (
                port_call_id_of(audit) == port_call_id
                and audit.get("来源协议") == source_protocol
            ):
                continue
            return {
                "code": "ALREADY_HANDLED",
                "message": (
                    f"申报单 {declaration_id} 的港次审核结果已由办理单 "
                    f"{audit.get('办理单号')} 绑定挂靠编号 {port_call_id_of(audit)} 放行，"
                    "不能换挂靠或换入口重复办理"
                ),
                "existing": _audit_marker(audit),
            }

    for audit in audits_for_port_call(port_call_id, ACTIVE_AUDIT_STATUSES + (AUDIT_CONSUMED,)):
        if declaration_id_of(audit) == declaration_id:
            continue
        return {
            "code": "CONFLICT",
            "message": (
                f"办理冲突：挂靠编号 {port_call_id} 已由申报单 "
                f"{declaration_id_of(audit)}（办理单 {audit.get('办理单号')}，"
                f"来源协议 {audit.get('来源协议')}）办理，一条挂靠只能对应一条港次审核结果"
            ),
            "existing": _audit_marker(audit),
        }
    return None


def _next_handle_no() -> str:
    prefix = f"BL-{datetime.now():%Y%m%d}-"
    used = {str(row.get("办理单号")) for row in _table()}
    sequence = len(_table()) + 1
    while f"{prefix}{sequence:04d}" in used:
        sequence += 1
    return f"{prefix}{sequence:04d}"


def _handle_taken(handle_no: str, declaration_id: int, port_call_id: int | None, source: str) -> bool:
    for row in _table():
        if str(row.get("办理单号")) != handle_no:
            continue
        if (
            declaration_id_of(row) == declaration_id
            and port_call_id_of(row) == port_call_id
            and row.get("来源协议") == source
        ):
            continue
        return True
    return False


def issue_audit(
    clearance: dict[str, Any],
    port_call: dict[str, Any],
    *,
    source_protocol: str,
    handle_no: str | None = None,
    remark: str = "",
) -> dict[str, Any]:
    """签发一条港次审核结果，并把申报单和挂靠记录上的审核指针同步更新。"""
    declaration_id = as_int(clearance.get("id")) or 0
    port_call_id = as_int(port_call.get("id"))
    key = business_key(clearance)
    handle = str(handle_no).strip() if handle_no else ""
    if not handle:
        handle = _next_handle_no()
    elif _handle_taken(handle, declaration_id, port_call_id, source_protocol):
        handle = _next_handle_no()

    audit = {
        "id": max((as_int(row.get("id")) or 0 for row in _table()), default=0) + 1,
        "办理单号": handle,
        "申报单号": declaration_id,
        "航次编号": clearance.get("航次编号"),
        "申报类型": clearance.get("申报类型"),
        "申报港口": clearance.get("申报港口"),
        "挂靠编号": port_call_id,
        "来源协议": source_protocol,
        "status": AUDIT_ISSUED,
        "签发时间": now_iso(),
        "放行时间": None,
        "撤销时间": None,
        "备注说明": remark,
        "业务键": key,
    }
    _table().append(audit)

    # 申报单上的审核指针：办理单、挂靠编号、协议来源，供两处页面复核。
    clearance["status"] = "审核通过"
    clearance["pending"] = False
    clearance["abnormal"] = False
    clearance["挂靠编号"] = port_call_id
    clearance["办理单号"] = handle
    clearance["审核协议"] = source_protocol
    clearance["审核时间"] = audit["签发时间"]
    clearance["审批状态"] = "审核通过"
    clearance["港次审核结果"] = audit["id"]

    port_call["审核结果编号"] = audit["id"]
    port_call["审核办理单号"] = handle
    port_call["审核申报单号"] = declaration_id
    port_call["审核协议"] = source_protocol
    return audit


def revoke_audits(declaration_id: int, *, reason: str = "") -> int:
    """退回补充/标记失效时撤销尚未消费的港次审核结果，释放同一次业务。"""
    revoked = 0
    for row in _table():
        if declaration_id_of(row) != declaration_id:
            continue
        if row.get("status") not in (AUDIT_PENDING, AUDIT_ISSUED):
            continue
        row["status"] = AUDIT_REVOKED
        row["撤销时间"] = now_iso()
        row["撤销原因"] = reason
        revoked += 1
    if revoked:
        clearance = store.find("clearance", declaration_id)
        if clearance is not None:
            for field in ("挂靠编号", "办理单号", "审核协议", "审核时间", "港次审核结果"):
                clearance.pop(field, None)
    return revoked


# --------------------------------------------------------------------------- #
# 港口放行消费
# --------------------------------------------------------------------------- #
def audit_packet_for_declaration(declaration_id: int) -> dict[str, Any]:
    """按原申报单号查询港次审核结果，回滚后仍然可用。"""
    clearance = store.find("clearance", declaration_id)
    audits = audits_for_declaration(declaration_id)
    effective = next(
        (row for row in audits if row.get("status") in ACTIVE_AUDIT_STATUSES), None
    )
    issued = next(
        (row for row in audits if row.get("status") in (AUDIT_ISSUED, AUDIT_CONSUMED)), None
    )
    return {
        "ok": True,
        "protocol": current_protocol(),
        "new_protocol_enabled": new_protocol_enabled(),
        "查询依据": "原申报单号",
        "申报单号": declaration_id,
        "declaration": _declaration_summary(clearance),
        "audit_results": [serialize_audit(row) for row in audits],
        "结果": [serialize_audit(row) for row in audits],
        "effective_result": serialize_audit(effective) if effective else None,
        "issued_result": serialize_audit(issued) if issued else None,
        "已签发": issued is not None,
        "message": (
            "已按原申报单号查询到港次审核结果"
            if issued is not None
            else "该申报单尚无港次审核结果"
        ),
    }


def _related_audits(port_call: dict[str, Any]) -> list[dict[str, Any]]:
    """同航次同港口的其他挂靠审核结果，用于复核「哪次挂靠已办」。"""
    voyage = _normalize_id(port_call.get("航次编号"))
    port = normalize(port_call.get("挂靠港口"))
    current_id = as_int(port_call.get("id"))
    related = []
    for row in _table():
        if port_call_id_of(row) == current_id:
            continue
        if _normalize_id(row.get("航次编号")) != voyage:
            continue
        if normalize(row.get("申报港口")) != port:
            continue
        if row.get("status") == AUDIT_REVOKED:
            continue
        related.append(row)
    return related


def port_call_audit_packet(port_call_id: int) -> dict[str, Any]:
    """港口放行前的核对包：这条挂靠指向了哪条港次审核结果、是否已消费。"""
    port_call = store.find("port_call", port_call_id)
    if port_call is None:
        return {"ok": False, "code": "PORT_CALL_NOT_FOUND", "message": f"挂靠编号 {port_call_id} 不存在"}
    bound = audits_for_port_call(port_call_id)
    issued = next((row for row in bound if row.get("status") == AUDIT_ISSUED), None)
    consumed = next((row for row in bound if row.get("status") == AUDIT_CONSUMED), None)
    effective = issued or consumed
    related = _related_audits(port_call)
    can_release = (
        port_call.get("status") in ("已确认", "已放行")
        and issued is not None
    )
    reason = ""
    if consumed is not None and issued is None:
        reason = (
            f"挂靠编号 {port_call_id} 已凭办理单 {consumed.get('办理单号')} "
            "签发的港次审核结果放行离港"
        )
    elif port_call.get("status") not in ("已确认", "已放行"):
        reason = f"挂靠当前为「{port_call.get('status', '')}」，不能放行"
    elif issued is None:
        if related:
            handled = "、".join(
                f"挂靠 {port_call_id_of(row)}（办理单 {row.get('办理单号')}）"
                for row in related
            )
            reason = (
                f"挂靠编号 {port_call_id} 没有指向它的港次审核结果；"
                f"同港已办的是 {handled}，请核对该次挂靠是否已办"
            )
        else:
            reason = f"挂靠编号 {port_call_id} 尚无港次审核结果，不能放行"
    return {
        "ok": True,
        "protocol": current_protocol(),
        "port_call": _port_call_summary(port_call),
        "挂靠编号": port_call_id,
        "audit_results": [serialize_audit(row) for row in bound],
        "effective_result": serialize_audit(effective) if effective else None,
        "已办挂靠编号": port_call_id_of(effective) if effective else None,
        "同港其他挂靠审核": [serialize_audit(row) for row in related],
        "可放行": can_release,
        "放行说明": reason or "可凭已签发的港次审核结果放行",
    }


def consume_port_call_audit(port_call_id: int, *, operator: str = "港口放行") -> dict[str, Any]:
    """港口放行只消费明确指向该挂靠编号的港次审核结果。"""
    port_call = store.find("port_call", port_call_id)
    if port_call is None:
        return {
            "ok": False,
            "code": "PORT_CALL_NOT_FOUND",
            "message": f"挂靠编号 {port_call_id} 不存在",
        }
    if port_call.get("status") == "已离港":
        packet = port_call_audit_packet(port_call_id)
        return {
            "ok": True,
            "code": "ALREADY_RELEASED",
            "message": f"挂靠编号 {port_call_id} 已放行离港",
            "audit_result": serialize_audit(packet["effective_result"]) if packet.get("effective_result") else None,
            "port_call": _port_call_summary(port_call),
            "protocol": current_protocol(),
        }
    if port_call.get("status") != "已确认":
        return {
            "ok": False,
            "code": "PORT_CALL_NOT_RELEASABLE",
            "message": f"挂靠编号 {port_call_id} 当前为「{port_call.get('status', '')}」，不能放行",
            "port_call": _port_call_summary(port_call),
        }

    bound = audits_for_port_call(port_call_id, (AUDIT_ISSUED,))
    if not bound:
        consumed = audits_for_port_call(port_call_id, (AUDIT_CONSUMED,))
        if consumed:
            return {
                "ok": True,
                "code": "ALREADY_CONSUMED",
                "message": "该挂靠的港次审核结果已消费，无需重复放行",
                "audit_result": serialize_audit(consumed[0]),
                "port_call": _port_call_summary(port_call),
                "protocol": current_protocol(),
            }
        packet = port_call_audit_packet(port_call_id)
        return {
            "ok": False,
            "code": "NO_AUDIT_RESULT",
            "message": packet.get("放行说明") or f"挂靠编号 {port_call_id} 尚无港次审核结果，不能放行",
            "related_results": packet.get("同港其他挂靠审核", []),
            "port_call": _port_call_summary(port_call),
            "protocol": current_protocol(),
        }

    released_at = now_iso()
    for audit in bound:
        audit["status"] = AUDIT_CONSUMED
        audit["放行时间"] = released_at
        audit["放行操作"] = operator
    port_call["status"] = "已离港"
    port_call["pending"] = False
    port_call["放行时间"] = released_at
    port_call["港次审核结果"] = bound[0].get("id")
    port_call["审核办理单号"] = bound[0].get("办理单号")
    if not port_call.get("实际到港"):
        port_call["实际到港"] = released_at
    return {
        "ok": True,
        "code": "RELEASED",
        "message": (
            f"港口挂靠 {port_call_id} 已凭办理单 {bound[0].get('办理单号')} "
            f"签发的港次审核结果放行"
        ),
        "audit_result": serialize_audit(bound[0]),
        "audit_results": [serialize_audit(row) for row in bound],
        "port_call": _port_call_summary(port_call),
        "protocol": current_protocol(),
    }


def table_rows() -> list[dict[str, Any]]:
    """港次审核结果全表（内部协议数据，不参与业务模块列表）。"""
    return _table()


def active_audit_for_business(clearance: dict[str, Any]) -> dict[str, Any] | None:
    """旧页重复提交时，按同一次业务（同航次+同申报港口+同申报类型）找回已办结果。

    仅用于幂等判断；真正的冲突校验以申报单和挂靠编号为准。
    """
    key = business_key(clearance)
    for row in audits_for_business(key, ACTIVE_AUDIT_STATUSES):
        return row
    return None


def audit_marker(audit: dict[str, Any]) -> dict[str, Any]:
    """冲突提示里展示的已办凭据：办理单、申报单、挂靠编号与来源协议。"""
    return _audit_marker(audit)
