"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。

固定路径的审核协议路由必须排在通用 ``/{module}`` 资源路由之前。
"""
from __future__ import annotations

from app.routers import clearance_audit, resource

ROUTERS = [clearance_audit, resource]
