"""CI 证明复用判定单测；不访问网络与 GitHub，Git 行为用真实临时仓库验证。"""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ci_proof as cpf


def commits(*specs):
    return [{"sha": s, "parent": f"{s}^p", "tree": f"{s}^t"} for s in specs]


class EvaluateTests(unittest.TestCase):
    def lookup(self, proofs):
        def _lookup(tree, parent):
            got = proofs.get(tree)
            if got is None or got.get("base") != parent:
                return None
            return got
        return _lookup

    def test_all_full_proofs_reuse_everything(self):
        proofs = {f"c{i}^t": {"base": f"c{i}^p", "backend_tests": "full", "run_id": i} for i in (1, 2)}
        r = cpf.evaluate(commits("c1", "c2"), self.lookup(proofs), lambda sha: False)
        self.assertTrue(r["proof_ok"] and r["backend_proof_ok"])
        self.assertEqual([e["run_id"] for e in r["commits"]], [1, 2])

    def test_missing_or_mismatched_proof_falls_back(self):
        # 缺证明。
        r = cpf.evaluate(commits("c1"), self.lookup({}), lambda sha: True)
        self.assertFalse(r["proof_ok"] or r["backend_proof_ok"])
        self.assertIn("c1", r["reason"])
        # tree 命中但父提交不一致（main 在 PR 跑 CI 后前进）。
        stale = {"c1^t": {"base": "other", "backend_tests": "full", "run_id": 1}}
        self.assertFalse(cpf.evaluate(commits("c1"), self.lookup(stale), lambda sha: True)["proof_ok"])
        # 链中任一提交缺证明即整体回退，且不再核对后续提交。
        partial = {"c1^t": {"base": "c1^p", "backend_tests": "full", "run_id": 1}}
        r = cpf.evaluate(commits("c1", "c2", "c3"), self.lookup(partial), lambda sha: True)
        self.assertFalse(r["proof_ok"])
        self.assertEqual(len(r["commits"]), 2)

    def test_selective_requires_later_baseline(self):
        proofs = {
            "c1^t": {"base": "c1^p", "backend_tests": "selective", "run_id": 1},
            "c2^t": {"base": "c2^p", "backend_tests": "full", "run_id": 2},
        }
        chain = commits("c1", "c2")
        # 影响选测之后有成功基线：后端可复用。
        r = cpf.evaluate(chain, self.lookup(proofs), lambda sha: sha == "c2")
        self.assertTrue(r["proof_ok"] and r["backend_proof_ok"])
        # 基线只覆盖影响选测之前的提交：后端重跑，其余域仍复用。
        proofs["c0^t"] = {"base": "c0^p", "backend_tests": "full", "run_id": 0}
        r = cpf.evaluate(commits("c0", "c1", "c2"), self.lookup(proofs), lambda sha: sha == "c0")
        self.assertTrue(r["proof_ok"])
        self.assertFalse(r["backend_proof_ok"])
        # 完全没有基线。
        r = cpf.evaluate(chain, self.lookup(proofs), lambda sha: False)
        self.assertTrue(r["proof_ok"])
        self.assertFalse(r["backend_proof_ok"])
        # 影响选测提交自身的基线即可（它是链上最后一个提交）。
        r = cpf.evaluate(commits("c1"), self.lookup(proofs), lambda sha: sha == "c1")
        self.assertTrue(r["backend_proof_ok"])


