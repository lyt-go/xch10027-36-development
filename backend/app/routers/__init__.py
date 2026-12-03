"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import resource, analysis, stats, voyage

# 航次专项路由含固定子路径（conflict/events/windows），须先于通用资源路由注册。
ROUTERS = [voyage, analysis, stats, resource]