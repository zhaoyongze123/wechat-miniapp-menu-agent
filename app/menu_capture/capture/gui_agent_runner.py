"""GUI Agent 导航编排子域：单店/批量试跑与正式全自动导航交接流程。

从 `uipath_runner.py` 剥离（治理 Phase 3），通过 `GuiAgentRunnerMixin` 组合到 `UiPathRunner`。
动态符号（`run_navigation`、`trial_model_from_env`、`_HANDOFF_SETTLE_SECONDS` 等）经由
`uipath_runner` 模块解析，保证既有单测 monkeypatch 100% 兼容。
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

from PIL import Image

from menu_capture.agent.ui_tars_trial import GUI_PLUS_MODEL, TrialModel, TrialProtocolError
from menu_capture.capture.capture_results import waiting_for_materials
from menu_capture.capture.circuit_breaker import ConsecutiveFailureBreaker
from menu_capture.capture.runner_paths import _inside
from menu_capture.capture.uipath_errors import (
    NeedsReview,
    QrEntryUnavailable,
    RobotCommandError,
    RobotProtocolError,
    RobotTimeout,
    RunnerPaused,
    RunnerTerminated,
)
from menu_capture.core.config import atomic_json
from menu_capture.vision.model import Region


def _ur():
    return sys.modules["menu_capture.capture.uipath_runner"]


class GuiAgentRunnerMixin:
    """GUI Agent 单店/批量导航编排混入类。"""

    def _registered_trial_source(self, task_id: str) -> str:
        if waiting_for_materials(self.store.get(task_id) or {}):
            return ""
        if self.assignment_source is not None:
            return self.assignment_source(task_id)
        task = self.store.get(task_id) or {}
        raw = str(task.get("source_path") or "").strip()
        if not raw:
            return ""
        source = Path(raw).expanduser().resolve()
        if not source.is_file():
            return ""
        snapshot = source.parent.parent
        data_root = self.store.path.parent
        published = (data_root / "materials/published").resolve()
        if snapshot.parent == published and self.store.material_binding(str(snapshot)):
            return str(snapshot)
        # 共享后台与本机同机时，任务直接引用 D 盘发布快照，不再下载到 shared-inputs。
        # 快照标记由发布流程生成：按快照 ID 与门店名确认登记，再用实际文件 hash 对齐任务。
        marker = snapshot / ".materials-snapshot.json"
        if marker.is_file():
            try:
                manifest = json.loads(marker.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                manifest = {}
            registered = any(entry.get("source_name") == task.get("source_name")
                             for entry in manifest.get("stores") or [])
            if manifest.get("snapshot_id") == snapshot.name and registered:
                try:
                    digest = hashlib.sha256(source.read_bytes()).hexdigest()
                except OSError:
                    digest = ""
                if digest and digest == task.get("source_hash"):
                    return str(snapshot)
        # 双机模式下 Hub 把已发布素材下发并下载到本机 shared-inputs/<分配 ID>/source/，
        # 这是登记素材的离线副本；联网校验不可靠时允许直接用它作为采集来源。
        shared_inputs = (data_root / "shared-inputs").resolve()
        if _inside(source, shared_inputs):
            return str(source.parent.parent)
        return ""


    def _ui_tars_trial_worker(self, task: dict, settings, profile: dict, output_dir: Path,
                             model: TrialModel, batch_sources: dict[str, str] | None = None) -> None:
        """一轮采集复用同一个执行器，按门店提交后推进队列。"""
        summary = None
        summary_path = output_dir / "batch-result.json"
        try:
            if not batch_sources:
                self._run_ui_tars_trial_case(task, settings, profile, output_dir, model)
                return
            summary = {"run_id": self.run_id, "status": "running", "results": [],
                       "unstarted_task_ids": list(batch_sources)}
            atomic_json(summary_path, summary)
            self._trace_attempt = self.run_directory.name
            with self._trace("uipath_startup"):
                self._await_cli_startup()
            # 批次版面先校准一次，后面各店复用同一窗口尺寸与几何。
            with self._trace("wechat_batch_frame"):
                self._prepare_batch_wechat_frame(profile)
            breaker = ConsecutiveFailureBreaker()
            for index, (task_id, source) in enumerate(batch_sources.items()):
                self._guard()
                if self._pause_at_boundary:
                    summary.update(status="paused", reason="已请求暂停；在下一家开始前停止")
                    break
                if self.assignment_source is not None and self._registered_trial_source(task_id) != source:
                    summary.update(status="paused", reason="下一家门店的分配已收回或已变更；请结束本轮并刷新门店")
                    break
                task = self.store.get(task_id)
                case_dir = output_dir / task_id
                case_dir.mkdir(mode=0o700)
                case_settings = settings.model_copy(update={"input_dir": source})
                report = self._run_ui_tars_trial_case(task, case_settings, dict(profile), case_dir, model, automatic=True)
                if _ur().sys.platform == "win32" and report.get("runtime_code") == "model_unavailable":
                    # 模型断线属于批次暂停，门店保持原状态，恢复或切换模式后接着处理。
                    summary.update(status="paused", reason="云模型暂不可用；已保留当前门店，可重试或改用半自动",
                                   pause_reason="model_unavailable")
                    break
                # 试验批次与正式批次共用同一份事实源：先落库/发布，再判断能否继续下一家。
                persisted = self._persist_trial_case(task, case_dir, report, case_settings)
                summary["unstarted_task_ids"].pop(0)
                summary["results"].append(report | {"result_file": f"{task_id}/navigation-result.json",
                                                    "persisted": persisted})
                total = len(batch_sources)
                remaining = list(batch_sources)[index + 1:]
                self._capture_run_progress(index + 1, total, remaining[0] if remaining else "")
                self._guard()
                nav_info = report.get("navigation") or {}
                nav_reason = str(nav_info.get("reason") or report.get("runtime_error") or "")
                if breaker.record(
                    succeeded=persisted == "captured",
                    failure_code=str(report.get("runtime_code") or ""),
                    failure_reason=nav_reason,
                    business_rejected=persisted in {"rejected", "unqualified"} or nav_info.get("outcome") == "unqualified",
                    task_id=task["id"],
                ):
                    reason = breaker.trip_message()
                    self.store.event(reason, "warning", task["id"])
                    self._emit_alert(
                        "batch_circuit_breaker_tripped",
                        "批量采集已触发熔断暂停",
                        reason,
                        dedupe_key=f"circuit_breaker:{self.run_id or 'batch'}:{breaker.trip_kind or 'env'}",
                    )
                    summary.update(status="paused", reason=reason,
                                   pause_reason=breaker.trip_kind or "wechat_input_env_circuit_breaker")
                    break
                if report["wechat_return"]["status"] != "ready":
                    block_reason = report["wechat_return"]["reason"]
                    event_type = "wechat_logged_out" if "登录" in block_reason else "wechat_window_unavailable"
                    self._emit_alert(
                        event_type,
                        "批量采集阻塞暂停（需人工介入）",
                        block_reason,
                        dedupe_key=f"blocked:{self.run_id or 'batch'}:{event_type}",
                    )
                    summary.update(status="blocked", reason=block_reason)
                    break
                atomic_json(summary_path, summary)
            if summary["status"] == "running":
                summary["status"] = "completed"
        except RunnerTerminated:
            if summary is not None:
                summary.update(status="terminated", reason="已终止试验")
        except Exception as exc:
            if summary is not None:
                summary.update(status="blocked", reason=f"试验执行中断（{type(exc).__name__}）：{str(exc)[:300]}")
        finally:
            try:
                if summary is not None:
                    atomic_json(summary_path, summary)
            finally:
                try:
                    self._finish_capture_run(summary or {})
                finally:
                    try:
                        self.transport.request_stop()
                    finally:
                        try:
                            self._reap_cli()
                        finally:
                            self._ui_tars_trial_active = False
                            self.current_task = None
                            self._deadline = 0
                            self._capture_mode = ""
                            self._pause_at_boundary = False


    def _run_ui_tars_trial_case(self, task: dict, settings, profile: dict, output_dir: Path,
                                model: TrialModel, *, automatic: bool = False) -> dict:
        self._trace_attempt = self.run_directory.name
        # 单店接管也要按任务自己的快照归属；跨批次重跑时当前 input_dir 可能是别的批次。
        snapshot = Path(task["source_path"]).expanduser().resolve().parent.parent
        binding = self.store.material_binding(str(snapshot)) or self.store.material_binding(settings.input_dir) or {}
        self._trace_material = {"material_version_id": binding.get("id", ""),
                                "material_batch_id": binding.get("batch_id", ""),
                                "material_version": binding.get("version", ""),
                                "material_snapshot": binding.get("snapshot_id", "")}
        self._set_stage(task, "ui_tars_connecting", "准备 GUI Agent 试验")
        return self._run_gui_agent_case(task, settings, profile, output_dir, model,
                                        automatic=automatic, capture_dir=output_dir, trial=True)


    def _persist_trial_case(self, task: dict, case_dir: Path, report: dict, settings) -> str:
        """试验批次也走正式批次的落库口径：发布截图并更新任务状态。

        原实现只写 batch-result.json，导致采到的截图不进产物目录、状态停留在上一轮。
        返回本轮落库类别，便于 batch-result.json 复盘。
        """
        nav = report.get("navigation") or {}
        capture = report.get("capture") or {}
        frame = str(nav.get("frame") or "")
        evidence = frame if not frame or Path(frame).is_absolute() else str(case_dir / frame)
        binding = self.store.material_binding(
            str(Path(task["source_path"]).expanduser().resolve().parent.parent)) or {}
        pages = sorted(case_dir.glob("page-*.png"), key=lambda path: int(path.stem.split("-")[1]))
        if capture.get("status") == "staged" and pages:
            staging = self._staging_dir(settings.output_dir, task, "trial-" + uuid.uuid4().hex[:8])
            staging.mkdir(parents=True, exist_ok=False, mode=0o700)
            try:
                for page in pages:
                    shutil.copy2(page, staging / page.name)
                warning = (report.get("wechat_return") or {}).get("status") not in {"", "ready", None}
                base_message = ("已保存菜单截图；窗口清理未确认，不影响本店结果" if warning
                                else "已保存菜单截图；覆盖完整性待复核")
                agent_reason = str(report.get("agent_reason") or nav.get("reason") or "").strip()
                message = (f"{base_message}｜{agent_reason}"[:500] if agent_reason else base_message)
                self._publish_store_output(settings.output_dir, task, staging,
                                           batch_id=binding.get("batch_id", ""), message=message)
                return "captured"
            finally:
                if staging.exists():
                    shutil.rmtree(staging, ignore_errors=True)
        if nav.get("outcome") == "unqualified":
            code = report.get("rejection_code") or "agent_unqualified"
            message = (report.get("agent_reason") or "Agent 判定不合格")[:500]
            self._persist_task_result(task, case_dir, "needs_review", code, message, code,
                                      evidence=evidence)
            return "unqualified"
        runtime_ok = report.get("runtime_status") == "ok"
        code = report.get("runtime_code") or ("agent_needs_review" if runtime_ok else "agent_runtime")
        message = (report.get("runtime_error") or nav.get("reason") or report.get("agent_reason")
                   or "结果待人工检查")[:500]
        self._persist_task_result(task, case_dir, "needs_review", "needs_review", message, code,
                                  evidence=evidence)
        return "needs_review"


    def _run_gui_agent_case(self, task: dict, settings, profile: dict, output_dir: Path,
                            model: TrialModel, *, automatic: bool, capture_dir: Path, trial: bool = False) -> dict:
        """正式任务与试验共用窗口准备、Agent 工具和菜单截图交接。"""
        self._trace_step = None
        self._trace_click = {}
        # click_guarded 影子模式需要“模型当前帧”和本次任务的输出目录。
        self._guard_frame = None
        self._guard_dir = None
        self._debug_frame_refs.clear()
        active = None
        safe_to_reset = True
        report = {
            "task_id": task["id"], "run_id": self.run_id, "source_name": task["source_name"],
            "model": GUI_PLUS_MODEL,
            "navigation": {"outcome": "needs_review", "reason": "导航未完成", "source": "runtime"},
            "capture": {"status": "not_started", "pages": []},
            # Agent 的业务终态与技术执行结果分开记录，避免把协议/窗口/截图故障当成门店判断。
            "agent_outcome": "", "agent_reason": "",
            "runtime_status": "pending", "runtime_code": "", "runtime_error": "",
            "capture_status": "not_started",
            "metrics": {},
        }
        started_at = time.monotonic()
        self._ipc_commands = 0
        # GUI Agent 伴随提取的门店名称：启动时恢复本轮已确认值，后续跨会话沿用；
        # 按轮次 + 任务独立落库，模型显式撤销时写入空值，失败路径同样保留。
        def note_observed_error(exc: Exception) -> None:
            """附带信息异常只在报告里留痕，不改写导航与采集结论。"""
            report["observed_store_name_error"] = f"{type(exc).__name__}: {str(exc)[:200]}"

        observed_name, observed_frame = "", ""
        if self.run_id:
            try:
                restored = self.store.observed_store_name_record(self.run_id, task["id"])
                observed_name = str(restored.get("store_name") or "")
                observed_frame = str(restored.get("frame") or "")
            except Exception as exc:  # noqa: BLE001 - 附带信息读取失败不得阻断采集主任务
                note_observed_error(exc)
        report["observed_store_name"] = observed_name
        if observed_frame:
            report["observed_store_name_frame"] = observed_frame
        observed_frames: dict[str, str] = {}

        def record_observed(name: str, frame_id: str) -> None:
            nonlocal observed_name
            observed_name = name
            # 名称与证据帧引用必须成对：当前帧缺失时清空帧引用，避免沿用上一帧造成错配。
            frame_path = observed_frames.get(str(frame_id or ""), "")
            report["observed_store_name"] = name
            if frame_path:
                report["observed_store_name_frame"] = frame_path
            else:
                report.pop("observed_store_name_frame", None)
            if not self.run_id:
                return
            try:
                self.store.record_observed_store_name(
                    self.run_id, task["id"], name,
                    frame_id=str(frame_id or "") if frame_path else "", frame=frame_path)
            except Exception as exc:  # noqa: BLE001 - 附带信息写库失败不得改写导航结论
                note_observed_error(exc)

        navigation_started = capture_started = None
        timing = report["timing_ms"] = {}
        last_frame = None
        raw_decision = None
        agent_terminal = None
        trace_path = output_dir / "agent-calls.jsonl"
        host_log = output_dir / "agent-host.jsonl"

        def host_trace(kind: str, **fields) -> None:
            """记录宿主侧看到的截图、动作与窗口变化；写失败不影响导航。"""
            try:
                with host_log.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps({
                        "kind": kind,
                        "at": datetime.now().astimezone().isoformat(timespec="milliseconds"),
                        **fields,
                    }, ensure_ascii=False) + "\n")
            except OSError:
                pass

        try:
            report["material"] = self._trace_material.copy()
            self._guard()
            source_root = settings.input_dir
            if not source_root and trial:
                # 试验批次没有本机输入目录，来源就是任务引用快照里的二维码文件。
                source_root = str(Path(task["source_path"]).expanduser().resolve().parent.parent)
            self._validate_source(task, source_root, trial_source=trial)
            if trial and not automatic:
                with self._trace("uipath_startup"):
                    self._await_cli_startup()
            self._deadline = time.monotonic() + settings.capture.max_task_seconds
            if automatic:
                self._startup_timing = timing
                self._open_source_automatic(task, profile, output_dir, settings.capture.settle_seconds)
                selector = profile["miniapp_selector"]
            else:
                # 宿主只负责发现窗口；多个候选时先接管一个，由 Agent 用
                # list_windows / switch_window 自行判断该操作哪个页面。
                candidates = self._miniapp_candidates(self._send({"action": "discover"}).get("windows"))
                if not candidates:
                    raise NeedsReview("未发现可操作的小程序窗口")
                selector = candidates[0]["selector"]
                host_trace("window_discovery", count=len(candidates),
                           titles=[item["title"] for item in candidates], selected=candidates[0]["title"])
            # 窗口准备与导航分离：先归位并截图校准尺寸，再启动 Agent 决策。
            active = {"selector": selector, "title": ""}
            self._set_stage(task, "ui_tars_navigation", "GUI Agent 正在进入菜单")
            evidence_dir = output_dir / "evidence"
            evidence_dir.mkdir(mode=0o700, exist_ok=True)
            self._prepare_trial_window(selector, evidence_dir, host_trace)

            # 退回重试时给证据文件加前缀，保证第一轮截图仍可复盘。
            round_tag = [""]

            def observe(sequence):
                nonlocal last_frame
                self._trace_step = sequence
                path = evidence_dir / f"ui-tars-{round_tag[0]}{sequence:03}.png"
                # 每次观察使用当前窗口实测截图，后续动作与这一帧绑定。
                command = {"action": "screenshot", "selector": active["selector"], "path": str(path)}
                if sequence == 1 and automatic and profile.get("_startup_window_id"):
                    command["expected_window_id"] = profile["_startup_window_id"]
                last_frame = self._send(command)
                self._guard_frame = last_frame
                self._guard_dir = output_dir
                # 证据帧引用属于附带信息：路径不在输出目录内或字段缺失时留空，不阻断截图后的导航。
                try:
                    relative = str(Path(last_frame["path"]).relative_to(output_dir))
                except (KeyError, TypeError, ValueError):
                    relative = ""
                host_trace("frame", sequence=sequence, frame_id=str(sequence),
                           path=relative,
                           width=last_frame.get("width"), height=last_frame.get("height"),
                           window_width=last_frame.get("window_width"),
                           window_height=last_frame.get("window_height"),
                           selector=active["selector"])
                if sequence == 1 and relative:
                    report["initial_frame"] = relative
                # 帧号 → 证据相对路径：门店名称到达时据此保存可追溯的帧引用。
                if relative:
                    observed_frames[str(sequence)] = relative
                return last_frame

            def execute(command, frame_id):
                return self._execute_trial_action(active, command, frame_id, host_trace)

            feedback = ""
            agent_rounds = 0

            def navigate(message: str = "") -> tuple[dict, dict | None]:
                """跑一轮 Agent 导航；message 只在宿主把结果退回重试时携带。"""
                nonlocal last_frame, navigation_started, raw_decision, agent_terminal
                # 每个新会话的帧号都从 1 重新计数；清空上一会话的帧映射，避免旧帧引用被新名称误用。
                # 已持久化的名称与证据文件不受影响，跨会话仍按轮次 + 任务恢复。
                observed_frames.clear()
                navigation_started = time.monotonic()
                timing["startup"] = round((navigation_started - started_at) * 1000)
                with self._trace("ui_tars_navigation", model=GUI_PLUS_MODEL) as trace:
                    outcome, current = _ur().run_navigation(
                        model, task["source_name"], settings.people_count, settings.capture.max_agent_steps,
                        observe=observe, execute=execute, check_stop=self._guard,
                        log_path=output_dir / "adapter.log",
                        trace_path=trace_path,
                        trace_meta={"run_id": self.run_id, "task_id": task["id"],
                                    "batch": self._trace_material.get("material_batch_id", "")},
                        feedback=message,
                        observed_name=observed_name,
                        on_observation=record_observed,
                    )
                    timing["navigation"] = round((time.monotonic() - navigation_started) * 1000)
                    for field in ("reason",):
                        if field in outcome:
                            outcome[field] = outcome[field].replace(model.api_key, "[已隐藏]")
                    if isinstance(outcome.get("diagnostic"), dict):
                        for field in ("code", "raw", "detail"):
                            value = outcome["diagnostic"].get(field)
                            if isinstance(value, str):
                                outcome["diagnostic"][field] = value.replace(model.api_key, "[已隐藏]")
                    # 先留存 Agent 自己的判断：交接校验失败时仍能复盘原始决策，业务终态始终由 Agent 决定。
                    raw_decision = {"outcome": outcome["outcome"], "reason": outcome["reason"]}
                    # source=runtime 表示 Agent 没有作出有效业务终态；只有 Agent 自己给出的终态才写入顶层字段。
                    agent_terminal = raw_decision if outcome.get("source") != "runtime" else None
                    if agent_terminal:
                        report["agent_outcome"] = agent_terminal["outcome"]
                        report["agent_reason"] = agent_terminal["reason"]
                    if isinstance(outcome.get("metrics"), dict):
                        report["metrics"] = outcome["metrics"]
                    if outcome["outcome"] == "success":
                        # 菜单页在 Agent 判定成功后仍可能处于加载/轮播动画中：等一个稳定期后重拍，
                        # 用最新画面作为交接帧；尺寸/窗口校验仍然照做，不能拿旧帧通过校验。
                        time.sleep(_ur()._HANDOFF_SETTLE_SECONDS)
                        self._guard()
                        settled = self._screenshot(output_dir, active["selector"], "handoff-settle.png")
                        if settled.get("path"):
                            current = settled
                            last_frame = settled
                            host_trace("handoff_settle", frame_id="settle",
                                       path=str(Path(settled["path"]).relative_to(output_dir)),
                                       width=settled.get("width"), height=settled.get("height"))
                        # 校验必须发生在写入 navigation 之前：窗口/截图/区域不一致时整条结果降级为待检查。
                        self._validate_trial_handoff(outcome, current, active["selector"])
                    report["navigation"] = outcome
                    if outcome.get("source") == "runtime":
                        report["runtime_status"] = "failed"
                        report["runtime_code"] = str((outcome.get("diagnostic") or {}).get("code") or "runtime")
                        report["runtime_error"] = outcome["reason"]
                    else:
                        report["runtime_status"] = "ok"
                    if current:
                        report["navigation"]["frame"] = str(Path(current["path"]).relative_to(output_dir))
                        trace["frame_evidence"] = self._debug_frame_ref(Path(current["path"]))
                    if active["title"]:
                        report["navigation"]["window"] = active["title"]
                    trace["outcome"] = outcome["outcome"]
                    if outcome.get("diagnostic"):
                        trace["diagnostic"] = outcome["diagnostic"]
                return outcome, current

            while True:
                decision, frame = navigate(feedback)
                if decision["outcome"] != "success":
                    break
                self._set_stage(task, "capturing", "正在滚动截图；完整覆盖率留待复核")
                capture_started = time.monotonic()
                (capture_dir / "evidence").mkdir(mode=0o700, exist_ok=True)
                pages = self._capture_menu(active["selector"], frame, Region(**decision["menu_region"]),
                                           settings, profile, capture_dir)
                # 语义门只回答“成功是否成立”：首屏必须能读到菜品与价格锚点；加载中先给一次重拍机会。
                gate = self._menu_gate(capture_dir / pages[0], str(task["source_name"]))
                if not gate["passed"] and gate.get("loading"):
                    time.sleep(_ur()._MENU_GATE_RETRY_SECONDS)
                    self._guard()
                    retry = self._screenshot(capture_dir, active["selector"], "menu-gate-retry.png")
                    if retry.get("path"):
                        with Image.open(retry["path"]) as image_file:
                            image_file.save(capture_dir / pages[0])
                        gate = self._menu_gate(capture_dir / pages[0], str(task["source_name"]))
                with self._trace("menu_gate") as gate_trace:
                    gate_trace.update(gate)
                if not gate["passed"]:
                    detail = (gate.get("loading") or gate.get("reason")
                              or "首屏没有可识别的菜品与价格锚点")
                    raise NeedsReview(
                        f"菜单语义门未通过：{detail}；疑似空白/加载中页面，已保留截图转人工复核", "menu_gate")
                # 正常菜单滚动一次就会产生第二屏；只有 1–2 张多半是停在前置页（欢迎页/人数选择）的假成功。
                if len(pages) > 2:
                    report["capture"] = {"status": "staged", "pages": pages}
                    break
                # 只拍到 1 张说明这一页再滚也没有画面变化，即根本不可滚动，不是菜品菜单。
                # 不直接转人工：把“页面不可滚动”这一确定事实退回 Agent，让它继续找入口。
                if len(pages) == 1 and agent_rounds < _ur()._MAX_AGENT_RETURNS:
                    agent_rounds += 1
                    report.setdefault("navigation_retries", []).append({
                        "round": agent_rounds, "code": "menu_not_scrollable", "pages": len(pages),
                        "agent_outcome": (raw_decision or {}).get("outcome", ""),
                        "agent_reason": (raw_decision or {}).get("reason", ""),
                    })
                    feedback = ("当前页面滚动后画面完全没有变化，说明它不可滚动、不是菜品菜单。"
                                "如果是人数选择页，先选中人数再点“开始点餐/去点餐”；"
                                "如果还停在欢迎页、广告页或门店首页，换其他入口进入菜单。")
                    # 第二轮证据另起前缀，避免覆盖第一轮的截图与帧号追踪。
                    round_tag[0] = "retry-"
                    continue
                raise NeedsReview(
                    f"滚动截图只得到 {len(pages)} 张，疑似尚未进入可滚动的菜品菜单；已转人工复核",
                    "menu_too_few_pages")
        except QrEntryUnavailable as exc:
            reason = str(exc)
            report["agent_outcome"] = "unqualified"
            report["agent_reason"] = reason
            report["rejection_code"] = exc.code
            report["navigation"] = {"outcome": "unqualified", "reason": reason, "source": "wechat_preview"}
            if last_frame:
                # 二维码入口缺失同样是基于当前画面下的结论，保留这一帧供人工复核。
                try:
                    report["navigation"]["frame"] = str(Path(last_frame["path"]).relative_to(output_dir))
                except ValueError:
                    report["navigation"]["frame"] = str(last_frame["path"])
            report["runtime_status"] = "ok"
        except (TrialProtocolError, NeedsReview, RunnerTerminated, RunnerPaused, RobotProtocolError,
                RobotCommandError, RobotTimeout) as exc:
            safe_to_reset = not isinstance(exc, (RobotTimeout, RunnerTerminated, RunnerPaused))
            reason = str(exc).replace(model.api_key, "[已隐藏]")[:500]
            report["runtime_status"] = "failed"
            report["runtime_error"] = reason
            if report["navigation"]["outcome"] == "success":
                report["capture"] = {"status": "needs_review", "reason": reason,
                                     "pages": sorted(path.name for path in capture_dir.glob("page-*.png"))}
                report["runtime_code"] = "capture"
            else:
                report["navigation"] = {"outcome": "needs_review", "reason": reason, "source": "runtime"}
                if agent_terminal:
                    # 交接校验/运行异常造成的降级仍保留 Agent 自己的判断，便于复盘。
                    report["navigation"].update(agent_outcome=agent_terminal["outcome"],
                                                agent_reason=agent_terminal["reason"])
                if last_frame:
                    report["navigation"]["frame"] = str(Path(last_frame["path"]).relative_to(output_dir))
                report["runtime_code"] = report["runtime_code"] or getattr(exc, "code", "") or "runtime"
            if not trial:
                raise
        except Exception as exc:
            result = report["capture"] if report["navigation"]["outcome"] == "success" else report["navigation"]
            result.update(reason=f"运行失败（{type(exc).__name__}）")
            if result is report["capture"]:
                result.update(status="needs_review", pages=sorted(path.name for path in capture_dir.glob("page-*.png")))
                report["runtime_code"] = "capture"
            else:
                report["runtime_code"] = report["runtime_code"] or "runtime"
            report["runtime_status"] = "failed"
            report["runtime_error"] = str(result.get("reason") or "")
            if not trial:
                raise
        finally:
            end = time.monotonic()
            if navigation_started is not None:
                timing.setdefault("navigation", round((end - navigation_started) * 1000))
            if capture_started is not None:
                timing["capture"] = round((end - capture_started) * 1000)
            if automatic and active:
                # Agent 切换过窗口时，批次收尾从最后接管的窗口退出。
                profile["miniapp_selector"] = active["selector"]
            if automatic and trial:
                self._deadline = time.monotonic() + 60
                try:
                    if not safe_to_reset:
                        raise NeedsReview("UiPath 操作未确认结束，未执行桌面清理")
                    self._guard()
                    self._return_to_wechat(profile, output_dir, settings.capture.settle_seconds)
                    report["wechat_return"] = {"status": "ready"}
                except Exception as exc:
                    report["wechat_return"] = {
                        "status": "blocked",
                        "reason": f"未确认安全返回文件传输助手（{type(exc).__name__}）",
                    }
            if trial:
                self._deadline = 0
            report["capture_status"] = str(report["capture"].get("status") or "not_started")
            timing["total"] = round((time.monotonic() - started_at) * 1000)
            trace_files = {name: path.name for name, path in
                           (("model_calls", trace_path), ("host_log", host_log)) if path.is_file()}
            if trace_files:
                report["trace"] = trace_files
            try:
                recorded = self._record_agent_usage(trace_path, task, model)
                if recorded:
                    report["usage"] = recorded
            except Exception as exc:
                # 用量入库失败不能改写导航与采集结论，但必须在报告里可见。
                report["usage_error"] = f"{type(exc).__name__}: {str(exc)[:300]}".replace(model.api_key, "[已隐藏]")
            try:
                atomic_json(output_dir / "navigation-result.json", report)
            except OSError:
                if trial:
                    raise
                self.store.event("无法保存 GUI Agent 导航报告", "error", task["id"])
        return report

