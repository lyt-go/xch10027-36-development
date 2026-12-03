"""协作单位领域服务：链接调查航次和各项调查工作。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.cross_module import CrossModule
from app.store import store


class CooperationUnitService(BaseModuleService):
    MODULE = "cooperation_unit"
    ENTITY = "协作档案"
    OPERATION_TERM = "确认协作"
    ACTION_HOLD = None
    LIST_FIELDS = ["单位名称", "协作内容", "协作周期", "联系人", "联系方式", "登记人", "协作状态", "备注说明"]
    REQUIRED_FIELDS = ["单位名称", "协作内容", "协作周期"]
    STATUS_ORDER = ["待确认", "已确认", "协作中", "已结束"]
    ACTION_RULES = {"确认协作": "已确认", "启动协作": "协作中", "结束协作": "已结束"}
    NEGATIVE_ACTIONS = []

    def list_entries(self, *, filters=None, keyword=None, status=None, page=1, size=20):
        items, total = super().list_entries(filters=filters, keyword=keyword, status=status, page=page, size=size)
        for item in items:
            content = item.get("协作内容") or ""
            voyages = [r for r in store.rows("research_voyage")
                       if content and (
                           content in (r.get("备注说明") or "")
                           or content in (r.get("调查目标") or "")
                       )]
            item["_link_voyages"] = len(voyages)
            item["_voyages_active"] = len([v for v in voyages if v.get("status") == "执行中"])
        return items, total