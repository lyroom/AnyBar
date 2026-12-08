"""tests/test_dev_source.py — DevOps / Git 状态微胶囊数据源单元测试。"""

from pathlib import Path
import pytest

from app.core.sources import dev_source, get_source


def test_dev_source_registration():
    reg = get_source("dev")
    assert reg is not None
    assert reg.info.id == "dev"
    assert reg.info.kind == "local"
    assert reg.info.default_interval_sec == 5
    assert reg.info.needs_credentials is False


def test_find_git_root(tmp_path):
    repo_dir = tmp_path / "my_project"
    sub_dir = repo_dir / "src" / "deep" / "pkg"
    sub_dir.mkdir(parents=True, exist_ok=True)
    (repo_dir / ".git").mkdir(parents=True, exist_ok=True)

    found = dev_source.find_git_root(sub_dir)
    assert found == repo_dir.resolve()

    not_repo = tmp_path / "other"
    not_repo.mkdir()
    assert dev_source.find_git_root(not_repo) is None


def test_read_git_head_branch_ref(tmp_path):
    repo_dir = tmp_path / "repo"
    git_dir = repo_dir / ".git"
    git_dir.mkdir(parents=True, exist_ok=True)
    head_file = git_dir / "HEAD"
    head_file.write_text("ref: refs/heads/feature/phase-2-ai\n", encoding="utf-8")

    branch = dev_source.read_git_head_branch(repo_dir)
    assert branch == "feature/phase-2-ai"


def test_read_git_head_branch_detached(tmp_path):
    repo_dir = tmp_path / "repo"
    git_dir = repo_dir / ".git"
    git_dir.mkdir(parents=True, exist_ok=True)
    head_file = git_dir / "HEAD"
    head_file.write_text("a1b2c3d4e5f6789012345678901234567890abcd\n", encoding="utf-8")

    branch = dev_source.read_git_head_branch(repo_dir)
    assert branch == "a1b2c3d"


def test_fetch_dev_tiles_clean(tmp_path, monkeypatch):
    repo_dir = tmp_path / "repo"
    git_dir = repo_dir / ".git"
    git_dir.mkdir(parents=True, exist_ok=True)
    (git_dir / "HEAD").write_text("ref: refs/heads/master\n", encoding="utf-8")

    monkeypatch.setattr(dev_source, "get_git_dirty_count", lambda root, timeout=1.5: 0)

    cfg = {"sources": {"dev": {"repoPath": str(repo_dir)}}}
    tiles = dev_source.fetch_dev_tiles(cfg)

    assert len(tiles) == 1
    t = tiles[0]
    assert t["id"] == "git:branch"
    assert t["source"] == "dev"
    assert t["name"] == "Git"
    assert t["center_text"] == "master"
    assert t["sub_text"] == "🌿 master (clean)"
    assert t["ratio"] == 1.0
    assert t["dirty_count"] == 0
    assert t["repo_path"] == str(repo_dir.resolve())


def test_fetch_dev_tiles_dirty(tmp_path, monkeypatch):
    repo_dir = tmp_path / "repo"
    git_dir = repo_dir / ".git"
    git_dir.mkdir(parents=True, exist_ok=True)
    (git_dir / "HEAD").write_text("ref: refs/heads/dev-branch\n", encoding="utf-8")

    monkeypatch.setattr(dev_source, "get_git_dirty_count", lambda root, timeout=1.5: 3)

    cfg = {"sources": {"dev": {"repoPath": str(repo_dir)}}}
    tiles = dev_source.fetch_dev_tiles(cfg)

    assert len(tiles) == 1
    t = tiles[0]
    assert t["id"] == "git:branch"
    assert t["sub_text"] == "🌿 dev-branch (+3)"
    assert t["dirty_count"] == 3


def test_fetch_dev_tiles_not_in_repo(tmp_path):
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    cfg = {"sources": {"dev": {"repoPath": str(empty_dir)}}}
    tiles = dev_source.fetch_dev_tiles(cfg)
    assert len(tiles) == 1
    assert "未检测到仓库" in tiles[0]["sub_text"]


def test_open_repo_terminal_invalid_path():
    assert dev_source.open_repo_terminal("Z:/non_existent_path_xyz") is False


def _make_fake_repo(base: Path, name: str, branch: str) -> Path:
    repo = base / name
    git_dir = repo / ".git"
    git_dir.mkdir(parents=True, exist_ok=True)
    (git_dir / "HEAD").write_text(f"ref: refs/heads/{branch}\n", encoding="utf-8")
    return repo


