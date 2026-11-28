"""通关审核协议路由：协议信息、新版办理单、港次审核结果查询、港口放行。

所有接口都在 ``/api`` 下，且固定路径先于通用 ``/{module}`` 路由注册，
避免 ``clearance`` 等模块名把固定路径抢先匹配掉。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.schemas import AuditPayload, ReleasePayload
from app.services.audit_protocol import (
    audit_packet_for_declaration,
    current_protocol,
    new_protocol_enabled,
    port_call_audit_packet,
    protocol_info,
    serialize_audit,
    table_rows,
)
from app.services.clearance import ClearanceService
from app.services.port_call import PortCallService
from app.store import store

router = APIRouter(prefix="/api", tags=["通关审核协议"])

clearance_service = ClearanceService()
port_call_service = PortCallService()


def _not_found(entry_id: int, label: str) -> HTTPException:
    return HTTPException(status_code=404, detail=f"{label} {entry_id} 不存在或已归档")


@router.get("/clearance/protocol")
def clearance_protocol() -> dict[str, Any]:
    """当前部署生效的审核协议、兼容入口和回滚说明。"""
    return protocol_info()


@router.get("/clearance/audit-results")
def clearance_audit_results(status: str | None = Query(default=None)) -> dict[str, Any]:
    """港次审核结果列表（内部协议表，回滚后仍可查）。"""
    results = [serialize_audit(row) for row in table_rows()]
    if status:
        results = [item for item in results if item.get("状态") == status]
    return {
        "ok": True,
        "protocol": current_protocol(),
        "new_protocol_enabled": new_protocol_enabled(),
        "items": results,
        "total": len(results),
    }


@router.get("/clearance/{entry_id}/audit-result")
def clearance_audit_result(entry_id: int) -> dict[str, Any]:
    """按原申报单号查询港次审核结果：两处放行前都可核对哪次挂靠已办。"""
    # 申报单可能已归档，但结果仍在协议表里：只要按原申报单号查得到就返回。
    entry = store.find("clearance", entry_id)
    packet = audit_packet_for_declaration(entry_id)
    if entry is None and not packet["audit_results"]:
        raise _not_found(entry_id, "申报单")
    packet["markers"] = clearance_service.port_call_markers(entry) if entry else []
    return packet


@router.post("/clearance/{entry_id}/audit")
def clearance_audit(entry_id: int, payload: AuditPayload) -> dict[str, Any]:
    """新版办理单入口：明确指定已确认的挂靠编号。"""
    if not new_protocol_enabled():
        # 回滚到旧协议后，新入口仍保留只读说明，避免切换期间前端请求直接报 404。
        packet = audit_packet_for_declaration(entry_id)
        return {
            "ok": False,
            "code": "PROTOCOL_ROLLED_BACK",
            "protocol": current_protocol(),
            "message": "当前已回滚到旧版审核协议，新版办理单入口暂停；请使用旧页面审核申报，或按原申报单号查询已签发结果",
            "audit_packet": packet,
        }
    outcome = clearance_service.audit_clearance(
        entry_id,
        port_call_id=payload.port_call_id,
        handle_no=payload.handle_no,
        remark=payload.remark or "",
        source_protocol="v2",
    )
    return outcome.as_dict()


@router.get("/port_call/{entry_id}/audit-result")
def port_call_audit_result(entry_id: int) -> dict[str, Any]:
    """港口放行前的核对包：该挂靠指向哪条港次审核结果、同港哪次挂靠已办。"""
    if store.find("port_call", entry_id) is None:
        raise _not_found(entry_id, "挂靠记录")
    return port_call_audit_packet(entry_id)


@router.post("/port_call/{entry_id}/release")
def port_call_release(entry_id: int, payload: ReleasePayload | None = None) -> dict[str, Any]:
    """港口挂靠后续放行：只消费指向该挂靠编号的港次审核结果。"""
    if store.find("port_call", entry_id) is None:
        raise _not_found(entry_id, "挂靠记录")
    packet = port_call_audit_packet(entry_id)
    result = port_call_service.release(
        entry_id, operator=(payload.operator if payload else None) or "港口放行"
    )
    result["核对"] = {
        "可放行": packet.get("可放行"),
        "放行说明": packet.get("放行说明"),
        "同港其他挂靠审核": packet.get("同港其他挂靠审核", []),
    }
    return result
