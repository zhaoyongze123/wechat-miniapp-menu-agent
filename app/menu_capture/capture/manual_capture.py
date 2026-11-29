"""半自动人工采集子域：人工控制面板状态、AI 门店名称识别、批次执行与结果落库。

从 `uipath_runner.py` 剥离（治理 Phase 3），通过 `ManualCaptureMixin` 组合到 `UiPathRunner`，
保持全部外部接口与单测行为零变更，降低核心执行器单文件复杂度。
"""
from __future__ import annotations

import os
import shutil
import time
import uuid
from datetime import datetime
from pathlib import Path

from menu_capture.agent.ui_tars_trial import TrialModel, TrialProtocolError
from menu_capture.capture.circuit_breaker import ConsecutiveFailureBreaker
from menu_capture.capture.uipath_errors import (
    NeedsReview,
    RobotCommandError,
    RobotProtocolError,
    RobotTimeout,
    RunnerTerminated,
)
from menu_capture.core.config import atomic_json
from menu_capture.vision.model import Region


class ManualCaptureMixin:
    """半自动人工采集流程混入类。"""

    def manual_state(self) -> dict | None:
        """半自动人工面板状态；等待人工与处理中都返回，供刷新后恢复界面。"""
        with self._manual_cond:
            if not self._manual_state:
                return None
            state = dict(self._manual_state)
        state["reason"] = self._manual_reason
        state["last_result"] = self._manual_last_result
        if "observed_store_name" not in state and state.get("run_id") and state.get("task_id"):
            state["observed_store_name"] = self.store.observed_store_name(state["run_id"], state["task_id"])
        return state


    def manual_set_store_name(self, store_name: str, *, expected: dict | None = None) -> dict:
        """保存半自动采集时人工输入或微调的实际门店名称；不影响原有采集流程。"""
        cleaned = " ".join("".join(ch for ch in str(store_name or "") if ch.isprintable()).split())[:40]
        with self._manual_cond:
            state = self._manual_state or {}
            if expected is not None and any(expected.get(key) != state.get(key)
                                            for key in ("run_id", "task_id", "wait_id")):
                raise ValueError("当前门店已经切换，请重新确认后操作")
            if not state.get("task_id") or not state.get("run_id"):
                raise ValueError("当前没有运行中的半自动门店")
            run_id = str(state["run_id"])
            task_id = str(state["task_id"])
            self.store.record_observed_store_name(run_id, task_id, cleaned)
            self._manual_name_version += 1
            self._manual_state = {**state, "observed_store_name": cleaned}
            self._manual_cond.notify_all()
        return {"ok": True, "task_id": task_id, "observed_store_name": cleaned}


    def manual_recognize_store_name(self, *, expected: dict | None = None, recognizer=None) -> dict:
        """半自动独立辅助：对当前小程序窗口拍一帧轻量截图并调用视觉模型识别门店名称。

        模型请求在锁外执行，不阻塞人工截图或标记不合格；若识别期间已切店或人工已修改名称，则安全丢弃结果防止覆盖或串店。
        """
        with self._manual_cond:
            state = dict(self._manual_state or {})
            if expected is not None and any(expected.get(key) != state.get(key)
                                            for key in ("run_id", "task_id", "wait_id")):
                raise ValueError("当前门店已经切换，请重新确认后操作")
            if not state.get("waiting") or not state.get("task_id") or not state.get("run_id"):
                raise ValueError("当前没有等待人工操作的门店")
            selector = self._manual_selector
            output_dir = self._manual_output_dir
            run_id = str(state["run_id"])
            task_id = str(state["task_id"])
            wait_id = str(state.get("wait_id") or "")
            name_version = self._manual_name_version
        if not selector or output_dir is None:
            raise ValueError("当前小程序窗口尚未就绪，暂无法执行 AI 识别")

        frame_name = f"manual-store-name-{uuid.uuid4().hex[:6]}.png"
        with self._manual_screenshot_lock:
            frame = self._screenshot(output_dir, selector, frame_name)
        frame_path = str(frame.get("path") or "")
        if not frame_path or not Path(frame_path).is_file():
            raise ValueError("未能捕获当前小程序画面，请稍后重试")

        if recognizer is None:
            from menu_capture.vision.store_name_recognizer import recognize_with_factory

            result = recognize_with_factory(self.configs, frame_path)
        else:
            result = recognizer(frame_path)

        recognized = str(result.get("store_name") or "").strip()[:40]
        reason = str(result.get("reason") or "").strip()

        with self._manual_cond:
            current = self._manual_state or {}
            still_same = (
                current.get("run_id") == run_id
                and current.get("task_id") == task_id
                and current.get("wait_id") == wait_id
            )
            if not still_same:
                return {
                    "ok": True, "task_id": task_id, "observed_store_name": "",
                    "reason": "识别完成时门店已切换，结果已忽略", "stale": True,
                }
            current_name = str(current.get("observed_store_name") or "")
            if self._manual_name_version != name_version:
                return {
                    "ok": True, "task_id": task_id, "observed_store_name": current_name,
                    "recognized_name": recognized,
                    "reason": "识别期间已手动修改名称，已保留手动结果", "stale": True,
                }
            if recognized:
                self.store.record_observed_store_name(
                    run_id, task_id, recognized, frame_id=frame_name, frame=frame_path,
                )
                self._manual_name_version += 1
                self._manual_state = {**current, "observed_store_name": recognized}
                self._manual_cond.notify_all()
            current_name = str((self._manual_state or {}).get("observed_store_name") or "")
        return {
            "ok": True,
            "task_id": task_id,
            "observed_store_name": recognized or current_name,
            "recognized_name": recognized,
            "reason": reason,
            "stale": False,
        }


    def manual_action(self, kind: str, reason: str = "", detail: str = "", *,
                      expected: dict | None = None) -> dict:
        """接收人工决定；同一门店只接受第一次，重复或过期页面请求直接拒绝。"""
        if kind not in {"capture", "reject", "skip"}:
            raise ValueError("人工操作类型无效")
        from menu_capture.materials.materials import REJECTION_REASONS

        with self._manual_cond:
            state = self._manual_state or {}
            if expected is not None and any(expected.get(key) != state.get(key)
                                            for key in ("run_id", "task_id", "wait_id")):
                raise ValueError("当前门店已经切换，请重新确认后操作")
            if not state.get("waiting") or not state.get("task_id"):
                raise ValueError("当前没有等待人工操作的门店")
            if state.get("decision"):
                raise ValueError("本店已处理，等待下一家")
            if kind == "reject":
                reason = (reason or self._manual_reason).strip()
                if reason not in REJECTION_REASONS:
                    raise ValueError("请选择有效的不合格原因")
                if reason == "other" and not str(detail).strip():
                    raise ValueError("选择其他原因时请填写备注")
            state["decision"] = kind
            self._manual_state = state
            self._manual_action = {"type": kind, "task_id": state["task_id"],
                                   "reason": reason, "detail": str(detail or "").strip()[:200]}
            self._manual_cond.notify_all()
        return {"ok": True, "task_id": state["task_id"], "action": kind}


    def set_manual_reason(self, reason: str) -> str:
        """保存当前不合格原因，供前台 F9 快捷键复用。"""
        from menu_capture.materials.materials import REJECTION_REASONS

        if reason not in REJECTION_REASONS:
            raise ValueError("不合格原因无效")
        self._manual_reason = reason
        return reason


    def _manual_hotkey(self, kind: str) -> None:
        try:
            self.manual_action(kind)
        except Exception:
            # 快捷键只在等待人工时生效；其余时段的按键直接忽略。
            return


    def _manual_region(self, frame: dict) -> Region:
        """半自动截图的滚动区域：取小程序窗口内容区，避开标题栏与底部安全边。"""
        width = float(frame["width"])
        height = float(frame["height"])
        return Region(x=0.0, y=height * 0.06, width=width, height=height * 0.88)


    def _set_manual_state(self, task: dict, index: int, total: int, stage: str, *, waiting: bool) -> None:
        store = getattr(self, "store", None)
        observed = store.observed_store_name(self.run_id or "", task["id"]) if (store is not None and self.run_id) else ""
        with self._manual_cond:
            previous = (self._manual_state or {}).get("task_id")
            if previous != task["id"]:
                self._manual_action = None
            self._manual_state = {
                "task_id": task["id"], "store_name": task["source_name"],
                "run_id": self.run_id or "", "wait_id": uuid.uuid4().hex if waiting else "",
                "index": index + 1, "total": total, "stage": stage,
                "waiting": waiting, "decision": "",
                "observed_store_name": observed,
            }
            if not waiting:
                self._manual_selector = ""
                self._manual_output_dir = None
            self._manual_cond.notify_all()


    def _wait_manual_action(self, task: dict) -> dict:
        with self._manual_cond:
            while True:
                if self.stop_event.is_set():
                    raise RunnerTerminated("用户已终止半自动采集")
                action = self._manual_action
                if action and action.get("task_id") == task["id"]:
                    self._manual_action = None
                    return action
                self._manual_cond.wait(0.5)


    def _manual_batch_worker(self, task: dict, settings, profile: dict, output_dir: Path,
                             model: TrialModel | None, batch_sources: dict[str, str] | None = None) -> None:
        """半自动人工：系统负责扫码、开小程序、调窗口；人工决定何时截图或判不合格。

        与全自动共用扫码、窗口校准、滚动截图与跨店收尾；区别只在进入菜单后等待人工。
        """
        summary = {"run_id": self.run_id, "status": "running", "capture_mode": "manual",
                   "results": [], "unstarted_task_ids": list(batch_sources or {})}
        summary_path = output_dir / "batch-result.json"
        atomic_json(summary_path, summary)
        hotkeys = None
        try:
            self._trace_attempt = self.run_directory.name
            with self._trace("uipath_startup"):
                self._await_cli_startup()
            # 与全自动一致：批次版面先校准一次，后面各店复用同一窗口尺寸。
            with self._trace("wechat_batch_frame"):
                self._prepare_batch_wechat_frame(profile)
            from menu_capture.annotation.manual_hotkeys import ManualHotkeys

            hotkeys = ManualHotkeys(
                on_capture=lambda: self._manual_hotkey("capture"),
                on_reject=lambda: self._manual_hotkey("reject"),
            )
            hotkeys.start()
            total = len(batch_sources or {})
            breaker = ConsecutiveFailureBreaker()
            for index, (task_id, source) in enumerate(list((batch_sources or {}).items())):
                self._guard()
                if self._pause_at_boundary:
                    summary.update(status="paused", reason="已请求暂停；在下一家开始前停止")
                    break
                if self.assignment_source is not None and self._registered_trial_source(task_id) != source:
                    summary.update(status="paused", reason="下一家门店的分配已收回或已变更；请结束本轮并刷新门店")
                    break
                current = self.store.get(task_id)
                case_dir = output_dir / task_id
                case_dir.mkdir(mode=0o700)
                case_settings = settings.model_copy(update={"input_dir": source})
                report = self._run_manual_case(current, case_settings, dict(profile), case_dir, index, total)
                persisted = self._persist_manual_case(current, case_dir, report, case_settings)
                summary["unstarted_task_ids"].pop(0)
                summary["results"].append(report | {"result_file": f"{task_id}/navigation-result.json",
                                                    "persisted": persisted})
                decision = report.get("manual_decision") or {}
                if persisted == "captured":
                    self._manual_last_result = f"上一家已保存 {len(report.get('capture', {}).get('pages', []))} 张截图"
                elif persisted == "unqualified":
                    self._manual_last_result = "上一家已记为不合格"
                else:
                    self._manual_last_result = "上一家已跳过，留在待检查"
                remaining = list(batch_sources or {})[index + 1:]
                self._capture_run_progress(index + 1, total, remaining[0] if remaining else "")
                self._guard()
                manual_reason = str(report.get("runtime_error") or (report.get("navigation") or {}).get("reason") or "")
                if breaker.record(
                    succeeded=persisted == "captured",
                    failure_code=str(report.get("runtime_code") or ""),
                    failure_reason=manual_reason,
                    business_rejected=persisted in {"rejected", "unqualified"},
                    task_id=current["id"],
                ):
                    reason = breaker.trip_message()
                    self.store.event(reason, "warning", current["id"])
                    summary.update(status="paused", reason=reason,
                                   pause_reason=breaker.trip_kind or "wechat_input_env_circuit_breaker")
                    break
                if report.get("wechat_return", {}).get("status") != "ready":
                    summary.update(status="blocked",
                                   reason=report["wechat_return"].get("reason", "未确认安全返回微信"))
                    break
                atomic_json(summary_path, summary)
            if summary["status"] == "running":
                summary["status"] = "completed"
        except RunnerTerminated:
            summary.update(status="terminated", reason="已终止半自动人工采集")
        except Exception as exc:
            summary.update(status="blocked",
                           reason=f"半自动采集中断（{type(exc).__name__}）：{str(exc)[:300]}")
        finally:
            if hotkeys is not None:
                try:
                    hotkeys.stop()
                except Exception:
                    pass
            try:
                atomic_json(summary_path, summary)
            finally:
                try:
                    self._finish_capture_run(summary)
                finally:
                    try:
                        self.transport.request_stop()
                    finally:
                        try:
                            self._reap_cli()
                        finally:
                            self._ui_tars_trial_active = False
                            self._manual_state = None
                            self._manual_action = None
                            self.current_task = None
                            self._deadline = 0
                            self._capture_mode = ""
                            self._pause_at_boundary = False


    def _run_manual_case(self, task: dict, settings, profile: dict, output_dir: Path,
                         index: int, total: int) -> dict:
        """单店半自动：开店 → 等人工决定 → 截图/不合格/跳过 → 关店。"""
        self._trace_attempt = self.run_directory.name
        snapshot = Path(task["source_path"]).expanduser().resolve().parent.parent
        binding = self.store.material_binding(str(snapshot)) or {}
        self._trace_material = {"material_version_id": binding.get("id", ""),
                                "material_batch_id": binding.get("batch_id", ""),
                                "material_version": binding.get("version", ""),
                                "material_snapshot": binding.get("snapshot_id", "")}
        self._deadline = 0  # 人工判断不设超时，依靠终止批次退出。
        report = {"task_id": task["id"], "run_id": self.run_id, "source_name": task["source_name"],
                  "capture": {"status": "not_started", "pages": []}, "capture_status": "not_started",
                  "wechat_return": {"status": "pending", "reason": ""}}
        try:
            self._set_stage(task, "manual_opening", "正在扫码并打开小程序")
            self._open_source_automatic(task, profile, output_dir, settings.capture.settle_seconds)
            selector = profile.get("miniapp_selector") or ""
            if not selector:
                raise NeedsReview("未能识别本轮小程序窗口")
            evidence_dir = output_dir / "evidence"
            evidence_dir.mkdir(mode=0o700, exist_ok=True)
            self._prepare_trial_window(selector, evidence_dir, None)
            with self._manual_cond:
                self._manual_selector = selector
                self._manual_output_dir = output_dir
            self._set_manual_state(task, index, total, "waiting_human", waiting=True)
            self._set_stage(task, "manual_waiting", "等待人工进入菜单并选择操作")
            action = self._wait_manual_action(task)
            if action["type"] == "capture":
                self._set_manual_state(task, index, total, "capturing", waiting=False)
                self._set_stage(task, "manual_capturing", "人工确认菜单，正在滚动截图")
                with self._manual_screenshot_lock:
                    frame = self._screenshot(output_dir, selector, "manual-start.png")
                pages = self._capture_menu(selector, frame, self._manual_region(frame),
                                           settings, profile, output_dir)
                if not pages:
                    raise NeedsReview("人工截图未产生有效画面，已转待检查", "manual_capture_empty")
                report["capture"] = {"status": "staged", "pages": pages}
            elif action["type"] == "reject":
                self._set_manual_state(task, index, total, "rejected", waiting=False)
                with self._manual_screenshot_lock:
                    frame = self._screenshot(output_dir, selector, "manual-reject.png")
                report["manual_decision"] = {"type": "reject", "reason": action.get("reason", ""),
                                             "detail": action.get("detail", "")}
                report["evidence"] = frame.get("path", "")
            else:
                self._set_manual_state(task, index, total, "skipped", waiting=False)
                report["manual_decision"] = {"type": "skip"}
        except (NeedsReview, TrialProtocolError, RobotProtocolError, RobotCommandError, RobotTimeout) as exc:
            report["runtime_status"] = "failed"
            report["runtime_error"] = str(exc)[:500]
            report["runtime_code"] = getattr(exc, "code", "") or "manual_runtime"
            report["manual_decision"] = {"type": "error"}
        finally:
            report["capture_status"] = str(report["capture"].get("status") or "not_started")
            # 关店失败必须停住本轮，避免把未清理的窗口带进下一家。
            self._deadline = time.monotonic() + 60
            try:
                self._guard()
                self._return_to_wechat(profile, output_dir, settings.capture.settle_seconds)
                report["wechat_return"] = {"status": "ready"}
            except RunnerTerminated:
                report["wechat_return"] = {"status": "blocked", "reason": "批次已终止"}
                raise
            except Exception as exc:
                report["wechat_return"] = {"status": "blocked",
                                           "reason": f"未确认安全返回微信（{type(exc).__name__}）：{str(exc)[:200]}"}
            finally:
                self._deadline = 0
                with self._manual_cond:
                    if self._manual_state and self._manual_state.get("task_id") == task["id"]:
                        self._manual_state = {**self._manual_state, "stage": "closed", "waiting": False}
                        self._manual_cond.notify_all()
                observed_name = self.store.observed_store_name(self.run_id or "", task["id"]) if self.run_id else ""
                if observed_name:
                    report["observed_store_name"] = observed_name
                atomic_json(output_dir / "navigation-result.json", report)
        return report


    def _persist_manual_case(self, task: dict, case_dir: Path, report: dict, settings) -> str:
        """半自动结果落库：截图发布为 captured；不合格记录原因；跳过留待检查。"""
        from menu_capture.materials.materials import REJECTION_REASONS

        binding = self.store.material_binding(
            str(Path(task["source_path"]).expanduser().resolve().parent.parent)) or {}
        pages = sorted(case_dir.glob("page-*.png"), key=lambda path: int(path.stem.split("-")[1]))
        if report.get("capture", {}).get("status") == "staged" and pages:
            staging = self._staging_dir(settings.output_dir, task, "manual-" + uuid.uuid4().hex[:8])
            staging.mkdir(parents=True, exist_ok=False, mode=0o700)
            try:
                for page in pages:
                    shutil.copy2(page, staging / page.name)
                warning = report.get("wechat_return", {}).get("status") != "ready"
                message = ("已保存人工截图；窗口清理未确认，不影响本店结果" if warning
                           else "已保存人工滚动截图；覆盖完整性待复核")
                self._publish_store_output(settings.output_dir, task, staging,
                                           batch_id=binding.get("batch_id", ""), message=message)
                return "captured"
            finally:
                if staging.exists():
                    shutil.rmtree(staging, ignore_errors=True)
        decision = report.get("manual_decision") or {}
        if decision.get("type") == "reject":
            reason = decision.get("reason") if decision.get("reason") in REJECTION_REASONS else "other"
            detail = str(decision.get("detail") or "").strip()[:200]
            reject_evidence = ""
            source = Path(str(report.get("evidence") or ""))
            if source.is_file():
                evidence_dir = self.store.path.parent / "rejection-evidence"
                evidence_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
                destination = evidence_dir / f"{task['id']}.png"
                shutil.copyfile(source, destination)
                os.chmod(destination, 0o600)
                reject_evidence = destination.name
            message = f"人工判定不合格：{REJECTION_REASONS.get(reason, reason)}"
            self.store.update(task["id"], capture_run_id=self.run_id or "", attempt_outcome="rejected",
                              status="needs_review", stage="manual_rejected",
                              message=message,
                              error_code="manual_rejected", reject_reason=reason, reject_detail=detail,
                              rejected_at=datetime.now().astimezone().isoformat(timespec="seconds"),
                              reject_evidence=reject_evidence)
            self.store.event("人工判定不合格", "warning", task["id"])
            self._archive_unqualified(task, "needs_review", "manual_rejected", message, "manual_rejected")
            return "unqualified"
        skip = decision.get("type") == "skip"
        message = ("人工跳过，留待检查" if skip
                   else (report.get("runtime_error") or "半自动采集未完成，留待检查"))[:500]
        self._persist_task_result(task, case_dir, "needs_review",
                                  "manual_skipped" if skip else "manual_failed",
                                  message, "manual_skipped" if skip else (
                                      report.get("runtime_code") or "manual_runtime"))
        return "needs_review"