class FindProofTests(unittest.TestCase):
    def artifact(self, run_id=7, expired=False):
        return json.dumps({"artifacts": [{"id": 11, "expired": expired, "workflow_run": {"id": run_id}}]}).encode()

    def run_meta(self, **over):
        meta = {"id": 7, "path": cpf.CI_WORKFLOW, "event": "pull_request", "conclusion": "success",
                "head_repository": {"full_name": "o/r"}}
        meta.update(over)
        return json.dumps(meta).encode()

    def zip_bytes(self, payload):
        import io
        import zipfile
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(cpf.PROOF_FILE, json.dumps(payload))
        return buf.getvalue()

    def test_only_trusted_successful_pr_runs_count(self):
        payload = {"tree": "t1", "base": "p1", "backend_tests": "full"}
        cases = {
            "ok": (self.run_meta(), True),
            "fork": (self.run_meta(head_repository={"full_name": "fork/r"}), False),
            "failed": (self.run_meta(conclusion="failure"), False),
            "wrong_workflow": (self.run_meta(path=".github/workflows/windows-release.yml"), False),
            "wrong_event": (self.run_meta(event="workflow_dispatch"), False),
        }
        for name, (meta, expected) in cases.items():
            with self.subTest(case=name):
                def command(*args, _meta=meta):
                    if args[1] == "api" and "/artifacts?name=" in args[2]:
                        return self.artifact()
                    if args[1] == "api" and "/runs/" in args[2]:
                        return _meta
                    return self.zip_bytes(payload)
                with patch.object(cpf, "command", side_effect=command):
                    got = cpf.find_proof("o/r", "t1", "p1")
                self.assertEqual(got is not None, expected)

        # 过期制品与内容不匹配都不可用。
        def expired(*args):
            return self.artifact(expired=True) if "/artifacts?name=" in args[2] else self.run_meta()
        with patch.object(cpf, "command", side_effect=expired):
            self.assertIsNone(cpf.find_proof("o/r", "t1", "p1"))

        def tampered(*args):
            if "/artifacts?name=" in args[2]:
                return self.artifact()
            if "/runs/" in args[2]:
                return self.run_meta()
            return self.zip_bytes({"tree": "other", "base": "p1"})
        with patch.object(cpf, "command", side_effect=tampered):
            self.assertIsNone(cpf.find_proof("o/r", "t1", "p1"))

    def test_baseline_requires_main_push(self):
        payload = {"workflow_runs": [{"event": "workflow_dispatch", "head_branch": "main"}]}
        with patch.object(cpf, "command", return_value=json.dumps(payload).encode()):
            self.assertFalse(cpf.baseline_passed("o/r", "abc"))
        payload["workflow_runs"].append({"event": "push", "head_branch": "main"})
        with patch.object(cpf, "command", return_value=json.dumps(payload).encode()):
            self.assertTrue(cpf.baseline_passed("o/r", "abc"))


class CheckTests(unittest.TestCase):
    def test_force_full_and_errors_fall_back(self):
        forced = cpf.check("base", force_full=True)
        self.assertFalse(forced["proof_ok"] or forced["backend_proof_ok"])
        with patch.object(cpf, "command", side_effect=subprocess.CalledProcessError(1, "git")):
            broken = cpf.check("base")
        self.assertFalse(broken["proof_ok"] or broken["backend_proof_ok"])
        self.assertIn("CalledProcessError", broken["reason"])

    def test_first_parent_chain_on_real_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def run(*args):
                return subprocess.check_output(["git", "-C", tmp, *args], stderr=subprocess.PIPE).decode().strip()

            run("init", "-q")
            run("config", "user.email", "test@example.invalid")
            run("config", "user.name", "Test")
            (root / "a.txt").write_text("a\n", encoding="utf-8")
            run("add", ".")
            run("commit", "-qm", "base")
            base = run("rev-parse", "HEAD")
            run("checkout", "-qb", "side")
            (root / "b.txt").write_text("b\n", encoding="utf-8")
            run("add", ".")
            run("commit", "-qm", "side")
            run("checkout", "-q", "-")
            (root / "c.txt").write_text("c\n", encoding="utf-8")
            run("add", ".")
            run("commit", "-qm", "main work")
            run("merge", "-q", "--no-ff", "-m", "merge side", "side")
            head = run("rev-parse", "HEAD")

            with patch.object(cpf, "git", side_effect=run):
                chain = cpf.first_parent_chain(base, head)
            # 第一父链只含 main 上的两个提交，不含被合并分支的提交。
            self.assertEqual(len(chain), 2)
            self.assertEqual(chain[-1]["sha"], head)
            self.assertEqual(chain[0]["parent"], base)
            self.assertEqual(chain[-1]["tree"], run("rev-parse", "HEAD^{tree}"))


if __name__ == "__main__":
    unittest.main()
