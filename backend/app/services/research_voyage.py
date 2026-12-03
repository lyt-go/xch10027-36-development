"""调查航次领域服务：链接各调查模块和协作单位，并管理出航窗口凭据。

出航确认不是单纯把状态推进到“已确认”：船长必须先拿到该站出航窗口的凭据。
窗口按“实际站点编号 + 起止时间”判定，同一站点重叠时段只允许一份有效凭据；
同名但属于另一片海域的站点使用不同站号，不会被连带锁住。

站点调度接手的是凭据尚未落定的窗口（例如凭据已签发、回执未到）。迟到、
改派和释放在 ``voyage_event`` 里保留完整轨迹，冲突交接视图据此解释原预约
为何失效、谁仍可出航、另一艘船可接续到哪里。
"""
from __future__ import annotations

from datetime import datetime, timedelta
import re
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


WINDOW_MODULE = "voyage_window"
EVENT_MODULE = "voyage_event"
DISPATCH_MODULE = "station_dispatch"

ACTIVE_CREDENTIAL_STATES = {"待回执", "已回执"}
ACTIVE_VOYAGE_STATES = {"已确认", "执行中", "已延迟"}

_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})(?::\d{2})?$")
class ResearchVoyageService(BaseModuleService):
    MODULE = "research_voyage"
    ENTITY = "航次档案"
    OPERATION_TERM = "确认出航"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "航次编号", "调查海域", "起止日期", "站点编号", "站点名称",
        "窗口开始时间", "窗口结束时间", "调查目标", "参与人员", "船舶名称",
        "原航次编号", "窗口凭据", "凭据状态", "航次状态", "备注说明",
    ]
    REQUIRED_FIELDS = ["航次编号", "调查海域", "起止日期"]
    STATUS_ORDER = ["策划中", "已确认", "已延迟", "执行中", "已完成"]
    ACTION_RULES = {
        "确认出航": "已确认",
        "登记回执": "已确认",
        "提交延迟": "已延迟",
        "释放窗口": "策划中",
        "改派航次": "策划中",
        "开始执行": "执行中",
        "完成航次": "已完成",
    }
    NEGATIVE_ACTIONS = ["提交延迟"]

    # ── 公共列表／登记 ──────────────────────────────────────

    def list_entries(self, *, filters=None, keyword=None, status=None, page=1, size=20):
        items, total = super().list_entries(
            filters=filters, keyword=keyword, status=status, page=page, size=size
        )
        for item in items:
            area = item.get("调查海域") or ""
            voyage = item.get("航次编号") or ""
            plankton = [r for r in store.rows("plankton_survey") if voyage in r.get("备注说明", "")]
            benthos = [r for r in store.rows("benthos_survey") if voyage in r.get("备注说明", "")]
            sediment = [r for r in store.rows("sediment_analysis") if voyage in r.get("备注说明", "")]
            cooperation = store.rows("cooperation_unit")
            item["_link_plankton"] = len(plankton)
            item["_link_benthos"] = len(benthos)
            item["_link_sediment"] = len(sediment)
            item["_link_cooperation"] = len(cooperation)
            self._decorate_window(item)
        return items, total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        entry = store.find(self.MODULE, entry_id)
        if entry:
            self._decorate_window(entry)
        return entry

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        with store.edit_many([self.MODULE, EVENT_MODULE, WINDOW_MODULE]):
            return self._create_entry(values)

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        # 外部录入常用“实际站号／取样窗口”等叫法，登记时统一折算成规范字段，
        # 否则列表和动作拿不到窗口信息。
        normalized = dict(values)
        if not str(normalized.get("站点编号") or "").strip():
            normalized["站点编号"] = self._field(normalized, "实际站号", "站号")
        if not str(normalized.get("站点名称") or "").strip():
            normalized["站点名称"] = self._field(normalized, "取样站名称", "出航站名称")
        if not str(normalized.get("窗口开始时间") or "").strip():
            shared = self._field(normalized, "窗口", "窗口时间", "出航窗口", "取样窗口")
            ranges = self._split_range(shared) if shared else None
            if ranges:
                normalized["窗口开始时间"] = ranges[0]
                normalized["窗口结束时间"] = (
                    normalized.get("窗口结束时间") or ranges[1]
                )
        entry, missing = super()._create_entry(normalized)
        if missing or entry is None:
            return entry, missing
        entry["窗口凭据"] = entry.get("窗口凭据") or ""
        entry["凭据状态"] = entry.get("凭据状态") or "未签发"
        seat = self._window(entry)
        if seat:
            self._remember_window(entry, seat)
        if entry.get("原航次编号"):
            self._log_event(
                entry,
                "改派",
                f"改派自航次 {entry.get('原航次编号')}，接收站点 "
                f"{entry.get('站点编号') or '未指定'} 的窗口安排",
            )
        return entry, []

    # ── 动作 ────────────────────────────────────────────────

    def run_action(self, entry_id: int, action: str, remark: str | None = None):
        with store.edit_many([self.MODULE, EVENT_MODULE, WINDOW_MODULE, DISPATCH_MODULE]):
            return self._run_action(entry_id, action, remark=remark)

    def _run_action(self, entry_id: int, action: str, remark: str | None = None):
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        if action == "确认出航":
            return self._confirm_departure(entry, remark)
        if action == "登记回执":
            return self._register_receipt(entry, remark)
        if action == "提交延迟":
            return self._register_delay(entry, remark)
        if action == "释放窗口":
            return self._release_window(entry, remark)
        if action == "改派航次":
            return self._reassign_in_place(entry, remark)

        target = self.ACTION_RULES[action]
        if action == "开始执行":
            seat = self._window(entry)
            # 老档案没有实际站号和窗口字段时视为历史航次，不做新凭据校验；
            # 一旦登记过窗口安排，就必须持有该窗口的凭据才能执行。
            if seat and not self._has_live_credential(entry):
                return None, (
                    f"缺少{self.ENTITY}「{entry.get('航次编号')}」的出航窗口凭据，"
                    "不能开始执行；请先在航次页确认出航"
                )
        entry["status"] = target
        entry["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        if action == "完成航次":
            entry["凭据状态"] = "已释放"
        self._on_status_change(entry_id, action, target)
        self._sync_window_state(entry)
        return entry, f"{self.ENTITY}已{action}"

    def _confirm_departure(self, entry, remark):
        seat = self._window(entry)
        if not seat:
            return None, (
                "缺少站点编号或出航窗口起止时间，无法核验共享取样窗口；"
                "请在航次中补充实际站号、窗口开始时间和窗口结束时间"
            )
        conflicts = self._conflicting_credentials(entry, seat)
        if conflicts:
            holder = conflicts[0]
            return None, self._conflict_message(entry, holder)

        credential = self._issue_credential(entry, seat)
        entry["status"] = "已确认"
        entry["pending"] = False
        entry["abnormal"] = False
        entry["窗口凭据"] = credential
        entry["凭据状态"] = "待回执"
        entry["凭据签发时间"] = self._now()
        entry["窗口落定状态"] = "待回执"
        entry.pop("失效原因", None)
        self._remember_window(entry, seat, credential=credential)
        self._log_event(
            entry, "领取",
            f"船长领取 {seat['label']} 出航窗口凭据 {credential}，回执尚未到达",
            credential=credential,
        )
        self._claim_dispatch(entry, seat)
        self._log_event(
            entry, "通知",
            f"已向船舶 {entry.get('船舶名称') or '未指定'} 发送出航窗口通知，等待回执",
            credential=credential,
        )
        self._on_status_change(entry["id"], "确认出航", "已确认")
        return entry, (
            f"{self.ENTITY}已确认出航；已取得站点 {seat['站点编号']} "
            f"{seat['label']} 出航窗口凭据 {credential}（待回执）"
        )

    def _register_receipt(self, entry, remark):
        credential = entry.get("窗口凭据") or ""
        if not credential or entry.get("凭据状态") not in ("待回执", "已回执"):
            return None, (
                f"航次 {entry.get('航次编号')} 没有待回执的出航窗口凭据，"
                "无法登记回执；请先确认出航"
            )
        entry["凭据状态"] = "已回执"
        entry["窗口落定状态"] = "已落定"
        entry["回执时间"] = self._now()
        self._log_event(
            entry, "回执",
            f"出航窗口凭据 {credential} 回执已到达，窗口落定"
            + (f"；{remark}" if remark else ""),
            credential=credential,
        )
        self._sync_window_state(entry)
        return entry, f"出航窗口凭据 {credential} 回执已登记，窗口已落定"

    def _register_delay(self, entry, remark):
        reason = (remark or "").strip() or "上一组复测延迟"
        entry["status"] = "已延迟"
        entry["pending"] = True
        entry["abnormal"] = True
        entry["延迟原因"] = reason
        self._log_event(
            entry, "延迟",
            f"提交延迟：{reason}；原出航窗口预约需由站点调度接手"
            + (f"（原凭据 {entry.get('窗口凭据')}）" if entry.get("窗口凭据") else ""),
            credential=entry.get("窗口凭据") or "",
        )
        credential = entry.get("窗口凭据") or ""
        if credential and entry.get("凭据状态") in ACTIVE_CREDENTIAL_STATES:
            entry["凭据状态"] = "已失效"
            entry["窗口落定状态"] = "原预约失效"
            entry["失效原因"] = f"提交延迟：{reason}"
            self._open_dispatch(
                entry,
                reason,
                assignee=self._window_holder(entry),
            )
            self._log_event(
                entry, "失效",
                f"原窗口凭据 {credential} 因延迟失效，船长可查询失效原因并重新预约",
                credential=credential,
            )
        seat = self._window(entry)
        if seat:
            self._sync_window_state(entry)
        return entry, (
            f"{self.ENTITY}已提交延迟（{reason}）；"
            + ("原窗口凭据已失效，站点调度已接手未落定窗口"
               if credential and entry.get("凭据状态") == "已失效"
               else "原窗口未签发凭据")
        )

    def _release_window(self, entry, remark):
        credential = entry.get("窗口凭据") or ""
        entry["status"] = "策划中"
        entry["pending"] = True
        entry["凭据状态"] = "已释放" if credential else "未签发"
        entry["窗口落定状态"] = "已释放"
        entry["失效原因"] = (remark or "主动释放出航窗口").strip()
        self._sync_window_state(entry)
        self._log_event(
            entry, "释放",
            f"释放出航窗口预约" + (f"（原凭据 {credential}）" if credential else "")
            + f"：{entry['失效原因']}",
            credential=credential,
        )
        return entry, (
            f"{self.ENTITY}已释放出航窗口"
            + (f"，原凭据 {credential} 不再支持出航" if credential else "")
        )

    def _reassign_in_place(self, entry, remark):
        credential = entry.get("窗口凭据") or ""
        old_voyage = entry.get("航次编号") or ""
        entry["status"] = "策划中"
        entry["pending"] = True
        entry["凭据状态"] = "已撤销" if credential else "未签发"
        entry["窗口落定状态"] = "待改派"
        entry["失效原因"] = remark or "航次改派"
        self._log_event(
            entry, "改派",
            f"航次 {old_voyage} 改派：{remark or '待指定新船舶与新窗口'}；"
            f"原窗口凭据 {credential or '未签发'} 已撤销，原领取和通知记录仍可查询",
            credential=credential,
        )
        self._sync_window_state(entry)
        return entry, f"{self.ENTITY}已改派，原窗口凭据已撤销"

    def reassign(
        self,
        entry_id: int,
        *,
        voyage_number: str | None = None,
        ship_name: str | None = None,
        station_code: str | None = None,
        window_start: str | None = None,
        window_end: str | None = None,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """把一次出航改派给另一艘船／另一个航次。

        ``voyage_number`` 与当前航次不同时新建一条航次档案，原航次保留在交接
        记录里，便于受影响船长找回此前的领取和通知。
        """
        with store.edit_many([self.MODULE, EVENT_MODULE, WINDOW_MODULE, DISPATCH_MODULE]):
            source = store.find(self.MODULE, entry_id)
            if source is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            target_number = (voyage_number or source.get("航次编号") or "").strip()
            if not target_number:
                return None, "改派需要目标航次编号"
            existing = next(
                (
                    row for row in store.rows(self.MODULE)
                    if row.get("航次编号") == target_number
                    and row.get("id") != source.get("id")
                ),
                None,
            )
            if existing is not None:
                # 接班人已为另一艘船排好同一时段时，直接改派到那条航次档案，
                # 不新增重复档案，工作视图和出航动作看到的是同一条记录。
                payload = existing
            elif target_number != source.get("航次编号"):
                payload = self._new_voyage_from(source, target_number)
            else:
                payload = source
            payload["船舶名称"] = ship_name or payload.get("船舶名称") or ""
            payload["站点编号"] = station_code or payload.get("站点编号") or ""
            payload["窗口开始时间"] = window_start or payload.get("窗口开始时间") or ""
            payload["窗口结束时间"] = window_end or payload.get("窗口结束时间") or ""
            payload["原航次编号"] = source.get("航次编号") or ""
            payload["窗口凭据"] = ""
            payload["凭据状态"] = "未签发"
            payload["窗口落定状态"] = "待确认"
            payload["status"] = "策划中"
            payload["pending"] = True
            payload["abnormal"] = False
            payload.pop("失效原因", None)
            # 原航次的未落定窗口由站点调度接手；原凭据撤销但历史保留。
            old_credential = source.get("窗口凭据") or ""
            if old_credential and source.get("凭据状态") in ACTIVE_CREDENTIAL_STATES:
                source["凭据状态"] = "已撤销"
                source["窗口落定状态"] = "已改派"
                source["失效原因"] = remark or f"已改派给航次 {target_number}"
                self._open_dispatch(source, source["失效原因"], assignee=target_number)
                self._log_event(
                    source, "失效",
                    f"原凭据 {old_credential} 因改派给 {target_number} 而失效，"
                    "此前的领取和通知记录仍可找回",
                    credential=old_credential,
                )
            seat = self._window(payload)
            if seat:
                self._remember_window(payload, seat)
            self._log_event(
                payload, "改派",
                f"航次 {source.get('航次编号')} 改派为 {target_number}"
                + (f"（船舶 {payload['船舶名称']}）" if payload.get("船舶名称") else "")
                + f"；接续窗口 {seat['label'] if seat else '待指定'}"
                + (f"；{remark}" if remark else ""),
                credential="",
            )
            if source.get("航次编号") != payload.get("航次编号"):
                self._log_event(
                    source, "改派",
                    f"本航次已改派给航次 {payload.get('航次编号')}"
                    + (f"（船舶 {payload.get('船舶名称')}）" if payload.get("船舶名称") else "")
                    + (f"，接续窗口 {seat['label']}" if seat else "")
                    + (f"；{remark}" if remark else ""),
                )
            self._sync_window_state(source)
            self._sync_window_state(payload)
            return payload, (
                f"{self.ENTITY}已改派给航次 {target_number}"
                + (f"（船舶 {payload.get('船舶名称')}）" if payload.get("船舶名称") else "")
                + (f"，接续窗口 {seat['label']}" if seat else "，待指定接续窗口")
            )

    def _new_voyage_from(self, source, voyage_number: str) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        for field in self.LIST_FIELDS:
            entry[field] = source.get(field) or ""
        entry["航次编号"] = voyage_number
        entry["status"] = "策划中"
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry

    # ── 窗口计算 ──────────────────────────────────────────────

    @staticmethod
    def _field(entry, *names) -> str:
        """接受同一业务字段的几种常见写法，避免旧档案或外部录入读不到窗口。"""
        for name in names:
            value = entry.get(name)
            if value not in (None, ""):
                return str(value).strip()
        return ""

    def _window(self, entry) -> dict[str, Any] | None:
        code = self._field(entry, "站点编号", "实际站号", "站号")
        if not code:
            code = self._code_from_text(
                self._field(entry, "站点名称", "取样站点", "出航站点", "窗口")
            )
        start, end, day = self._window_times(entry)
        if not code or not start or not end:
            return None
        return {
            "站点编号": code,
            "站点名称": str(entry.get("站点名称") or "").strip(),
            "调查海域": str(entry.get("调查海域") or "").strip(),
            "start": start,
            "end": end,
            "day": day,
            "label": self._label(start, end, day),
        }

    @staticmethod
    def _code_from_text(text: str) -> str:
        match = re.search(r"\b([A-Za-z]+[-_]?\d+)\b", text or "")
        return match.group(1) if match else ""

    @staticmethod
    def _window_times(entry):
        start_raw = ResearchVoyageService._field(
            entry, "窗口开始时间", "取样窗口开始时间", "出航窗口开始时间"
        )
        end_raw = ResearchVoyageService._field(
            entry, "窗口结束时间", "取样窗口结束时间", "出航窗口结束时间"
        )
        if not start_raw and not end_raw:
            shared = ResearchVoyageService._field(entry, "窗口", "窗口时间", "出航窗口", "取样窗口")
            if shared:
                start_raw = shared
            else:
                # “2026-10-12 08:00–09:00”这类把日期和时段写在一起的老档案。
                combined = ResearchVoyageService._field(entry, "起止日期")
                ranges = ResearchVoyageService._split_range(combined) if combined else None
                if ranges:
                    start_raw, end_raw = ranges[0], ranges[1]
        hint = (
            ResearchVoyageService._field(entry, "窗口日期")
            or ResearchVoyageService._field(entry, "起止日期")
        )
        date_hint = ResearchVoyageService._first_date(hint)
        start_date = date_hint
        end_date = date_hint

        ranges = ResearchVoyageService._split_range(str(start_raw or ""))
        if ranges:
            start_text, maybe_end = ranges
            start_raw, end_raw = start_text, end_raw or maybe_end
        eranges = ResearchVoyageService._split_range(str(end_raw or ""))
        if eranges and len(eranges) == 2:
            start_raw = start_raw or eranges[0]
            end_raw = eranges[1]

        parsed_start = ResearchVoyageService._parse_datetime(str(start_raw or ""), date_hint)
        if parsed_start:
            start, start_date = parsed_start
        else:
            start = None
        parsed_end = ResearchVoyageService._parse_datetime(str(end_raw or ""), start_date or date_hint)
        if parsed_end:
            end, end_date = parsed_end
        else:
            end = None
        if start is None or end is None:
            return None, None, date_hint
        cross_day = end_date and start_date and end_date > start_date
        if end <= start and not cross_day:
            end = end + timedelta(days=1)
        return start, end, start_date

    @staticmethod
    def _split_range(text: str):
        text = text.strip()
        if not text:
            return None
        # 日期里的连字符不能当作时间分隔符，先找时间部分。
        match = re.match(
            r"^(\d{4}[-/.]\d{1,2}[-/.]\d{1,2}(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?)"
            r"\s*(?:至|–|—|~|-|到)\s*"
            r"(\d{1,2}:\d{2}(?::\d{2})?)$",
            text,
        )
        if match:
            return match.group(1), match.group(2)
        match = re.match(
            r"^(\d{1,2}:\d{2}(?::\d{2})?)\s*(?:至|–|—|~|-|到)\s*"
            r"(\d{1,2}:\d{2}(?::\d{2})?)$",
            text,
        )
        if match:
            return match.group(1), match.group(2)
        return None

    @staticmethod
    def _first_date(text: str):
        match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
        if not match:
            return None
        return f"{int(match.group(1)):04d}-{int(match.group(2)):02d}-{int(match.group(3)):02d}"

    @staticmethod
    def _parse_datetime(text: str, date_hint: str | None):
        text = text.strip()
        if not text:
            return None
        date_text = date_hint
        time_text = None
        match = re.match(
            r"^(\d{4}[-/.]\d{1,2}[-/.]\d{1,2})(?:[ T]+(\d{1,2}:\d{2}(?::\d{2})?))?$",
            text,
        )
        if match:
            # _first_date 负责把年月日规范成 ISO，避免被三种分隔符干扰。
            date_text = ResearchVoyageService._first_date(match.group(1))
            time_text = match.group(2) or "00:00"
        else:
            time_match = _TIME_RE.match(text)
            if time_match:
                time_text = text
            else:
                return None
        if not date_text:
            date_text = "1970-01-01"
        try:
            year, month, day = (int(part) for part in date_text.split("-"))
            hour, minute = (int(part) for part in time_text.split(":")[:2])
            return datetime(year, month, day, hour, minute), date_text
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _label(start, end, day):
        if day:
            return f"{start:%Y-%m-%d %H:%M}–{end:%H:%M}"
        return f"{start:%H:%M}–{end:%H:%M}"

    def _has_live_credential(self, entry) -> bool:
        return bool(entry.get("窗口凭据")) and entry.get("凭据状态") in ACTIVE_CREDENTIAL_STATES

    def _conflicting_credentials(self, entry, seat) -> list[dict]:
        conflicts = []
        for other in store.rows(self.MODULE):
            if other.get("id") == entry.get("id"):
                continue
            if other.get("status") not in ACTIVE_VOYAGE_STATES:
                continue
            if not self._has_live_credential(other):
                continue
            other_seat = self._window(other)
            if not other_seat or other_seat["站点编号"] != seat["站点编号"]:
                continue
            if self._overlaps(seat, other_seat):
                conflicts.append(other)
        return sorted(conflicts, key=lambda row: row.get("凭据签发时间", ""))

    @staticmethod
    def _overlaps(left, right) -> bool:
        return left["start"] < right["end"] and right["start"] < left["end"]

    def _conflict_message(self, entry, holder) -> str:
        seat = self._window(entry)
        holder_seat = self._window(holder)
        return (
            f"站点 {seat['站点编号']} {seat['label']} 窗口已被航次 "
            f"{holder.get('航次编号')}（船舶 {holder.get('船舶名称') or '未指定'}，"
            f"凭据 {holder.get('窗口凭据')}）占用，同一重叠时段只能支持一份可出航凭据；"
            f"航次 {entry.get('航次编号')} 暂不能出航。"
            f"可行接续：{self._continuation(entry, seat, holder)}"
        )

    def _decorate_window(self, entry) -> None:
        seat = self._window(entry)
        if not seat:
            entry["_可出航"] = False
            entry["_出航资格"] = "未填写实际站号／窗口时间，无法确认"
            entry["_窗口"] = ""
            entry["_冲突船舶"] = ""
            entry["_接续窗口"] = ""
            return
        entry["_窗口"] = seat["label"]
        conflicts = self._conflicting_credentials(entry, seat)
        if self._has_live_credential(entry):
            entry["_可出航"] = True
            entry["_出航资格"] = f"持有出航窗口凭据（{entry.get('凭据状态')}）"
        elif entry.get("凭据状态") in ("已失效", "已释放", "已撤销") and entry.get("失效原因"):
            entry["_可出航"] = False
            entry["_出航资格"] = f"原预约已失效：{entry['失效原因']}"
        elif conflicts:
            entry["_可出航"] = False
            holder = conflicts[0]
            entry["_出航资格"] = (
                f"窗口被航次 {holder.get('航次编号')}（船舶 "
                f"{holder.get('船舶名称') or '未指定'}）占用"
            )
            entry["_冲突船舶"] = "、".join(
                str(row.get("船舶名称") or row.get("航次编号") or "") for row in conflicts
            )
        elif entry.get("status") == "已完成":
            entry["_可出航"] = False
            entry["_出航资格"] = "航次已完成"
        else:
            entry["_可出航"] = True
            entry["_出航资格"] = "窗口空闲，可领取出航凭据"
        entry["_接续窗口"] = (
            "" if entry["_可出航"] else self._continuation(entry, seat, conflicts[0] if conflicts else None)
        )
        entry["_窗口落定状态"] = entry.get("窗口落定状态") or (
            "已落定" if entry.get("凭据状态") == "已回执"
            else "待回执" if entry.get("凭据状态") == "待回执"
            else "未落定"
        )

    # ── 接续与邻站 ────────────────────────────────────────────

    def _continuation(self, entry, seat, holder=None) -> str:
        duration = max(seat["end"] - seat["start"], timedelta(hours=1))
        same_station_next = seat["end"]
        for _ in range(12):
            if self._slot_free(entry, seat["站点编号"], same_station_next, duration):
                return (
                    f"站点 {seat['站点编号']} {same_station_next:%H:%M}–"
                    f"{(same_station_next + duration):%H:%M}（同站下一档）"
                )
            same_station_next += duration
        adjacent = self._adjacent_stations(seat)
        for station in adjacent:
            if station["可出航窗口"]:
                return (
                    f"邻站 {station['站点编号']} {station['可出航窗口']}"
                    f"（{station['说明']}）"
                )
        return "同站与邻站暂无可接续窗口，请由站点调度重新排期"

    def _slot_free(self, entry, code, start, duration) -> bool:
        try:
            end = start + duration
        except TypeError:
            return True
        return (
            not self._slot_taken(entry, code, start, end)
            and not self._window_row_taken(code, start, end)
        )

    def _slot_taken(self, entry, code, start, end) -> bool:
        probe_seat = self._window({
            "站点编号": code,
            "窗口开始时间": f"{start:%Y-%m-%d %H:%M}",
            "窗口结束时间": f"{end:%Y-%m-%d %H:%M}",
        })
        if not probe_seat:
            return False
        for other in store.rows(self.MODULE):
            if other.get("id") == entry.get("id"):
                continue
            if not self._has_live_credential(other) or other.get("status") not in ACTIVE_VOYAGE_STATES:
                continue
            other_seat = self._window(other)
            if other_seat and other_seat["站点编号"] == code and self._overlaps(probe_seat, other_seat):
                return True
        return False

    def _adjacent_stations(self, seat, neighbours_radius: int = 1) -> list[dict[str, Any]]:
        known = self._known_stations()
        target_code = seat["站点编号"]
        prefix, number = self._code_parts(target_code)
        neighbours = []
        max_distance = 1 + neighbours_radius
        for code in sorted(known):
            if code == target_code:
                continue
            other_prefix, other_number = self._code_parts(code)
            same_prefix_neighbour = (
                prefix and other_prefix == prefix
                and 0 < abs(other_number - number) <= max_distance
            )
            if not same_prefix_neighbour:
                continue
            info = known[code]
            free = self._next_free_slot(seat, code)
            same_sea = info.get("调查海域") == seat.get("调查海域")
            neighbours.append({
                "站点编号": code,
                "站点名称": info.get("站点名称", ""),
                "调查海域": info.get("调查海域", ""),
                "可出航窗口": free,
                "说明": "同海域邻站" if same_sea else "相邻站号（不同海域）",
                "同海域": same_sea,
            })
        # 同海域邻站优先，其次是有空档的站，便于调度直接排到最近的可用窗口。
        neighbours.sort(key=lambda item: (not item["同海域"], not item["可出航窗口"], item["站点编号"]))
        return neighbours

    def _known_stations(self) -> dict[str, dict]:
        known: dict[str, dict] = {}
        for row in store.rows("station_register"):
            code = str(row.get("站点编号") or "").strip()
            if code:
                known[code] = {
                    "站点名称": row.get("站点名称", ""),
                    "调查海域": row.get("所属海域", ""),
                }
        for row in store.rows(self.MODULE):
            code = str(row.get("站点编号") or "").strip()
            if code and code not in known:
                known[code] = {
                    "站点名称": row.get("站点名称", ""),
                    "调查海域": row.get("调查海域", ""),
                }
        return known

    def _next_free_slot(self, seat, code) -> str:
        duration = max(seat["end"] - seat["start"], timedelta(hours=1))
        start = seat["start"].replace(hour=seat["start"].hour, minute=seat["start"].minute)
        # 邻站优先沿用同一时段，被占用则顺延；同时按站号查登记表的已知窗口。
        probe = _NoEntry()
        for _ in range(12):
            if (
                not self._slot_taken(probe, code, start, start + duration)
                and not self._window_row_taken(code, start, start + duration)
            ):
                return f"{start:%H:%M}–{(start + duration):%H:%M}"
            start += duration
        return ""

    def _window_row_taken(self, code, start, end) -> bool:
        """站点窗口表里预留的时段同样不能重复派给邻站。"""
        for row in store.rows(WINDOW_MODULE):
            if str(row.get("站点编号")) != code:
                continue
            try:
                row_start = datetime.strptime(row.get("开始时间", ""), "%Y-%m-%d %H:%M")
                row_end = datetime.strptime(row.get("结束时间", ""), "%Y-%m-%d %H:%M")
            except ValueError:
                continue
            if row.get("窗口状态") == "已占用" and start < row_end and row_start < end:
                return True
        return False

    @staticmethod
    def _code_parts(code: str) -> tuple[str, int]:
        match = re.match(r"^([A-Za-z_-]*)(\d+)$", code)
        if not match:
            return "", 0
        return match.group(1), int(match.group(2))

    # ── 事件与调度 ────────────────────────────────────────────

    @staticmethod
    def _now() -> str:
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def _remember_window(self, entry, seat, credential: str | None = None) -> None:
        rows = store.rows(WINDOW_MODULE)
        for row in rows:
            if (
                str(row.get("站点编号")) == seat["站点编号"]
                and str(row.get("开始时间")) == seat["start"].strftime("%Y-%m-%d %H:%M")
                and str(row.get("结束时间")) == seat["end"].strftime("%Y-%m-%d %H:%M")
            ):
                row["站点名称"] = seat["站点名称"] or row.get("站点名称", "")
                row["调查海域"] = seat["调查海域"] or row.get("调查海域", "")
                if credential:
                    row["窗口凭据"] = credential
                    row["航次编号"] = entry.get("航次编号", "")
                    row["船舶名称"] = entry.get("船舶名称", "")
                return
        rows.append({
            "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1,
            "站点编号": seat["站点编号"],
            "站点名称": seat["站点名称"],
            "调查海域": seat["调查海域"],
            "开始时间": seat["start"].strftime("%Y-%m-%d %H:%M"),
            "结束时间": seat["end"].strftime("%Y-%m-%d %H:%M"),
            "航次编号": entry.get("航次编号", "") if credential else "",
            "船舶名称": entry.get("船舶名称", "") if credential else "",
            "窗口凭据": credential or "",
            "窗口状态": "已占用" if credential else "可用",
        })

    def _sync_window_state(self, entry) -> None:
        seat = self._window(entry)
        if not seat:
            return
        for row in store.rows(WINDOW_MODULE):
            if (
                str(row.get("站点编号")) == seat["站点编号"]
                and str(row.get("开始时间")) == seat["start"].strftime("%Y-%m-%d %H:%M")
                and str(row.get("结束时间")) == seat["end"].strftime("%Y-%m-%d %H:%M")
            ):
                row["窗口状态"] = (
                    "已占用" if self._has_live_credential(entry)
                    else "已失效" if entry.get("凭据状态") in ("已失效", "已撤销", "已释放")
                    else "可用"
                )
                row["窗口凭据"] = entry.get("窗口凭据", "")
                row["航次编号"] = entry.get("航次编号", "")
                row["船舶名称"] = entry.get("船舶名称", "")

    def _issue_credential(self, entry, seat) -> str:
        return (
            f"WIN-{seat['站点编号']}-{seat['start']:%Y%m%d%H%M}-"
            f"{seat['end']:%H%M}-{entry.get('航次编号') or entry.get('id')}"
        )

    def _window_holder(self, entry) -> str:
        """延迟当时窗口若已被别的航次接走，交接单直接记录接办航次。"""
        seat = self._window(entry)
        if not seat:
            return ""
        for other in store.rows(self.MODULE):
            if other.get("id") == entry.get("id"):
                continue
            if not self._has_live_credential(other):
                continue
            other_seat = self._window(other)
            if (
                other_seat
                and other_seat["站点编号"] == seat["站点编号"]
                and self._overlaps(seat, other_seat)
            ):
                return str(other.get("航次编号") or "")
        return ""

    def _open_dispatch(self, entry, reason: str, assignee: str | None = None) -> None:
        rows = store.rows(DISPATCH_MODULE)
        window = self._window(entry)
        rows.append({
            "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1,
            "调度编号": f"SD-{len(rows) + 1:04d}",
            "站点编号": window["站点编号"] if window else entry.get("站点编号", ""),
            "窗口开始时间": window["start"].strftime("%Y-%m-%d %H:%M") if window else "",
            "窗口结束时间": window["end"].strftime("%Y-%m-%d %H:%M") if window else "",
            "航次编号": entry.get("航次编号", ""),
            "船舶名称": entry.get("船舶名称", ""),
            "原凭据编号": entry.get("窗口凭据", ""),
            "接办状态": "已接办待排期" if assignee else "待接办",
            "接办航次": assignee or "",
            "接办说明": reason,
            "创建时间": self._now(),
        })

    def _claim_dispatch(self, entry, seat) -> None:
        """窗口被正式领取凭据后，站点调度单从待接办转为已接办。"""
        for row in store.rows(DISPATCH_MODULE):
            if row.get("接办状态") not in ("待接办", "已接办待排期"):
                continue
            if str(row.get("站点编号") or "").strip() != seat["站点编号"]:
                continue
            row_start = row.get("窗口开始时间", "")
            if not row_start.startswith(seat["start"].strftime("%Y-%m-%d")):
                continue
            row["接办状态"] = "已接办"
            row["接办航次"] = entry.get("航次编号", "")

    def _log_event(
        self,
        entry,
        event_type: str,
        detail: str,
        credential: str = "",
    ) -> None:
        rows = store.rows(EVENT_MODULE)
        window = self._window(entry)
        rows.append({
            "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1,
            "时间": self._now(),
            "事件类型": event_type,
            "航次编号": entry.get("航次编号", ""),
            "船舶名称": entry.get("船舶名称", ""),
            "站点编号": window["站点编号"] if window else entry.get("站点编号", ""),
            "窗口": window["label"] if window else "",
            "窗口凭据": credential,
            "说明": detail,
        })

    # ── 冲突交接视图 ────────────────────────────────────────

    def conflict_snapshot(self, voyage_number: str | None = None,
                          station_code: str | None = None) -> dict[str, Any]:
        all_rows = list(store.rows(self.MODULE))
        rows = all_rows
        if station_code:
            rows = [
                row for row in rows
                if (window := self._window(row)) and window["站点编号"] == station_code
            ]
        if voyage_number:
            focus = [row for row in rows if row.get("航次编号") == voyage_number]
            seats = [seat for seat in (self._window(row) for row in focus) if seat]
            # 同一站重叠时段的所有航次都属于这次冲突，不能只看目标航次本身，
            # 否则会看不到正在占用窗口的另一艘船。
            rows = [
                row for row in all_rows
                if any(
                    (overlap := self._window(row))
                    and overlap["站点编号"] == seat["站点编号"]
                    and self._overlaps(seat, overlap)
                    for seat in seats
                )
            ] if seats else []
        groups = self._window_groups(rows)
        implicated = {row.get("航次编号") for row in rows if row.get("航次编号")}
        events = list(store.rows(EVENT_MODULE))
        if voyage_number:
            events = [
                event for event in events
                if event.get("航次编号") in implicated
            ]
        dispatches = list(store.rows(DISPATCH_MODULE))
        if voyage_number:
            dispatches = [
                row for row in dispatches
                if row.get("航次编号") in implicated
                or row.get("接办航次") in implicated
            ]
        if station_code:
            dispatches = [row for row in dispatches if row.get("站点编号") == station_code]
        return {
            "items": groups,
            "windows": groups,
            "events": sorted(events, key=lambda row: row.get("id", 0), reverse=True),
            "dispatches": sorted(dispatches, key=lambda row: row.get("id", 0), reverse=True),
            "summary": {
                "窗口数": len(groups),
                "冲突窗口数": sum(1 for group in groups if group["冲突"]),
                "可出航航次": sum(len(group["可出航"]) for group in groups),
                "受阻航次": sum(len(group["受阻"]) for group in groups),
            },
        }

    def _window_groups(self, rows) -> list[dict[str, Any]]:
        clusters: list[dict[str, Any]] = []
        for row in rows:
            seat = self._window(row)
            if not seat:
                continue
            for cluster in clusters:
                if cluster["seat"]["站点编号"] != seat["站点编号"]:
                    continue
                if self._overlaps(cluster["seat"], seat):
                    cluster["rows"].append(row)
                    cluster["seat"]["start"] = min(cluster["seat"]["start"], seat["start"])
                    cluster["seat"]["end"] = max(cluster["seat"]["end"], seat["end"])
                    break
            else:
                clusters.append({"seat": dict(seat), "rows": [row]})
        return [self._group_view(cluster) for cluster in clusters]

    def _group_view(self, cluster) -> dict[str, Any]:
        seat = cluster["seat"]
        rows = cluster["rows"]
        active = sorted(
            [row for row in rows if self._has_live_credential(row)],
            key=lambda row: row.get("凭据签发时间", ""),
        )
        eligible, blocked = [], []
        for row in rows:
            if self._has_live_credential(row):
                row["_可出航"] = True
                row["_出航资格"] = f"持有效出航窗口凭据（{row.get('凭据状态')}）"
            elif row.get("status") == "已完成":
                row["_可出航"] = False
                row["_出航资格"] = "航次已完成，窗口已释放"
            elif row.get("凭据状态") in ("已失效", "已撤销", "已释放"):
                row["_可出航"] = False
                row["_出航资格"] = (
                    f"原预约已失效：{row.get('失效原因') or row.get('凭据状态')}"
                )
            elif active:
                row["_可出航"] = False
                row["_出航资格"] = (
                    f"窗口已由航次 {active[0].get('航次编号')}（船舶 "
                    f"{active[0].get('船舶名称') or '未指定'}）占用"
                )
            elif len(rows) > 1:
                # 多个航次抢同一未落定窗口时，先到的一艘可去领取凭据，
                # 其余等凭据落定或由站点调度改派，避免视图里出现两个“可出航”。
                first = min(rows, key=lambda item: item.get("id", 0))
                if row.get("id") == first.get("id"):
                    row["_可出航"] = True
                    row["_出航资格"] = "窗口空闲，可优先领取出航凭据"
                else:
                    row["_可出航"] = False
                    row["_出航资格"] = (
                        f"窗口尚未落定，航次 {first.get('航次编号')}（船舶 "
                        f"{first.get('船舶名称') or '未指定'}）可先领取凭据"
                    )
            else:
                row["_可出航"] = True
                row["_出航资格"] = "窗口空闲，可领取出航凭据"
            (eligible if row.get("_可出航") else blocked).append(row)
        for row in blocked:
            row["_接续窗口"] = ""
            seat_for_row = self._window(row)
            if seat_for_row:
                # 从原窗口结束时刻往后排，已被别人占用的档位会继续顺延。
                row["_接续窗口"] = self._continuation(row, seat_for_row)
        primary = eligible[0] if eligible else None
        alternatives: list[dict[str, Any]] = []
        for row in blocked:
            alternatives.append({
                "航次编号": row.get("航次编号", ""),
                "船舶名称": row.get("船舶名称", ""),
                "原因": row.get("_出航资格", ""),
                "可出航窗口": row.get("_接续窗口", ""),
                "原凭据": row.get("窗口凭据", ""),
                "原凭据状态": row.get("凭据状态", ""),
            })
        return {
            "站点编号": seat["站点编号"],
            "站点名称": seat["站点名称"],
            "调查海域": seat["调查海域"],
            "窗口开始时间": f"{seat['start']:%Y-%m-%d %H:%M}",
            "窗口结束时间": f"{seat['end']:%H:%M}",
            "窗口": seat["label"],
            "窗口凭据": primary.get("窗口凭据", "") if primary else "",
            "冲突": len(rows) > 1,
            "航次": [self._row_view(row) for row in rows],
            "可出航": [self._row_view(row) for row in eligible],
            "受阻": [self._row_view(row) for row in blocked],
            "可出航者": self._row_view(primary) if primary else None,
            "受阻船舶": alternatives,
            "另一艘可办窗口": alternatives[0]["可出航窗口"] if alternatives else "",
            "接续位置": alternatives[0]["可出航窗口"] if alternatives else "",
            "邻站": self._adjacent_stations(seat),
        }

    @staticmethod
    def _row_view(row) -> dict[str, Any]:
        return {
            "id": row.get("id"),
            "航次编号": row.get("航次编号", ""),
            "船舶名称": row.get("船舶名称", ""),
            "status": row.get("status", ""),
            "窗口凭据": row.get("窗口凭据", ""),
            "凭据状态": row.get("凭据状态", ""),
            "可出航": bool(row.get("_可出航")),
            "出航资格": row.get("_出航资格", ""),
            "接续窗口": row.get("_接续窗口", ""),
            "失效原因": row.get("失效原因", ""),
            "延迟原因": row.get("延迟原因", ""),
            "原预约状态": row.get("窗口落定状态", ""),
        }

    # ── 旧有联动 ─────────────────────────────────────────────

    def _on_status_change(self, entry_id: int, action: str, target: str) -> None:
        if target == "执行中":
            entry = store.find(self.MODULE, entry_id)
            if entry:
                voyage = entry.get("航次编号", "")
                for r in store.rows("cooperation_unit"):
                    if r.get("status") == "待确认" and voyage in r.get("协作内容", ""):
                        r["status"] = "已确认"
                        r["pending"] = False


class _NoEntry:
    """``_slot_taken`` 的探针用空对象，不参与自身排除。"""

    def get(self, *_args, **_kwargs):
        return None
