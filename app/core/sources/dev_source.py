"""app/sources/dev_source.py — 轻量 DevOps / Git 分支与改动监控微胶囊

本地高频极速数据源：
1. 自动检测当前工作区（或用户指定本地仓库）的 Git 分支名称与未提交改动状态；
2. 纯 Python 0 依赖极速解析 .git/HEAD 与轻量 status；
3. 产出标称微胶囊 Tile: git:branch（例如 🌿 master (+3)）；
4. 提供一键通过 Windows Terminal / PowerShell 唤起终端打开当前仓库能力。
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import shutil
import subprocess
from typing import Any

from app.core import config as config_mod
from app.core.tiles import make_tile

from . import SourceInfo, register

# Windows 进程静默标志（CREATE_NO_WINDOW）
CREATE_NO_WINDOW = 0x08000000


def find_git_root(start_path: Path | str | None = None) -> Path | None:
    """从起始路径开始递归向上查找包含 .git 的仓库根目录。"""
    if start_path is None:
        p = Path.cwd().resolve()
    else:
        p = Path(start_path).resolve()

    # 针对指向具体文件的情况
    if p.is_file():
        p = p.parent

    for cur in [p] + list(p.parents):
        git_dir = cur / ".git"
        if git_dir.exists():
            return cur
    return None


def read_git_head_branch(git_root: Path) -> str:
    """纯 Python 高速读取 .git/HEAD 分支名（耗时 < 1ms，无子进程开销）。"""
    git_marker = git_root / ".git"
    real_git_dir = git_marker

    # 支持 git worktree 或 submodule 中的 gitdir: 指针
    if git_marker.is_file():
        try:
            content = git_marker.read_text(encoding="utf-8").strip()
            if content.startswith("gitdir:"):
                target = content[7:].strip()
                real_git_dir = (git_root / target).resolve()
        except OSError:
            pass

    head_file = real_git_dir / "HEAD"
    if not head_file.exists():
        return "unknown"

    try:
        head_content = head_file.read_text(encoding="utf-8", errors="ignore").strip()
        if head_content.startswith("ref: refs/heads/"):
            return head_content[len("ref: refs/heads/"):].strip()
        if head_content.startswith("ref:"):
            return head_content.split("/")[-1].strip()
        # detached HEAD: 显示前 7 位 commit hash
        if len(head_content) >= 7:
            return head_content[:7]
        return head_content
    except OSError:
        return "unknown"


def get_git_dirty_count(git_root: Path, timeout: float = 1.5) -> int:
    """获取工作区未提交的文件变更数量（staged + unstaged + untracked）。

    使用轻量 git status --porcelain=v1 --untracked-files=normal 并强制带 CREATE_NO_WINDOW，
    避免展开大型未跟踪目录拖慢 I/O；若环境无 git 或超时则优雅降级为 0。
    """
    if not shutil.which("git"):
        return 0

    try:
        proc = subprocess.run(
            ["git", "status", "--porcelain=v1", "--untracked-files=normal"],
            cwd=str(git_root),
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
        if proc.returncode == 0:
            lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
            return len(lines)
    except (subprocess.SubprocessError, OSError):
        pass
    return 0


def open_repo_terminal(repo_path: str | Path) -> bool:
    """通过系统默认现代终端（优先 Windows Terminal，次选 PowerShell）打开仓库目录。"""
    p = Path(repo_path).resolve()
    if not p.exists():
        return False

    repo_str = str(p)
    # 1. 优先尝试 Windows Terminal (wt.exe)
    if shutil.which("wt"):
        try:
            subprocess.Popen(
                ["wt.exe", "-d", repo_str],
                creationflags=subprocess.DETACHED_PROCESS,
            )
            return True
        except OSError:
            pass

    # 2. 次选 PowerShell
    try:
        cmd = f"Set-Location -LiteralPath '{repo_str}'"
        subprocess.Popen(
            ["powershell.exe", "-NoExit", "-Command", cmd],
            creationflags=subprocess.CREATE_NEW_CONSOLE,
        )
        return True
    except OSError:
        pass

    # 3. 兜底系统 explorer
    try:
        os.startfile(repo_str)
        return True
    except OSError:
        return False


def resolve_dev_repo_entries(cfg: dict[str, Any]) -> tuple[bool, list[str]]:
    """解析用户配置的 Git 仓库列表，返回 (is_explicit_list, enabled_paths)。

    - 若配置了非空 repos 列表，仅返回其中 enabled=True 的路径（全部关闭时返回 (True, [])，不回退 cwd）；
    - 若未配置 repos 但提供了旧版 repoPath，自动视为单仓库；
    - 两者皆空时返回 (False, [])，由调用方按环境变量或当前工作目录自动探测。
    """
    src_cfg = (cfg.get("sources") or {}).get("dev") or {}
    raw_repos = src_cfg.get("repos")
    legacy_path = str(src_cfg.get("repoPath") or "").strip()

    if isinstance(raw_repos, list) and len(raw_repos) > 0:
        norm = config_mod.normalize_dev_repos(raw_repos, legacy_repo_path="")
        if norm:
            enabled = [r["path"] for r in norm if r.get("enabled", True)]
            return True, enabled

    if legacy_path:
        return True, [legacy_path]

    return False, []


def _make_standby_tile(repo_path: str = "", label: str = "🌿 待机 (未检测到仓库)", tile_id: str = "git:branch") -> dict[str, Any]:
    return make_tile(
        id=tile_id,
        source="dev",
        name="Git",
        ratio=1.0,
        center_text="Git",
        sub_text=label,
        color="#6B7280",
        kind="text",
        status="ok",
        repo_path=repo_path,
        repo_name=Path(repo_path).name if repo_path else "",
        branch="",
        dirty_count=0,
        pending=False,
    )


def _build_repo_tile(
    git_root: Path,
    branch: str,
    dirty_count: int,
    *,
    tile_id: str,
    pending: bool = False,
) -> dict[str, Any]:
    if pending:
        sub_text = f"🌿 {branch} (检测中)"
        ratio = 1.0
        color = "#6B7280"
    elif dirty_count == 0:
        sub_text = f"🌿 {branch} (clean)"
        ratio = 1.0
        color = "#10B981"  # Emerald 绿
    else:
        sub_text = f"🌿 {branch} (+{dirty_count})"
        ratio = max(0.2, min(1.0, 1.0 - dirty_count * 0.08))
        color = "#F59E0B" if dirty_count < 10 else "#EF4444"

    center_text = branch if len(branch) <= 12 else branch[:10] + "…"
    return make_tile(
        id=tile_id,
        source="dev",
        name="Git",
        ratio=ratio,
        center_text=center_text,
        sub_text=sub_text,
        color=color,
        kind="text",
        status="ok",
        repo_path=str(git_root),
        repo_name=git_root.name,
        branch=branch,
        dirty_count=dirty_count,
        pending=pending,
    )


def peek_dev_tiles(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """纯内存极速预读已启用仓库的 .git/HEAD 分支名（<1ms，零 git.exe 子进程）。

    用于悬浮窗首次弹出、后台 git status 尚未返回前先稳定渲染固定行数，彻底消除闪烁。
    """
    explicit, paths = resolve_dev_repo_entries(cfg)
    if explicit and not paths:
        return []

    candidates: list[Path | None] = []
    if paths:
        for p_str in paths:
            p = Path(p_str)
            if p.exists():
                candidates.append(p)
    else:
        env_path = os.environ.get("ANYBAR_DEV_REPO", "").strip()
        if env_path and Path(env_path).exists():
            candidates.append(Path(env_path))
        else:
            candidates.append(None)

    tiles: list[dict[str, Any]] = []
    seen_roots: set[str] = set()
    for cand in candidates:
        git_root = find_git_root(cand)
        if not git_root:
            continue
        norm_key = os.path.normcase(str(git_root))
        if norm_key in seen_roots:
            continue
        seen_roots.add(norm_key)
        branch = read_git_head_branch(git_root)
        tid = "git:branch" if not tiles else f"git:branch:{len(tiles)}"
        tiles.append(_build_repo_tile(git_root, branch, 0, tile_id=tid, pending=True))
    return tiles


@register(
    SourceInfo(
        id="dev",
        title="DevOps / Git 状态看板",
        description="支持多仓库分支与未提交修改监控，默认仅在悬浮窗打开时按需检测（零后台空耗）",
        kind="local",
        default_interval_sec=5,
        min_interval_sec=1,
        needs_credentials=False,
    )
)
def fetch_dev_tiles(cfg: dict[str, Any], timeout: float = 2.0) -> list[dict[str, Any]]:
    """抓取所有已启用的 Git 仓库分支与未提交改动数，多仓库自动并发并合并为单次返回。"""
    explicit, paths = resolve_dev_repo_entries(cfg)
    if explicit and not paths:
        return []

    # 1. 解析并去重所有有效 Git 根目录（保持用户配置顺序）
    raw_targets: list[tuple[str, Path | None]] = []
    if paths:
        for p_str in paths:
            p = Path(p_str)
            raw_targets.append((p_str, p if p.exists() else None))
    else:
        env_path = os.environ.get("ANYBAR_DEV_REPO", "").strip()
        if env_path and Path(env_path).exists():
            raw_targets.append((env_path, Path(env_path)))
        else:
            raw_targets.append(("", None))

    resolved_roots: list[Path] = []
    seen_roots: set[str] = set()
    for p_str, cand in raw_targets:
        if p_str and cand is None:
            continue
        git_root = find_git_root(cand)
        if not git_root:
            continue
        norm_key = os.path.normcase(str(git_root))
        if norm_key in seen_roots:
            continue
        seen_roots.add(norm_key)
        resolved_roots.append(git_root)

    if not resolved_roots:
        return [_make_standby_tile()]

    # 2. 单仓库直接查询；多仓库用有界线程池并行执行，汇总后单次返回防止浮窗多次重绘
    def _probe_one(idx_root: tuple[int, Path]) -> dict[str, Any]:
        idx, root = idx_root
        branch = read_git_head_branch(root)
        dirty_count = get_git_dirty_count(root, timeout=timeout)
        tid = "git:branch" if idx == 0 else f"git:branch:{idx}"
        return _build_repo_tile(root, branch, dirty_count, tile_id=tid, pending=False)

    if len(resolved_roots) == 1:
        return [_probe_one((0, resolved_roots[0]))]

    max_workers = min(4, len(resolved_roots))
    with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="anybar-git") as pool:
        return list(pool.map(_probe_one, enumerate(resolved_roots)))
