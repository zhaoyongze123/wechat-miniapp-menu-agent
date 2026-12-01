"""Unit tests of the release policy; no network, GitHub runner or app dependencies."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import change_plan as cp


class PolicyTests(unittest.TestCase):
    def test_docs_and_test_only(self):
        doc = cp.classify(["README.md", "docs/updates/README.md"])
        self.assertTrue(doc["docs_only"])
        self.assertFalse(doc["build"])
        # PR #178 回归：子目录说明文档曾被当作未知路径触发全量检查与发版构建。
        for path in ("deploy/README.md", "app/ui_tars/README.md", ".github/PULL_REQUEST_TEMPLATE.md"):
            sub = cp.classify([path])
            self.assertTrue(sub["docs_only"], path)
            self.assertFalse(any(sub[f] for f in cp.FLAGS), path)
            self.assertFalse(sub["build"], path)
        self.assertFalse(cp.classify(["app/ui_tars/prompts/a.md"])["docs_only"])
        test = cp.classify(["app/tests/unit/test_delivery.py"])
        self.assertTrue(test["backend"])
        self.assertFalse(test["frontend"])
        self.assertFalse(test["release_needed"])
        self.assertFalse(test["build"])
        fe_test = cp.classify(["app/web-react/src/api/client.test.ts", "app/web-react/e2e/smoke.spec.ts"])
        self.assertTrue(fe_test["frontend"])
        self.assertFalse(fe_test["backend"])
        self.assertFalse(fe_test["release_needed"])
        self.assertFalse(fe_test["build"])
        contract = cp.classify(["app/tests/contract/test_windows.py"])
        self.assertTrue(contract["packaging"])
        self.assertFalse(contract["release_needed"])

    def test_prompt_and_ui(self):
        prompt = cp.classify(["app/ui_tars/prompts/menu.md"])
        self.assertEqual(prompt["risk"], "L1")
        self.assertTrue(prompt["prompts"] and prompt["backend"] and prompt["build"])
        self.assertTrue(prompt["build_windows"])
        self.assertFalse(prompt["build_hub"])
        self.assertEqual(prompt["components"], "windows")
        self.assertFalse(prompt["hub_regression"] or prompt["frontend"])
        ui = cp.classify(["app/web-react/src/features/tasks/Panel.tsx", "app/web/react/index.html"])
        self.assertEqual(ui["risk"], "L2")
        self.assertTrue(ui["frontend"] and ui["build_windows"] and ui["build_hub"])
        self.assertEqual(ui["components"], "both")
        self.assertFalse(ui["hub_regression"])

    def test_component_independent_classification(self):
        hub_only = cp.classify(["deploy/hub/Dockerfile.hub", "app/menu_capture/shared/delivery.py"])
        self.assertTrue(hub_only["build_hub"])
        self.assertFalse(hub_only["build_windows"])
        self.assertEqual(hub_only["components"], "hub")

        win_only = cp.classify(["deploy/windows/MenuCaptureLauncher.py", "app/menu_capture/updates/recovery.py"])
        self.assertTrue(win_only["build_windows"])
        self.assertFalse(win_only["build_hub"])
        self.assertEqual(win_only["components"], "windows")

        shared = cp.classify(["app/menu_capture/api/server.py"])
        self.assertTrue(shared["build_windows"] and shared["build_hub"])
        self.assertEqual(shared["components"], "both")

    def test_reviewed_business_path(self):
        p = cp.classify(["app/menu_capture/vision/purpose_classifier.py"])
        self.assertEqual(p["risk"], "L2")
        self.assertTrue(p["backend"])
        self.assertFalse(p["hub_regression"])

    def test_high_risk_scoped_vs_fail_closed(self):
        # 未知路径与 CI 工作流变更仍按 fail-closed 全量打开全部检查开关。
        for path in [".github/workflows/windows-release.yml", "unknown.md"]:
            with self.subTest(fail_closed=path):
                p = cp.classify([path])
                self.assertEqual(p["risk"], "L3")
                self.assertTrue(all(p[f] for f in cp.FLAGS))
                self.assertTrue(p["build"] and p["release_needed"])

        # 纯后端 L3 变更只触发后端与 Hub 回归，不再无脑空跑前端与 hub_updater。
        store = cp.classify(["app/menu_capture/storage/store.py"])
        self.assertEqual(store["risk"], "L3")
        self.assertTrue(store["backend"] and store["hub_regression"] and store["build"])
        self.assertFalse(store["frontend"] or store["hub_deploy"] or store["packaging"])

        # Windows 采集/更新后端 L3 变更触发 backend + packaging，不触发 frontend 与 hub_updater。
        upd = cp.classify(["app/menu_capture/updates/velopack_backend.py"])
        self.assertEqual(upd["risk"], "L3")
        self.assertTrue(upd["backend"] and upd["packaging"] and upd["build_windows"])
        self.assertFalse(upd["frontend"] or upd["hub_deploy"] or upd["build_hub"])

        # 纯 Hub 部署变更触发 hub_deploy + hub_regression，不触发 frontend 与 packaging。
        hub_dep = cp.classify(["deploy/hub-update/hub_updater.py"])
        self.assertEqual(hub_dep["risk"], "L3")
        self.assertTrue(hub_dep["hub_deploy"] and hub_dep["hub_regression"] and hub_dep["build_hub"])
        self.assertFalse(hub_dep["frontend"] or hub_dep["packaging"] or hub_dep["build_windows"])

        # 前端依赖锁文件变更属于前端域（L2），不误触后端与 Hub 回归。
        fe_lock = cp.classify(["app/web-react/package-lock.json"])
        self.assertEqual(fe_lock["risk"], "L2")
        self.assertTrue(fe_lock["frontend"] and fe_lock["build"])
        self.assertFalse(fe_lock["backend"] or fe_lock["hub_deploy"] or fe_lock["packaging"])

        # 运行时依赖变更（uv.lock）仍触发后端/打包/Hub 回归。
        uv_lock = cp.classify(["app/uv.lock"])
        self.assertEqual(uv_lock["risk"], "L3")
        self.assertTrue(uv_lock["runtime_deps"] and uv_lock["backend"] and uv_lock["packaging"] and uv_lock["hub_regression"])
        self.assertFalse(uv_lock["frontend"])

    def test_mixed_and_force_and_uncertain(self):
        p = cp.classify(["docs/a.md", "app/ui_tars/prompts/a.md", "app/menu_capture/storage/store.py"])
        self.assertEqual(p["risk"], "L3")
        self.assertTrue(p["hub_regression"])
        force = cp.classify(["README.md"], force_full=True)
        self.assertTrue(force["build"])
        self.assertFalse(force["release_needed"])
        self.assertTrue(all(force[f] for f in cp.FLAGS))
        fail = cp.classify([], uncertain=True)
        self.assertTrue(fail["build"] and fail["release_needed"])
        self.assertTrue(all(fail[f] for f in cp.FLAGS))
        self.assertFalse(cp.classify([])["build"])

    def test_backend_test_selection_fails_closed(self):
        # 纯 Python 业务/测试改动可按 testmon 影响选测；混入前端源码、Node 测试与文档不影响判定。
        for files in (
            ["app/menu_capture/storage/store.py", "app/tests/unit/test_delivery.py"],
            ["app/scripts/export_openapi.py", "docs/a.md", "app/web-react/src/App.tsx"],
            ["app/tests/test_action_contract.mjs"],
        ):
            with self.subTest(selective=files):
                self.assertEqual(cp.classify(files)["backend_tests"], "selective")
        # 非 Python 依赖、conftest、删除文件、未知路径、强制全量与基线不确定一律全量。
        for files in (
            ["app/uv.lock"],
            ["app/pyproject.toml"],
            ["app/ui_tars/action-schema.json"],
            ["app/web/react/index.html"],
            ["app/menu_capture/vision/templates/close.png"],
            ["deploy/tools/workspace_audit.py"],
            ["app/tests/conftest.py"],
            [".github/workflows/ci.yml"],
        ):
            with self.subTest(full=files):
                self.assertEqual(cp.classify(files)["backend_tests"], "full")
        store = ["app/menu_capture/storage/store.py"]
        self.assertEqual(cp.classify(store, force_full=True)["backend_tests"], "full")
        self.assertEqual(cp.classify(store, deleted=tuple(store))["backend_tests"], "full")
        self.assertEqual(cp.classify([], uncertain=True)["backend_tests"], "full")

    def test_stable_baseline_rejects_preview_and_draft(self):
        with self.assertRaises(ValueError):
            cp.stable_baseline("1.2.0-rc.1")
        with (
            patch.object(cp, "command", return_value=b'{"tagName":"v1.0.0","isDraft":true,"isPrerelease":false}'),
            self.assertRaises(ValueError),
        ):
            cp.stable_baseline("1.1.0")
        with patch.object(cp, "command", return_value=b'{"tagName":"v1.0.0","isDraft":false,"isPrerelease":false}') as cmd:
            with patch.object(cp, "git", return_value="abc"):
                self.assertEqual(cp.stable_baseline("1.1.0"), "abc")
            cmd.assert_any_call("git", "merge-base", "--is-ancestor", "abc", "HEAD")

    def test_failed_baseline_never_becomes_docs_only(self):
        with (
            patch.object(cp, "git", return_value="abc"),
            patch.object(cp, "stable_baseline", side_effect=ValueError),
        ):
            plan = cp.plan_for("release", "1.1.0")
        self.assertEqual(plan["risk"], "L3")
        self.assertTrue(plan["build"])
        self.assertFalse(plan["docs_only"])

    def test_real_git_cumulative_diff_and_rename(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def git(*args):
                return subprocess.check_output(["git", "-C", tmp, *args], stderr=subprocess.PIPE)
            git("init", "-q")
            git("config", "user.email", "test@example.invalid")
            git("config", "user.name", "Test")
            old = root / "app/menu_capture/storage/store.py"
            old.parent.mkdir(parents=True)
            old.write_text("x = 1\n", encoding="utf-8")
            git("add", ".")
            git("commit", "-qm", "base")
            base = git("rev-parse", "HEAD").decode().strip()
            git("update-ref", "refs/remotes/origin/main", base)
            new = root / "docs/store.md"
            new.parent.mkdir()
            git("mv", str(old.relative_to(root)), str(new.relative_to(root)))
            git("commit", "-qm", "rename")
            (root / "README.md").write_text("docs\n", encoding="utf-8")
            git("add", ".")
            git("commit", "-qm", "docs only last commit")
            def command(*args):
                self.assertEqual(args[0], "git")
                return git(*args[1:])
            with patch.object(cp, "command", side_effect=command):
                p = cp.plan_for("pr")
            self.assertIn("app/menu_capture/storage/store.py", p["files"])
            self.assertIn("docs/store.md", p["files"])
            self.assertEqual(p["risk"], "L3")
            # 重命名的旧路径属于删除，testmon 无法可靠覆盖，必须全量。
            self.assertEqual(p["backend_tests"], "full")
            with patch.object(cp, "command", side_effect=command):
                self.assertFalse(cp.selective_since(base))
                self.assertTrue(cp.selective_since("HEAD~1"))
                self.assertFalse(cp.selective_since("0" * 40))


if __name__ == "__main__":
    unittest.main()
