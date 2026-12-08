"""app/gui/hover_panel/cards/dev_card.py — 开发者多仓库 Git 工作区状态卡片（原位零闪烁更新与快捷终端）"""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget

from app.core.sources import dev_source
from app.core.sources.dev_source import open_repo_terminal
from app.styles import qss_engine, tokens

from ..primitives import (
    Badge,
    TierCard,
    apply_label_color,
    make_card_header,
    make_ghost_link,
    make_label,
    make_transparent_widget,
)
from .base import BasePanelCard, PanelCardContext


def _extract_valid_dev_tiles(ctx: PanelCardContext) -> list[dict]:
    """解析要展示的有效 Git 仓库条目：未拉取过时用纯内存 .git/HEAD 预读占位，避免首次弹出闪烁。"""
    if "dev" in ctx.source_tiles:
        raw_tiles = list(ctx.source_tiles.get("dev") or [])
    else:
        raw_tiles = dev_source.peek_dev_tiles(ctx.cfg)
    out: list[dict] = []
    for tile in raw_tiles:
        if not isinstance(tile, dict):
            continue
        branch = str(tile.get("branch") or "").strip()
        repo_path = str(tile.get("repo_path") or "").strip()
        if not repo_path and not branch:
            continue
        out.append(tile)
    return out


def _status_presentation(dirty_count: int, pending: bool, multi: bool, t: tokens.ThemeTokens) -> tuple[str, str, str]:
    if pending:
        return "检测中...", t.text_muted, "muted"
    if dirty_count == 0:
        return ("整洁" if multi else "工作区整洁"), t.text_muted, "muted"
    color = t.warn if dirty_count < 10 else t.danger
    role = "warn" if dirty_count < 10 else "danger"
    text = f"+{dirty_count} 改动" if multi else f"{dirty_count} 个未提交修改"
    return text, color, role


def _row_key(tile: dict, idx: int) -> str:
    rp = str(tile.get("repo_path") or "").strip()
    if rp:
        return os.path.normcase(os.path.normpath(rp))
    return str(tile.get("id") or f"row:{idx}")