def test_config_dev_repos_migration_and_roundtrip(tmp_path, monkeypatch):
    import json
    from app.core import config as config_mod

    monkeypatch.setattr(config_mod, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config_mod, "CONFIG_FILE", tmp_path / "config.json")

    # 1. 旧版仅有 repoPath 时自动迁移为 repos 列表，且默认开启按需检测
    (tmp_path / "config.json").write_text(
        json.dumps({"sources": {"dev": {"enabled": True, "intervalSec": 8, "repoPath": "D:/OldRepo"}}}),
        encoding="utf-8",
    )
    cfg = config_mod.load_config()
    dev_cfg = cfg["sources"]["dev"]
    assert dev_cfg["refreshOnHoverOnly"] is True
    assert dev_cfg["repos"] == [{"path": "D:/OldRepo", "enabled": True}]
    assert dev_cfg["repoPath"] == "D:/OldRepo"

    # 2. 多仓库去重、独立开关与落盘回读
    dev_cfg["refreshOnHoverOnly"] = False
    dev_cfg["repos"] = [
        {"path": "D:/RepoA", "enabled": True},
        {"path": "d:\\repoa\\", "enabled": False},  # 大小写/分隔符重复应被去重
        {"path": "E:/RepoB", "enabled": False},
    ]
    config_mod.save_config(cfg)
    reloaded = config_mod.load_config()["sources"]["dev"]
    assert reloaded["refreshOnHoverOnly"] is False
    assert reloaded["repos"] == [
        {"path": "D:/RepoA", "enabled": True},
        {"path": "E:/RepoB", "enabled": False},
    ]


def test_fetch_dev_tiles_multi_repo_enabled_filter_and_all_disabled(tmp_path, monkeypatch):
    r_a = _make_fake_repo(tmp_path, "alpha", "main")
    r_b = _make_fake_repo(tmp_path, "beta", "dev")
    r_c = _make_fake_repo(tmp_path, "gamma", "release")

    counts = {r_a.resolve(): 0, r_b.resolve(): 9, r_c.resolve(): 4}
    monkeypatch.setattr(dev_source, "get_git_dirty_count", lambda root, timeout=1.5: counts[root.resolve()])

    cfg = {
        "sources": {
            "dev": {
                "enabled": True,
                "repos": [
                    {"path": str(r_a), "enabled": True},
                    {"path": str(r_b), "enabled": False},
                    {"path": str(r_c), "enabled": True},
                ],
            }
        }
    }
    tiles = dev_source.fetch_dev_tiles(cfg)
    assert len(tiles) == 2
    assert [t["repo_name"] for t in tiles] == ["alpha", "gamma"]
    assert [t["branch"] for t in tiles] == ["main", "release"]
    assert [t["dirty_count"] for t in tiles] == [0, 4]
    assert [t["id"] for t in tiles] == ["git:branch", "git:branch:1"]

    # 全部仓库关闭时返回空列表，不回退到 cwd
    cfg["sources"]["dev"]["repos"] = [
        {"path": str(r_a), "enabled": False},
        {"path": str(r_c), "enabled": False},
    ]
    assert dev_source.fetch_dev_tiles(cfg) == []


def test_peek_dev_tiles_zero_subprocess(tmp_path, monkeypatch):
    r_a = _make_fake_repo(tmp_path, "alpha", "feat/multi")
    r_b = _make_fake_repo(tmp_path, "beta", "main")

    def _forbid(*_a, **_kw):
        raise AssertionError("peek_dev_tiles 不得启动 git 子进程")

    monkeypatch.setattr(dev_source.subprocess, "run", _forbid)
    cfg = {
        "sources": {
            "dev": {
                "repos": [
                    {"path": str(r_a), "enabled": True},
                    {"path": str(r_b), "enabled": True},
                ]
            }
        }
    }
    tiles = dev_source.peek_dev_tiles(cfg)
    assert len(tiles) == 2
    assert [t["branch"] for t in tiles] == ["feat/multi", "main"]
    assert all(t["pending"] is True for t in tiles)


def test_source_service_dev_on_demand_and_cooldown(qapp, monkeypatch):
    import copy
    from app.core import config as config_mod
    from app.core.source_service import SourceService, compute_due_sources

    refreshed: list[str] = []

    def _fake_async(self, reg):
        refreshed.append(reg.info.id)
        with self._lock:
            self._busy_sources.discard(reg.info.id)

    monkeypatch.setattr(SourceService, "_run_source_async", _fake_async)
    cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
    cfg["sources"]["dev"]["refreshOnHoverOnly"] = True
    cfg["sources"]["dev"]["intervalSec"] = 10

    svc = SourceService(cfg)
    try:
        # 1. 按需模式下，定时调度器不主动轮询 dev（零后台 git.exe 启动）
        assert svc._schedules["dev"]["on_demand"] is True
        assert "dev" not in compute_due_sources(svc._schedules, 10**12)
        assert "dev" not in refreshed

        # 2. 悬浮窗首次打开按需触发 -> 立即执行；冷却期内再次触发被节流；force=True 可强制刷新
        assert svc.refresh_if_stale("dev", force=False) is True
        assert svc.refresh_if_stale("dev", force=False) is False
        assert svc.refresh_if_stale("dev", force=True) is True

        # 3. 切到胶囊模式且槽位使用 dev 时，自动恢复后台轮询
        cfg["style"]["displayMode"] = "capsule"
        cfg["style"]["capsuleLeft"] = "dev"
        svc.configure(cfg)
        assert svc._schedules["dev"]["on_demand"] is False
    finally:
        svc.shutdown()


