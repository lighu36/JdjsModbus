#!/usr/bin/env python3
"""将上游 modbus-ai-studio 的更新自动三方合并到本品牌仓库。

策略：
1. 以 upstream/.sync-base 记录的上游 tag 作为三方合并共同祖先基线；
2. 用 git merge-tree --merge-base 做真正的三棵树合并（不依赖共同提交历史）；
3. 品牌专有路径强制保留本仓库版本；
4. 冲突按 hunk 判定：含自有/上游品牌标识的 hunk 取本仓库，其余取上游；
5. 更新基线文件并输出同步摘要到 GITHUB_STEP_SUMMARY。

用法：
    python3 scripts/sync_upstream.py [--tag v3.2.3] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

UPSTREAM_REPO = "xiaolengWangWang/modbus-ai-studio"
BASE_FILE = Path("upstream/.sync-base")
API_LATEST = f"https://api.github.com/repos/{UPSTREAM_REPO}/releases/latest"

# 含这些标识的冲突 hunk 一律保留本仓库版本，防止品牌、署名、更新源被覆盖
BRAND_MARKERS = (
    "京电建设ModbusAI调试",
    "江苏京电建设",
    "JdjsModbus",
    "jdjsModbus",
    "lighu36",
    "com.jdjs",
    "Modbus AI Studio",
    "ModbusAIStudio",
    "studio.modbusai",
    "xiaolengWangWang",
    "modbus-ai-studio",
    "modbus_ai_studio",
)

# 本仓库专有路径：上游的同名文件不参与合并，始终保留本仓库版本
PROTECTED_PREFIXES = (
    "assets/icon/",
    "platform/macos/Info.plist",
    "dist/",
    "upstream/",
    ".github/workflows/sync-upstream.yml",
    "scripts/sync_upstream.py",
    "cmd/modbus-ai/main.go",
    "platform/windows/README.txt",
    "README.md",
    "LICENSE",
)

# 更新器是品牌与发布安全核心：一旦冲突，整文件保留本仓库版本并在报告中提醒人工复核
OURS_ON_CONFLICT_PREFIXES = ("internal/update/",)

VERSION_RE = re.compile(r"\d+\.\d+\.\d+")
# 上游新增 Go 文件可能带上游模块导入路径，合并后统一品牌化
UPSTREAM_IMPORT_RE = re.compile(r'(?<=["\'])modbus-ai-studio/')
OUR_MODULE = "jdjsModbus/"


def run(cmd, *, cwd=None, input_bytes=None, check=True, capture=True):
    p = subprocess.run(
        cmd,
        cwd=cwd,
        input=input_bytes,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
        check=False,
    )
    if check and p.returncode != 0:
        err = (p.stderr or b"").decode("utf-8", "replace")
        raise RuntimeError(f"命令失败 ({p.returncode}): {' '.join(map(str, cmd))}\n{err}")
    return p


def git(args, *, cwd=None, input_bytes=None, check=True):
    return run(["git", *args], cwd=cwd, input_bytes=input_bytes, check=check)


def git_out(args, *, cwd=None, input_bytes=None, check=True) -> str:
    return git(args, cwd=cwd, input_bytes=input_bytes, check=check).stdout.decode("utf-8", "replace")


def api_get(url: str) -> dict:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "JdjsModbus-sync"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"GitHub API 请求失败 {e.code}: {url}") from e


def read_base() -> tuple[str, str]:
    if not BASE_FILE.exists():
        raise RuntimeError(f"缺少基线文件 {BASE_FILE}")
    lines = [ln.strip() for ln in BASE_FILE.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if len(lines) < 2:
        raise RuntimeError(f"基线文件格式错误: {BASE_FILE}")
    return lines[0], lines[1]


def is_protected(path: str) -> bool:
    return any(path == p.rstrip("/") or path.startswith(p) for p in PROTECTED_PREFIXES)


def ls_tree_oids(repo: Path, treeish: str) -> dict[str, tuple[str, str]]:
    """返回 {path: (mode, oid)}。"""
    out = git_out(["ls-tree", "-r", "-z", treeish], cwd=repo)
    res = {}
    for rec in out.split("\0"):
        if not rec:
            continue
        meta, path = rec.split("\t", 1)
        mode, _typ, oid = meta.split()
        res[path] = (mode, oid)
    return res


def sanitize_theirs_tree(tmp: Path, theirs_tree: str, ours_tree: str) -> str:
    """在 theirs 树中把保护路径替换为 ours 版本，避免覆盖品牌文件。"""
    idx = tmp / "sanitize.index"
    env = dict(os.environ, GIT_INDEX_FILE=str(idx))
    subprocess.run(["git", "read-tree", theirs_tree], cwd=tmp, env=env, check=True,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    ours = ls_tree_oids(tmp, ours_tree)
    theirs = ls_tree_oids(tmp, theirs_tree)
    for path in set(ours) | set(theirs):
        if not is_protected(path):
            continue
        if path in ours:
            mode, oid = ours[path]
            subprocess.run(["git", "update-index", "--add", "--cacheinfo", f"{mode},{oid},{path}"],
                           cwd=tmp, env=env, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        else:
            subprocess.run(["git", "update-index", "--force-remove", path],
                           cwd=tmp, env=env, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return subprocess.check_output(["git", "write-tree"], cwd=tmp, env=env, text=True).strip()


def brandify_tree(repo: Path, treeish: str) -> str:
    """把合并结果中新增 Go 源码里残留的上游模块导入路径替换为自有模块路径。"""
    idx = repo / "brandify.index"
    env = dict(os.environ, GIT_INDEX_FILE=str(idx))
    subprocess.run(["git", "read-tree", treeish], cwd=repo, env=env, check=True,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    changed = []
    for path, (mode, oid) in ls_tree_oids(repo, treeish).items():
        if not path.endswith(".go"):
            continue
        content = subprocess.check_output(["git", "cat-file", "blob", oid], cwd=repo).decode("utf-8", "replace")
        fixed = UPSTREAM_IMPORT_RE.sub(OUR_MODULE, content)
        if fixed == content:
            continue
        new_oid = subprocess.check_output(
            ["git", "hash-object", "-w", "--stdin"], cwd=repo, env=env, input=fixed, text=True
        ).strip()
        subprocess.run(["git", "update-index", "--add", "--cacheinfo", f"{mode},{new_oid},{path}"],
                       cwd=repo, env=env, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        changed.append(path)
    if changed:
        print("BRANDIFY: 修正上游模块导入路径 ->", ", ".join(changed))
    return subprocess.check_output(["git", "write-tree"], cwd=repo, env=env, text=True).strip()


def parse_conflict_files(merge_out: str) -> list[str]:
    lines = merge_out.splitlines()
    if not lines or not re.fullmatch(r"[0-9a-f]{40}", lines[0].strip()):
        raise RuntimeError("merge-tree 输出异常: " + merge_out[:400])
    files = []
    for line in lines[1:]:
        if not line.strip():
            break
        parts = line.split("\t", 1)
        if len(parts) != 2:
            continue
        meta = parts[0].split()
        if len(meta) >= 3 and meta[2] in ("1", "2", "3"):
            path = parts[1]
            if path not in files:
                files.append(path)
    return files


HUNK_RE = re.compile(r"^(<<<<<<< |=======$|>>>>>>> )")


def resolve_conflict(content: str, path: str) -> tuple[str, int, int]:
    """逐冲突 hunk 判定：ours 含品牌标识则保留 ours，否则采纳 theirs。"""
    lines = content.splitlines(keepends=True)
    out = []
    i = 0
    keep_ours = 0
    take_theirs = 0
    while i < len(lines):
        if lines[i].startswith("<<<<<<< "):
            i += 1
            ours_lines = []
            while i < len(lines) and not lines[i].startswith("======="):
                ours_lines.append(lines[i])
                i += 1
            i += 1  # =======
            theirs_lines = []
            while i < len(lines) and not lines[i].startswith(">>>>>>> "):
                theirs_lines.append(lines[i])
                i += 1
            i += 1  # >>>>>>> theirs
            ours_text = "".join(ours_lines)
            theirs_text = "".join(theirs_lines)
            our_versions = VERSION_RE.findall(ours_text)
            their_versions = VERSION_RE.findall(theirs_text)
            version_conflict = bool(our_versions and their_versions and our_versions != their_versions)
            if any(m in ours_text for m in BRAND_MARKERS) or version_conflict:
                out.append(ours_text)
                keep_ours += 1
            else:
                out.append(theirs_text)
                take_theirs += 1
        else:
            out.append(lines[i])
            i += 1
    return "".join(out), keep_ours, take_theirs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="", help="指定上游 tag；留空自动取最新正式版")
    ap.add_argument("--dry-run", action="store_true", help="只在临时目录演练，不改动当前仓库")
    args = ap.parse_args()

    base_tag, base_sha = read_base()
    if args.tag:
        new_tag = args.tag.lstrip("v")
        new_tag = "v" + new_tag
    else:
        latest = api_get(API_LATEST)
        new_tag = latest["tag_name"]

    if new_tag == base_tag:
        print(f"NO_UPDATE: 上游最新正式版仍为 {base_tag}（基线 {base_sha[:8]}）")
        return 0

    our_repo = Path.cwd().resolve()
    tmp = Path(tempfile.mkdtemp(prefix="jdjs-sync-"))
    try:
        git(["init", "-q", "-b", "sync"], cwd=tmp)
        git(["config", "user.name", "JdjsModbus Sync"], cwd=tmp)
        git(["config", "user.email", "sync@jdjs.local"], cwd=tmp)
        up_url = f"https://github.com/{UPSTREAM_REPO}.git"
        git(["fetch", "-q", "--depth=1", up_url, f"refs/tags/{base_tag}:refs/up/base"], cwd=tmp)
        git(["fetch", "-q", "--depth=1", up_url, f"refs/tags/{new_tag}:refs/up/new"], cwd=tmp)
        git(["fetch", "-q", str(our_repo), "HEAD:refs/sync/ours"], cwd=tmp)

        base_commit = git_out(["commit-tree", "refs/up/base^{tree}", "-m", "base"], cwd=tmp).strip()
        theirs_commit = git_out(["commit-tree", "refs/up/new^{tree}", "-m", "theirs"], cwd=tmp).strip()
        ours_commit = git_out(["commit-tree", "refs/sync/ours^{tree}", "-m", "ours"], cwd=tmp).strip()

        safe_theirs_tree = sanitize_theirs_tree(tmp, "refs/up/new^{tree}", "refs/sync/ours^{tree}")
        safe_theirs = git_out(["commit-tree", safe_theirs_tree, "-m", "theirs-protected"], cwd=tmp).strip()

        m = git(["merge-tree", "--write-tree", "--merge-base", base_commit, ours_commit, safe_theirs],
                cwd=tmp, check=False)
        merge_out = m.stdout.decode("utf-8", "replace")
        if m.returncode not in (0, 1):
            raise RuntimeError("三方合并失败:\n" + merge_out[:1000])
        merge_tree = merge_out.splitlines()[0].strip()
        conflicts = parse_conflict_files(merge_out)

        decisions = []
        if conflicts:
            idx = tmp / "resolve.index"
            env = dict(os.environ, GIT_INDEX_FILE=str(idx))
            subprocess.run(["git", "read-tree", merge_tree], cwd=tmp, env=env, check=True,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            for path in conflicts:
                if any(path == p.rstrip("/") or path.startswith(p) for p in OURS_ON_CONFLICT_PREFIXES):
                    resolved = subprocess.check_output(
                        ["git", "cat-file", "blob", f"{ours_commit}:{path}"], cwd=tmp
                    ).decode("utf-8", "replace")
                    n_ours, n_theirs = -1, -1
                else:
                    blob = subprocess.check_output(["git", "cat-file", "blob", f"{merge_tree}:{path}"], cwd=tmp)
                    resolved, n_ours, n_theirs = resolve_conflict(blob.decode("utf-8", "replace"), path)
                mode = "100755" if path.endswith(".sh") else "100644"
                new_oid = subprocess.check_output(
                    ["git", "hash-object", "-w", "--stdin"], cwd=tmp, env=env,
                    input=resolved, text=True,
                ).strip()
                subprocess.run(["git", "update-index", "--add", "--cacheinfo", f"{mode},{new_oid},{path}"],
                               cwd=tmp, env=env, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                decisions.append((path, n_ours, n_theirs))
            merge_tree = subprocess.check_output(["git", "write-tree"], cwd=tmp, env=env, text=True).strip()

        merge_tree = brandify_tree(tmp, merge_tree)
        new_sha = git_out(["rev-parse", "refs/up/new^{commit}"], cwd=tmp).strip()
        final_commit = git_out(["commit-tree", merge_tree, "-m", "sync-result"], cwd=tmp).strip()
        git(["update-ref", "refs/sync/result", final_commit], cwd=tmp)
        git(["fetch", "-q", "--force", str(tmp), "refs/sync/result:refs/sync/result"], cwd=our_repo)
        final_tree = f"refs/sync/result^{{tree}}"
        ours_tree = git_out(["rev-parse", "HEAD^{tree}"], cwd=our_repo).strip()
        diff_stat = git_out(["diff", "--stat", ours_tree, final_tree], cwd=our_repo).strip()
        if not diff_stat:
            print(f"NO_CHANGES: 合并 {new_tag} 后与当前 main 代码无差异，仅推进基线")
            if not args.dry_run:
                BASE_FILE.write_text(f"{new_tag}\n{new_sha}\n", encoding="utf-8")
                gh_out = os.environ.get("GITHUB_OUTPUT")
                if gh_out:
                    with Path(gh_out).open("a", encoding="utf-8") as fh:
                        fh.write(f"updated=true\nnew_tag={new_tag}\n")
            return 0

        upstream_changed = git_out(
            ["diff", "--name-only", "refs/up/base^{tree}", "refs/up/new^{tree}"], cwd=tmp
        ).splitlines()
        review_files = [
            p for p in upstream_changed
            if is_protected(p) or any(p == q.rstrip("/") or p.startswith(q) for q in OURS_ON_CONFLICT_PREFIXES)
        ]

        print(f"SYNC_READY: {base_tag} ({base_sha[:8]}) -> {new_tag} ({new_sha[:8]})")
        print("--- 冲突逐块决策 ---")
        for path, n_ours, n_theirs in decisions:
            label = "整文件保留自有" if n_ours < 0 else f"保留自有 {n_ours} 块，采纳上游 {n_theirs} 块"
            print(f"  {path}: {label}")
        if review_files:
            print("--- 受保护 / 需人工复核的上游改动 ---")
            for path in review_files:
                print(f"  {path}")
        print("--- 变更摘要 ---")
        print(diff_stat)

        summary = [
            "## 上游自动同步",
            "",
            f"- 基线：`{base_tag}` ({base_sha[:8]})",
            f"- 上游：`{new_tag}` ({new_sha[:8]})",
            f"- 冲突文件：{len(decisions)} 个（按品牌标识与版本号逐块判定）",
            "",
            "| 冲突文件 | 保留自有块 | 采纳上游块 |",
            "|---|---:|---:|",
        ]
        for path, n_ours, n_theirs in decisions:
            if n_ours < 0:
                summary.append(f"| `{path}` | 整文件保留 | - |")
            else:
                summary.append(f"| `{path}` | {n_ours} | {n_theirs} |")
        if review_files:
            summary += ["", "### 受保护 / 需人工复核的上游改动", ""]
            summary += [f"- `{p}`" for p in review_files]
        summary += ["", "```", diff_stat, "```"]
        step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if step_summary:
            Path(step_summary).open("a", encoding="utf-8").write("\n".join(summary) + "\n")

        if args.dry_run:
            print("DRY_RUN: 未改动工作区")
            return 0

        git(["read-tree", "--reset", "-u", final_tree], cwd=our_repo)
        BASE_FILE.parent.mkdir(parents=True, exist_ok=True)
        BASE_FILE.write_text(f"{new_tag}\n{new_sha}\n", encoding="utf-8")
        gh_out = os.environ.get("GITHUB_OUTPUT")
        if gh_out:
            with Path(gh_out).open("a", encoding="utf-8") as fh:
                fh.write(f"updated=true\nnew_tag={new_tag}\n")
        print(f"APPLIED: 工作区已更新，基线推进到 {new_tag}")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"SYNC_ERROR: {exc}", file=sys.stderr)
        sys.exit(2)