class DevPanelCard(BasePanelCard):
    """Git 多仓库状态卡片控制器：高内聚管理多仓分支、改动计数、按需手动刷新与原位无闪烁更新。"""

    card_id = "dev"
    source_ids = ("dev",)

    def __init__(self) -> None:
        self.card: QWidget | None = None
        self.widgets: dict = {}

    def reset(self) -> None:
        self.card = None
        self.widgets = {}

    def build(self, ctx: PanelCardContext) -> QWidget | None:
        src_cfg = ctx.cfg.get("sources") or {}
        if not src_cfg.get("dev", {}).get("enabled", True):
            return None
        valid_tiles = _extract_valid_dev_tiles(ctx)
        if not valid_tiles:
            return None

        dark, scale = ctx.dark, ctx.scale
        t = tokens.get_tokens(dark)
        sp = lambda v, lo=1: tokens.spx(v, scale, lo=lo)
        multi = len(valid_tiles) > 1

        card = TierCard(dark, scale)
        v = QVBoxLayout(card)
        v.setContentsMargins(sp(14, 10), sp(10, 7), sp(14, 10), sp(10, 7))
        v.setSpacing(sp(6, 4))

        refresh_btn = make_ghost_link("刷新", scale, weight=600, hover_tone="accent", px=10.5)
        refresh_btn.setToolTip("立即检测所有已启用 Git 仓库状态")
        refresh_btn.clicked.connect(lambda _c=False, p=ctx.panel: p.dev_refresh_requested.emit(True))

        max_dirty = max((int(tile.get("dirty_count", 0)) for tile in valid_tiles), default=0)
        all_pending = all(bool(tile.get("pending", False)) for tile in valid_tiles)
        if all_pending:
            dot_color = t.text_muted
        elif max_dirty == 0:
            dot_color = t.ok_solid
        elif max_dirty < 10:
            dot_color = t.warn_solid
        else:
            dot_color = t.danger_solid

        title = f"Git 状态 · {len(valid_tiles)}" if multi else "Git 状态"
        v.addWidget(make_card_header("git", dot_color, title, refresh_btn, dark, scale))

        row_entries: list[dict] = []
        row_keys: list[str] = []
        for idx, tile in enumerate(valid_tiles):
            if idx > 0:
                div = QFrame(card)
                div.setFixedHeight(1)
                qss_engine.set_role(div, "divider", polish=False)
                v.addWidget(div)

            branch = str(tile.get("branch") or tile.get("center_text") or "").strip()
            repo_path = str(tile.get("repo_path") or "").strip()
            dirty_count = int(tile.get("dirty_count", 0))
            pending = bool(tile.get("pending", False))
            repo_name = str(tile.get("repo_name") or (Path(repo_path).name if repo_path else ""))

            row_w = make_transparent_widget(card)
            ch = QHBoxLayout(row_w)
            ch.setContentsMargins(sp(2, 2), sp(2, 1) if multi else 0, sp(2, 2), sp(2, 1) if multi else 0)
            ch.setSpacing(sp(7, 5))

            repo_lbl = make_label(repo_name, 11 * scale, t.text, 600, mono=True, role="primary")
            if repo_path:
                repo_lbl.setToolTip(repo_path)
            ch.addWidget(repo_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
            repo_lbl.setVisible(bool(repo_name))

            branch_badge = Badge(
                branch or "HEAD",
                t.ok,
                t.ok_soft,
                scale,
                radius=tokens.RADIUS["badge"],
                weight=700,
                tone="ok",
            )
            ch.addWidget(branch_badge, 0, Qt.AlignmentFlag.AlignVCenter)

            status_txt, status_color, status_role = _status_presentation(dirty_count, pending, multi, t)
            status_lbl = make_label(status_txt, 10.5 * scale, status_color, 600, role=status_role)
            status_lbl.setProperty("_lastColor", status_color)
            ch.addWidget(status_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
            ch.addStretch(1)

            term_btn = make_ghost_link("终端 ↗", scale, weight=600, hover_tone="accent", px=10.5)
            if repo_path:
                term_btn.setToolTip(f"在终端中打开 {repo_path}")

            row_dict = {
                "branch": branch_badge,
                "status": status_lbl,
                "repo": repo_lbl,
                "term_btn": term_btn,
                "repo_path": repo_path,
            }
            term_btn.clicked.connect(lambda _c=False, rd=row_dict: open_repo_terminal(rd.get("repo_path", "")))
            ch.addWidget(term_btn, 0, Qt.AlignmentFlag.AlignVCenter)
            term_btn.setVisible(bool(repo_path))
            v.addWidget(row_w)

            row_entries.append(row_dict)
            row_keys.append(_row_key(tile, idx))

        self.card = card
        first = row_entries[0]
        self.widgets = {
            "branch": first["branch"],
            "status": first["status"],
            "repo": first["repo"],
            "repo_path": first["repo_path"],
            "refresh_btn": refresh_btn,
            "rows": row_entries,
            "row_keys": tuple(row_keys),
            "multi": multi,
        }
        return card

    def try_update_inplace(self, source_id: str, ctx: PanelCardContext) -> bool:
        if source_id != "dev" or self.card is None or self.card.parent() is None or not self.widgets:
            return False
        valid_tiles = _extract_valid_dev_tiles(ctx)
        if not valid_tiles:
            return False
        rows: list[dict] = self.widgets.get("rows") or []
        if len(valid_tiles) != len(rows):
            return False
        new_keys = tuple(_row_key(tile, idx) for idx, tile in enumerate(valid_tiles))
        if new_keys != self.widgets.get("row_keys"):
            return False

        t = tokens.get_tokens(ctx.dark)
        multi = bool(self.widgets.get("multi", len(rows) > 1))
        for tile, rd in zip(valid_tiles, rows):
            branch = str(tile.get("branch") or tile.get("center_text") or "").strip() or "HEAD"
            repo_path = str(tile.get("repo_path") or "").strip()
            dirty_count = int(tile.get("dirty_count", 0))
            pending = bool(tile.get("pending", False))
            repo_name = str(tile.get("repo_name") or (Path(repo_path).name if repo_path else ""))

            branch_badge = rd.get("branch")
            if branch_badge is not None and branch_badge.text() != branch:
                branch_badge.setText(branch)

            status_lbl = rd.get("status")
            if status_lbl is not None:
                status_txt, status_color, status_role = _status_presentation(dirty_count, pending, multi, t)
                if status_lbl.text() != status_txt:
                    status_lbl.setText(status_txt)
                if status_lbl.property("_lastColor") != status_color:
                    status_lbl.setProperty("_lastColor", status_color)
                    apply_label_color(status_lbl, status_color, role=status_role)

            repo_lbl = rd.get("repo")
            if repo_lbl is not None:
                if repo_lbl.text() != repo_name:
                    repo_lbl.setText(repo_name)
                repo_lbl.setVisible(bool(repo_name))
                if repo_path:
                    repo_lbl.setToolTip(repo_path)

            term_btn = rd.get("term_btn")
            if term_btn is not None:
                term_btn.setVisible(bool(repo_path))
                if repo_path:
                    term_btn.setToolTip(f"在终端中打开 {repo_path}")

            rd["repo_path"] = repo_path

        self.widgets["repo_path"] = rows[0]["repo_path"]
        return True
