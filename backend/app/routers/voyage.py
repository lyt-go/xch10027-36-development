"""调查航次专项接口：冲突交接视图、改派、窗口与事件查询。

这些固定路径必须在通用资源路由之前注册，否则会被 ``/api/{module}/{entry_id}``
的动态路径抢先匹配。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.schemas import ActionResult
from app.services.research_voyage import ResearchVoyageService
from app.store import store

router = APIRouter(prefix="/api", tags=["航次冲突交接"])

service = ResearchVoyageService()


class ReassignPayload(BaseModel):
    voyage_number: str | None = None
    ship_name: str | None = None
    station_code: str | None = None
    window_start: str | None = None
    window_end: str | None = None
    remark: str | None = None


@router.get("/research_voyage/conflict", response_model=dict)
def voyage_conflict(
    voyage_number: str | None = Query(default=None, description="只看某个航次"),
    station_code: str | None = Query(default=None, description="只看某个实际站号"),
) -> dict[str, Any]:
    """航次冲突交接视图：窗口、可出航者、受阻船舶、接续位置与邻站。"""
    return service.conflict_snapshot(
        voyage_number=voyage_number, station_code=station_code
    )


@router.get("/research_voyage/events", response_model=dict)
def voyage_events(
    voyage_number: str | None = Query(default=None),
    station_code: str | None = Query(default=None),
) -> dict[str, Any]:
    """交接记录：领取、通知、回执、延迟、改派、释放都可按航次找回。"""
    events = list(store.rows("voyage_event"))
    if voyage_number:
        events = [
            event for event in events
            if event.get("航次编号") == voyage_number
            or voyage_number in str(event.get("说明", ""))
        ]
    if station_code:
        events = [event for event in events if event.get("站点编号") == station_code]
    return {
        "items": sorted(events, key=lambda row: row.get("id", 0), reverse=True),
        "total": len(events),
    }


@router.get("/research_voyage/windows", response_model=dict)
def voyage_windows(station_code: str | None = Query(default=None)) -> dict[str, Any]:
    """站点取样窗口表；按实际站号区分，同名站不会互相锁死。"""
    rows = list(store.rows("voyage_window"))
    if station_code:
        rows = [row for row in rows if row.get("站点编号") == station_code]
    return {"items": rows, "total": len(rows)}


@router.get("/research_voyage/dispatch", response_model=dict)
def voyage_dispatches(voyage_number: str | None = Query(default=None)) -> dict[str, Any]:
    """站点调度待接办／已接办的未落定窗口。"""
    rows = list(store.rows("station_dispatch"))
    if voyage_number:
        rows = [
            row for row in rows
            if row.get("航次编号") == voyage_number or row.get("接办航次") == voyage_number
        ]
    return {
        "items": sorted(rows, key=lambda row: row.get("id", 0), reverse=True),
        "total": len(rows),
    }


@router.post("/research_voyage/{entry_id}/reassign", response_model=ActionResult)
def reassign_voyage(entry_id: int, payload: ReassignPayload) -> ActionResult:
    """把延迟的航次改派给另一艘船／另一个航次，并给出接续窗口。"""
    entry, message = service.reassign(
        entry_id,
        voyage_number=payload.voyage_number,
        ship_name=payload.ship_name,
        station_code=payload.station_code,
        window_start=payload.window_start,
        window_end=payload.window_end,
        remark=payload.remark,
    )
    return ActionResult(ok=entry is not None, message=message, entry=entry)


class DispatchPayload(BaseModel):
    voyage_number: str | None = None
    remark: str | None = None


@router.post("/research_voyage/dispatch/{dispatch_id}/accept", response_model=ActionResult)
def accept_dispatch(dispatch_id: int, payload: DispatchPayload) -> ActionResult:
    """站点调度从出航窗口凭据接办未落定的窗口。"""
    with store.edit("station_dispatch"):
        row = next(
            (item for item in store.rows("station_dispatch") if item.get("id") == dispatch_id),
            None,
        )
        if row is None:
            raise HTTPException(status_code=404, detail=f"调度单 {dispatch_id} 不存在")
        row["接办航次"] = payload.voyage_number or row.get("接办航次", "")
        row["接办状态"] = "已接办待排期" if not row["接办航次"] else "已接办"
        if payload.remark:
            row["接办说明"] = payload.remark
        entry = dict(row)
    return ActionResult(ok=True, message="站点调度已接办该未落定窗口", entry=entry)
