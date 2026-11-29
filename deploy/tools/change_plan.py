"""Project-specific impact rules. Git and GitHub CLI own diff/release discovery."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from pathlib import Path

FLAGS = ("frontend", "backend", "prompts", "runtime_deps", "packaging", "hub_deploy", "hub_regression")
RUNTIME = {
    "app/pyproject.toml", "app/uv.lock",
    "app/ui_tars/package.json", "app/ui_tars/package-lock.json",
    "deploy/windows/runtimes.json",
}
# Only reviewed, isolated modules qualify for the reduced historical upgrade gate.
# New/unclassified business files fail closed; do not infer safety from .py.
LOWER_RISK_BACKEND = {
    "app/menu_capture/vision/purpose_classifier.py",
    "app/menu_capture/desktop/template_locator.py",
    "app/menu_capture/desktop/preview_locator.py",
    "app/menu_capture/desktop/chat_anchor.py",
    "app/menu_capture/desktop/chat_layout.py",
    "app/menu_capture/desktop/chat_image_locator.py",
    "app/menu_capture/desktop/checkbox_locator.py",
    "app/menu_capture/desktop/close_icon_locator.py",
}
# 组件级路径归属（严格保守，未列入的共享或未知路径默认同时触发 Windows 与 Hub 构建）。
WORKER_ONLY_PREFIXES = (
    "deploy/windows/",
    "app/ui_tars/",
    "app/menu_capture/agent/",
)
WORKER_ONLY_FILES = {
    "app/menu_capture/desktop/template_locator.py",
    "app/menu_capture/desktop/preview_locator.py",
    "app/menu_capture/desktop/chat_anchor.py",
    "app/menu_capture/desktop/chat_layout.py",
    "app/menu_capture/desktop/chat_image_locator.py",
    "app/menu_capture/desktop/checkbox_locator.py",
    "app/menu_capture/desktop/close_icon_locator.py",
    "app/menu_capture/updates/recovery.py",
    "app/menu_capture/updates/velopack_backend.py",
    "app/menu_capture/updates/velopack_worker.py",
}
HUB_ONLY_PREFIXES = (
    "deploy/hub/",
    "deploy/hub-update/",
)
HUB_ONLY_FILES = {
    "app/menu_capture/shared/delivery.py",
}
DOCS = {"AGENTS.md", "README.md", "CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md", "LICENSE"}
STABLE_TAG = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+\Z")


def is_doc(path: str) -> bool:
    return path.startswith("docs/") or path in DOCS


def is_frontend_test(path: str) -> bool:
    if path.startswith("app/web-react/e2e/"):
        return True
    if path.startswith("app/web-react/src/"):
        name = Path(path).name
        return ".test." in name or ".spec." in name
    return False


def is_test(path: str) -> bool:
    return (
        path.startswith("app/tests/")
        or path == "deploy/tools/test_change_plan.py"
        or is_frontend_test(path)
    )


def _component_impact(path: str) -> tuple[bool, bool]:
    """返回 (affects_windows, affects_hub)；未归类的运行时路径保守返回 (True, True)。"""
    if path.startswith(WORKER_ONLY_PREFIXES) or path in WORKER_ONLY_FILES:
        return True, False
    if path.startswith(HUB_ONLY_PREFIXES) or path in HUB_ONLY_FILES:
        return False, True
    return True, True


def classify(files: list[str], *, force_full: bool = False, uncertain: bool = False) -> dict:
    plan = dict.fromkeys(FLAGS, False)
    risk = 0
    release_needed = uncertain
    build_windows = uncertain
    build_hub = uncertain
    full_blast = uncertain
    reasons = []
    for path in files:
        if is_doc(path):
            continue
        if is_test(path):
            # Changed tests still run; they are not a new runtime version.
            if is_frontend_test(path):
                plan["frontend"] = True
            else:
                plan["backend"] = True
                if path.startswith(("app/tests/contract/", "app/tests/platform/")):
                    plan["packaging"] = True
            continue
        release_needed = True
        affects_win, affects_hub = _component_impact(path)
        build_windows = build_windows or affects_win
        build_hub = build_hub or affects_hub
        if path in RUNTIME:
            plan["runtime_deps"] = True
            plan["backend"] = True
            plan["packaging"] = True
            plan["hub_deploy"] = True
            plan["hub_regression"] = True
            risk = 3
        elif path.startswith("app/ui_tars/prompts/"):
            plan["prompts"] = plan["backend"] = True
            risk = max(risk, 1)
        elif path.startswith("app/ui_tars/"):
            plan["backend"] = True
            plan["packaging"] = True
            risk = 3
        elif path.startswith(("app/web-react/", "app/web/react/")):
            plan["frontend"] = True
            risk = max(risk, 2)
        elif path in LOWER_RISK_BACKEND:
            plan["backend"] = True
            if path.startswith("app/menu_capture/desktop/"):
                plan["packaging"] = True
            risk = max(risk, 2)
        elif path.startswith(("app/menu_capture/", "app/scripts/", "app/openapi.json")):
            plan["backend"] = True
            if affects_hub:
                plan["hub_regression"] = True
            if path.startswith(("app/menu_capture/desktop/", "app/menu_capture/capture/", "app/menu_capture/updates/")):
                plan["packaging"] = True
            if path == "app/openapi.json":
                plan["frontend"] = True
            risk = 3
        elif path.startswith(("deploy/hub/", "deploy/hub-update/")):
            plan["hub_deploy"] = True
            plan["hub_regression"] = True
            risk = 3
        elif path.startswith("deploy/windows/"):
            plan["packaging"] = True
            risk = 3
        else:
            # 未知路径或 CI/工具基础设施变更，按 fail-closed 全量执行。
            risk = 3
            full_blast = True
    if uncertain:
        risk = 3
        build_windows = build_hub = True
        reasons.append("baseline or diff uncertain; full gates required")
    if force_full:
        build_windows = build_hub = True
        full_blast = True
    if full_blast:
        plan.update(dict.fromkeys(FLAGS, True))
        reasons.append("high risk / explicit full verification")
    elif risk == 3:
        reasons.append("high risk backend/deploy change; scoped PR checks with full release regression")
    if not release_needed:
        reasons.append("no runtime changes; no software release")
    if not reasons:
        reasons.append("reviewed impact rules; unrelated historical upgrade checks omitted")
    if build_windows and build_hub:
        components = "both"
    elif build_windows:
        components = "windows"
    elif build_hub:
        components = "hub"
    else:
        components = "none"
    return {
        **plan,
        "risk": f"L{max(risk, 3 if force_full else 0)}",
        "docs_only": bool(files) and all(is_doc(p) for p in files) and not uncertain,
        "release_needed": release_needed,
        "build": release_needed or force_full,
        "build_windows": build_windows,
        "build_hub": build_hub,
        "components": components,
        "reasons": reasons,
    }


def command(*args: str) -> bytes:
    return subprocess.check_output(args, stderr=subprocess.PIPE)


def git(*args: str) -> str:
    return command("git", *args).decode().strip()


def stable_baseline(version: str) -> str:
    # A bare tag can be unpublished/draft. Ask GitHub for the official stable release.
    # Preview has different channel semantics; conservatively run full gates for now.
    if not STABLE_TAG.fullmatch(f"v{version}"):
        raise ValueError("preview or invalid version: no verified same-channel baseline")
    release = json.loads(command("gh", "release", "view", "--json", "tagName,isDraft,isPrerelease"))
    tag = release["tagName"]
    if release["isDraft"] or release["isPrerelease"] or not STABLE_TAG.fullmatch(tag):
        raise ValueError("latest release is not a trusted stable baseline")
    base = git("rev-parse", f"refs/tags/{tag}^{{commit}}")
    command("git", "merge-base", "--is-ancestor", base, "HEAD")
    return base


def plan_for(mode: str, version: str = "", *, force_full: bool = False) -> dict:
    head = git("rev-parse", "HEAD")
    base = "unknown"
    files = []
    try:
        base = git("merge-base", "origin/main", head) if mode == "pr" else stable_baseline(version)
        # Disable rename detection so both old and new paths participate; NUL handles filenames.
        raw = command("git", "diff", "--no-renames", "--name-only", "-z", base, head)
        files = [os.fsdecode(p) for p in raw.split(b"\0") if p]
        result = classify(files, force_full=force_full)
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError, TypeError) as exc:
        result = classify([], force_full=force_full, uncertain=True)
        result["reasons"].append(type(exc).__name__)
    return {**result, "base_ref": base, "head": head, "files": files}


def emit(plan: dict) -> None:
    print(json.dumps(plan, ensure_ascii=True, indent=2))
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with Path(output).open("a", encoding="utf-8") as stream:
            for key, val in plan.items():
                if isinstance(val, bool):
                    stream.write(f"{key}={str(val).lower()}\n")
                elif key in {"base_ref", "head", "risk", "components"}:
                    stream.write(f"{key}={val}\n")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with Path(summary).open("a", encoding="utf-8") as stream:
            stream.write("### Change plan\n\n")
            for key in ("base_ref", "head", "risk", "components", "build_windows", "build_hub", *FLAGS, "docs_only", "release_needed", "build"):
                stream.write(f"- {key}: {plan[key]}\n")
            stream.write(f"- changed paths: {len(plan['files'])}\n")
            stream.writelines(f"- {reason}\n" for reason in plan["reasons"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("pr", "release"), required=True)
    parser.add_argument("--version", default="")
    parser.add_argument("--force-full", action="store_true")
    args = parser.parse_args()
    emit(plan_for(args.mode, args.version, force_full=args.force_full))


if __name__ == "__main__":
    main()