def test_dev_card_multi_repo_zero_flicker_and_manual_refresh(qapp, tmp_path, monkeypatch):
    import copy
    from app.core import config as config_mod
    from app.gui.hover_panel import HoverPanel

    r_a = _make_fake_repo(tmp_path, "proj_a", "main")
    r_b = _make_fake_repo(tmp_path, "proj_b", "dev")

    cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
    cfg["panelCards"] = [{"id": "dev", "enabled": True}]
    cfg["sources"]["dev"]["enabled"] = True
    cfg["sources"]["dev"]["repos"] = [
        {"path": str(r_a), "enabled": True},
        {"path": str(r_b), "enabled": True},
    ]

    panel = HoverPanel()
    try:
        panel._cfg = cfg
        panel._build_shell()
        # 尚未有 dev 轮询结果时，build() 应基于 peek_dev_tiles 立刻渲染出固定 2 行占位
        panel._render()
        assert panel._dev_card is not None
        assert len(panel._dev_widgets["rows"]) == 2
        assert panel._dev_widgets["rows"][0]["status"].text() == "检测中..."
        assert panel._dev_widgets["rows"][1]["status"].text() == "检测中..."

        # 模拟后台并发查询返回：必须走原位刷新，0 次整窗 _render、0 次 _fixup_height
        panel.setVisible(True)
        rerenders = [0]
        fixups = [0]
        monkeypatch.setattr(panel, "_render", lambda: rerenders.__setitem__(0, rerenders[0] + 1))
        monkeypatch.setattr(panel, "_fixup_height", lambda **_kw: fixups.__setitem__(0, fixups[0] + 1))

        monkeypatch.setattr(
            dev_source,
            "get_git_dirty_count",
            lambda root, timeout=1.5: 0 if root.resolve() == r_a.resolve() else 4,
        )
        tiles = dev_source.fetch_dev_tiles(cfg)
        panel.set_source_tiles("dev", tiles)

        assert rerenders[0] == 0
        assert fixups[0] == 0
        assert panel._dev_widgets["rows"][0]["status"].text() == "整洁"
        assert "+4" in panel._dev_widgets["rows"][1]["status"].text()

        # 点击右上角「刷新」按钮发出强制刷新信号
        forced: list[bool] = []
        panel.dev_refresh_requested.connect(forced.append)
        panel._dev_widgets["refresh_btn"].click()
        assert forced == [True]
    finally:
        panel.close_now()
        panel.deleteLater()


def test_settings_plugins_page_multi_repo_crud(qapp):
    import copy
    from app.core import config as config_mod
    from app.gui.settings import SettingsDialog

    cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
    cfg["sources"]["dev"]["refreshOnHoverOnly"] = True
    cfg["sources"]["dev"]["repos"] = [
        {"path": "D:/RepoOne", "enabled": True},
        {"path": "E:/RepoTwo", "enabled": False},
    ]

    dlg = SettingsDialog(None, cfg)
    try:
        dev_w = dlg._source_widgets["dev"]
        assert dev_w["refreshOnHoverOnly"].isChecked() is True
        assert len(dev_w["repos"]) == 2
        assert dev_w["repos"][0]["path"].text() == "D:/RepoOne"
        assert dev_w["repos"][0]["enabled"].isChecked() is True
        assert dev_w["repos"][1]["path"].text() == "E:/RepoTwo"
        assert dev_w["repos"][1]["enabled"].isChecked() is False

        # 新增第 3 个仓库并切换按需检测开关
        row3 = dlg._plugins_page.add_dev_repo_row({"path": "F:/RepoThree", "enabled": True})
        assert row3["path"].text() == "F:/RepoThree"
        dev_w["refreshOnHoverOnly"].setChecked(False)
        dlg._collect_config()

        saved_dev = dlg._cfg["sources"]["dev"]
        assert saved_dev["refreshOnHoverOnly"] is False
        assert saved_dev["repos"] == [
            {"path": "D:/RepoOne", "enabled": True},
            {"path": "E:/RepoTwo", "enabled": False},
            {"path": "F:/RepoThree", "enabled": True},
        ]
        assert saved_dev["repoPath"] == "D:/RepoOne"
    finally:
        dlg.done(0)
        dlg.deleteLater()
