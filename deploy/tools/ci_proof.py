"""发布阶段复用 PR CI 已验证结果：沿 main 第一父链核对每个提交的 tree 级 CI 证明。

PR 的 ci-gate 成功后上传制品 ci-proof-<tree>（记录合并引用的 tree 与第一父提交）。
squash 合并且 main 未前进时，main 上提交的 tree 与父提交均与证明一致，说明该 tree 已按
change_plan 域影响分流完整验证。发布基线之后的每个提交都有有效证明时，源码门禁可整体复用；
任一提交缺失证明（main 期间前进、制品过期、fork、直接推送等）即回退全量。

后端若有提交只按 testmon 影响选测，还要求其后（含自身）某个 main 提交的 testmon-baseline
全量回归成功。Git 与 GitHub CLI 负责事实查询，本模块只做判定。
"""
from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import zipfile
from collections.abc import Callable
from pathlib import Path

from change_plan import command, git

CI_WORKFLOW = ".github/workflows/ci.yml"
BASELINE_WORKFLOW = "testmon-baseline.yml"
PROOF_FILE = "ci-proof.json"


def proof_name(tree: str) -> str:
    return f"ci-proof-{tree}"


def gh_json(path: str) -> dict:
    return json.loads(command("gh", "api", path))


def find_proof(repo: str, tree: str, parent: str) -> dict | None:
    """返回与 tree 及第一父提交完全一致、来自本仓库成功 PR CI 的证明；找不到返回 None。"""
    listing = gh_json(f"repos/{repo}/actions/artifacts?name={proof_name(tree)}&per_page=100")
    for artifact in listing.get("artifacts", []):
        if artifact.get("expired"):
            continue
        run = gh_json(f"repos/{repo}/actions/runs/{artifact['workflow_run']['id']}")
        if not (
            run.get("path") == CI_WORKFLOW
            and run.get("event") == "pull_request"
            and (run.get("head_repository") or {}).get("full_name") == repo
            and run.get("conclusion") == "success"
        ):
            continue
        with zipfile.ZipFile(io.BytesIO(command("gh", "api", f"repos/{repo}/actions/artifacts/{artifact['id']}/zip"))) as zf:
            proof = json.loads(zf.read(PROOF_FILE))
        if proof.get("tree") == tree and proof.get("base") == parent:
            return {**proof, "run_id": run["id"]}
    return None


def baseline_passed(repo: str, sha: str) -> bool:
    runs = gh_json(f"repos/{repo}/actions/workflows/{BASELINE_WORKFLOW}/runs?head_sha={sha}&status=success&per_page=20")
    return any(r.get("event") == "push" and r.get("head_branch") == "main" for r in runs.get("workflow_runs", []))


def evaluate(
    commits: list[dict],
    lookup: Callable[[str, str], dict | None],
    baseline: Callable[[str], bool],
) -> dict:
    """commits 按时间正序，每项含 sha/parent/tree；返回复用判定与逐提交明细。"""
    entries = []
    for c in commits:
        proof = lookup(c["tree"], c["parent"])
        entries.append({"sha": c["sha"], "run_id": proof and proof["run_id"],
                        "backend_tests": proof and proof.get("backend_tests")})
        if proof is None:
            return {"proof_ok": False, "backend_proof_ok": False, "commits": entries,
                    "reason": f"{c['sha'][:12]} 缺少与 tree/父提交一致的 PR CI 证明，回退全量"}
    selective = [i for i, e in enumerate(entries) if e["backend_tests"] == "selective"]
    if not selective:
        return {"proof_ok": True, "backend_proof_ok": True, "commits": entries,
                "reason": "全部提交均有 tree 级证明"}
    # 最后一次影响选测之后（含自身）需有一次 main 全量后端回归；由新到旧查找最近的成功基线。
    for e in reversed(entries[selective[-1]:]):
        if baseline(e["sha"]):
            return {"proof_ok": True, "backend_proof_ok": True, "commits": entries,
                    "reason": f"全部提交均有证明；后端全量回归由 {e['sha'][:12]} 的 testmon-baseline 覆盖"}
    return {"proof_ok": True, "backend_proof_ok": False, "commits": entries,
            "reason": "存在影响选测提交且其后无成功的 testmon-baseline，后端门禁重跑"}


def first_parent_chain(base: str, head: str) -> list[dict]:
    shas = git("rev-list", "--first-parent", "--reverse", f"{base}..{head}").split()
    return [{"sha": s, "parent": git("rev-parse", f"{s}^1"), "tree": git("rev-parse", f"{s}^{{tree}}")} for s in shas]


def check(base: str, head: str = "HEAD", *, force_full: bool = False) -> dict:
    if force_full:
        return {"proof_ok": False, "backend_proof_ok": False, "commits": [], "reason": "force_full：不复用历史证明"}
    try:
        command("git", "merge-base", "--is-ancestor", base, head)
        repo = os.environ.get("GITHUB_REPOSITORY") or git("config", "--get", "remote.origin.url").removesuffix(".git").split("github.com")[-1].lstrip(":/")
        result = evaluate(first_parent_chain(base, head),
                          lambda tree, parent: find_proof(repo, tree, parent),
                          lambda sha: baseline_passed(repo, sha))
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as exc:
        return {"proof_ok": False, "backend_proof_ok": False, "commits": [],
                "reason": f"证明核对异常（{type(exc).__name__}），回退全量"}
    return result


def emit(result: dict) -> None:
    print(json.dumps(result, ensure_ascii=False, indent=2))
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with Path(output).open("a", encoding="utf-8") as stream:
            stream.write(f"proof_ok={str(result['proof_ok']).lower()}\n")
            stream.write(f"backend_proof_ok={str(result['backend_proof_ok']).lower()}\n")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with Path(summary).open("a", encoding="utf-8") as stream:
            stream.write("### CI proof reuse\n\n")
            stream.write(f"- proof_ok: {result['proof_ok']}\n- backend_proof_ok: {result['backend_proof_ok']}\n")
            stream.write(f"- {result['reason']}\n")
            stream.writelines(f"- `{e['sha'][:12]}` run={e['run_id']} backend_tests={e['backend_tests']}\n"
                              for e in result["commits"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="发布基线 commit（change_plan 的 base_ref）")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--force-full", action="store_true")
    args = parser.parse_args()
    emit(check(args.base, args.head, force_full=args.force_full))


if __name__ == "__main__":
    main()
