"""app/core/ai_icons.py — AI 快捷入口真实图标抓取、自定义导入与本地缓存服务

严格遵循核心层分层边界：不依赖 QtGui / QtWidgets，仅使用标准库与 PySide6.QtCore 信号。
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import shutil
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from . import config as config_mod
from .logger import get_logger

_log = get_logger("anybar.ai_icons", "sources.log")

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

_IMAGE_EXTS = (".png", ".ico", ".jpg", ".jpeg", ".webp", ".svg", ".bmp")
_LINK_ICON_RE = re.compile(
    r"""<link\b[^>]*rel=["'][^"']*icon[^"']*["'][^>]*>""",
    re.IGNORECASE,
)
_HREF_RE = re.compile(r"""href=["']([^"']+)["']""", re.IGNORECASE)


def icons_cache_dir() -> Path:
    return config_mod.CONFIG_DIR / "ai_icons"


def _safe_host_slug(url: str) -> str:
    clean = config_mod.normalize_ai_url(url)
    if not clean:
        return ""
    parsed = urllib.parse.urlparse(clean)
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return ""
    safe = re.sub(r"[^a-z0-9._-]", "_", host)
    return safe[:80]


def domain_cache_path(url: str) -> Path | None:
    """返回指定 URL 对应的本地真实 Favicon 缓存路径（优先 .png，其次 .ico/.svg）。"""
    slug = _safe_host_slug(url)
    if not slug:
        return None
    cache_dir = icons_cache_dir()
    for ext in (".png", ".svg", ".ico", ".jpg", ".webp"):
        cand = cache_dir / f"{slug}{ext}"
        if cand.is_file() and cand.stat().st_size >= 32:
            return cand
    return cache_dir / f"{slug}.png"


def resolve_icon_file(link: dict) -> Path | None:
    """解析 AI 入口应使用的本地图标文件：用户自定义 iconPath 优先，其次缓存的官网真实图标。"""
    if not isinstance(link, dict):
        return None
    custom = str(link.get("iconPath", "") or "").strip()
    if custom:
        p = Path(custom)
        if not p.is_absolute():
            p = config_mod.CONFIG_DIR / custom
        if p.is_file() and p.stat().st_size > 0:
            return p
    url = str(link.get("url", "") or "").strip()
    cached = domain_cache_path(url)
    if cached is not None and cached.is_file() and cached.stat().st_size >= 32:
        return cached
    return None


def _detect_image_ext(data: bytes, content_type: str = "") -> str:
    """校验下载字节是否为合法图片并返回推荐扩展名，拒绝 HTML 404 页面等伪响应。"""
    if not data or len(data) < 32:
        return ""
    head = data[:32]
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if head.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if head.startswith(b"\x00\x00\x01\x00") or head.startswith(b"\x00\x00\x02\x00"):
        return ".ico"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return ".webp"
    if head.startswith(b"GIF87a") or head.startswith(b"GIF89a"):
        return ".png"
    stripped = data[:512].lstrip()
    if stripped.startswith(b"<svg") or (b"<svg" in stripped and b"http://www.w3.org/2000/svg" in data[:1024]):
        return ".svg"
    ct = (content_type or "").lower()
    if "svg" in ct and b"<svg" in data[:2048]:
        return ".svg"
    return ""


def _normalize_image_bytes(data: bytes, ext: str, target_px: int = 96) -> tuple[bytes, str]:
    """若环境有 Pillow，将位图/ICO 规范化为高清透明 PNG，保证打包后 Qt 100% 原生加载。"""
    if ext == ".svg":
        return data, ".svg"
    try:
        from PIL import Image

        with Image.open(io.BytesIO(data)) as im:
            im.load()
            w, h = im.size
            if w < 12 or h < 12:
                return b"", ""
            rgba = im.convert("RGBA")
            if max(w, h) > target_px:
                rgba.thumbnail((target_px, target_px), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            rgba.save(buf, format="PNG", optimize=True)
            return buf.getvalue(), ".png"
    except Exception:
        # 无 Pillow 或解码异常时直接保留合法原始图片字节
        return data, ext


def _http_get(url: str, timeout: float = 4.0, max_bytes: int = 512_000) -> tuple[bytes, str]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": _USER_AGENT,
            "Accept": "image/png,image/svg+xml,image/webp,image/x-icon,image/*,*/*;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        ct = str(resp.headers.get("Content-Type", "") or "")
        return resp.read(max_bytes), ct


def _extract_html_icon_urls(page_url: str, timeout: float = 3.5) -> list[str]:
    """抓取目标网页头部前 48KB，解析 <link rel="icon"/"apple-touch-icon"> 图标地址。"""
    try:
        raw, ct = _http_get(page_url, timeout=timeout, max_bytes=49_152)
        if "html" not in ct.lower() and b"<html" not in raw[:512].lower():
            return []
        html = raw.decode("utf-8", errors="ignore")
    except Exception:
        return []

    found: list[str] = []
    for tag in _LINK_ICON_RE.findall(html):
        m = _HREF_RE.search(tag)
        if not m:
            continue
        href = m.group(1).strip()
        if not href or href.startswith("data:"):
            continue
        abs_url = urllib.parse.urljoin(page_url, href)
        if abs_url not in found:
            found.append(abs_url)
    return found[:4]


def fetch_favicon_for_url(url: str, force: bool = False, timeout: float = 4.0) -> Path | None:
    """从网络获取指定网站的真实高清官方图标并缓存到 data/ai_icons/。"""
    clean = config_mod.normalize_ai_url(url)
    if not clean:
        return None
    slug = _safe_host_slug(clean)
    if not slug:
        return None

    cache_dir = icons_cache_dir()
    existing = domain_cache_path(clean)
    if not force and existing is not None and existing.is_file() and existing.stat().st_size >= 32:
        return existing

    parsed = urllib.parse.urlparse(clean)
    host = parsed.hostname or ""
    scheme = parsed.scheme or "https"
    origin = f"{scheme}://{host}"

    candidates: list[str] = [
        f"https://www.google.com/s2/favicons?domain={urllib.parse.quote(host)}&sz=128",
        f"https://favicon.im/{urllib.parse.quote(host)}?larger=true",
        f"{origin}/apple-touch-icon.png",
        f"{origin}/favicon.ico",
        f"https://icons.duckduckgo.com/ip3/{urllib.parse.quote(host)}.ico",
    ]

    def _try_candidates(urls: list[str]) -> tuple[bytes, str]:
        for cand in urls:
            try:
                raw, ct = _http_get(cand, timeout=timeout)
                ext = _detect_image_ext(raw, ct)
                if not ext:
                    continue
                norm_bytes, norm_ext = _normalize_image_bytes(raw, ext)
                if norm_bytes and norm_ext:
                    return norm_bytes, norm_ext
            except Exception:
                continue
        return b"", ""

    img_bytes, img_ext = _try_candidates(candidates)
    if not img_bytes:
        html_icons = _extract_html_icon_urls(clean, timeout=min(timeout, 3.5))
        if html_icons:
            img_bytes, img_ext = _try_candidates(html_icons)
    if not img_bytes or not img_ext:
        return None

    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        # 清理同域名旧扩展名缓存，避免新旧冲突
        for old_ext in (".png", ".svg", ".ico", ".jpg", ".webp"):
            old_p = cache_dir / f"{slug}{old_ext}"
            if old_p.exists() and old_ext != img_ext:
                try:
                    old_p.unlink()
                except OSError:
                    pass
        target = cache_dir / f"{slug}{img_ext}"
        tmp = cache_dir / f"{slug}{img_ext}.tmp.{os.getpid()}"
        tmp.write_bytes(img_bytes)
        tmp.replace(target)
        return target
    except OSError as exc:
        _log.debug("save ai favicon failed for %s: %s", host, exc)
        return None


def import_custom_icon(src_path: str, link_id: str = "") -> str:
    """将用户选择的本地图标文件导入到 data/ai_icons/ 并返回可持久化的绝对路径。"""
    src = Path(str(src_path or "").strip())
    if not src.is_file():
        return ""
    raw = src.read_bytes()
    ext = src.suffix.lower()
    if ext not in _IMAGE_EXTS:
        ext = _detect_image_ext(raw)
    if not ext:
        return ""

    cache_dir = icons_cache_dir()
    cache_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha1(raw).hexdigest()[:10]
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", str(link_id or "custom"))[:24] or "custom"

    if ext == ".svg":
        dst = cache_dir / f"custom_{safe_id}_{digest}.svg"
        shutil.copyfile(src, dst)
        return str(dst)

    norm_bytes, norm_ext = _normalize_image_bytes(raw, ext, target_px=128)
    if not norm_bytes:
        norm_bytes, norm_ext = raw, ext
    dst = cache_dir / f"custom_{safe_id}_{digest}{norm_ext}"
    dst.write_bytes(norm_bytes)
    return str(dst)


class AiIconService(QObject):
    """后台异步图标抓取服务：不阻塞主线程，每个真实图标落盘后通过 Signal 通知 UI 刷新。"""

    icon_ready = Signal(str)  # url

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._lock = threading.Lock()
        self._in_flight: set[str] = set()

    def ensure_links(self, links: list[dict], force: bool = False) -> None:
        """为所有未缓存的 AI 入口启动后台抓取线程。"""
        todo: list[str] = []
        for item in links or []:
            if not isinstance(item, dict):
                continue
            if not force and resolve_icon_file(item) is not None:
                continue
            url = config_mod.normalize_ai_url(item.get("url", ""))
            if not url:
                continue
            slug = _safe_host_slug(url)
            if not slug:
                continue
            with self._lock:
                if slug in self._in_flight:
                    continue
                self._in_flight.add(slug)
            todo.append(url)

        for url in todo:
            threading.Thread(
                target=self._worker,
                args=(url, force),
                daemon=True,
            ).start()

    def _worker(self, url: str, force: bool) -> None:
        slug = _safe_host_slug(url)
        try:
            path = fetch_favicon_for_url(url, force=force)
            if path is not None:
                try:
                    self.icon_ready.emit(url)
                except RuntimeError:
                    pass
        finally:
            with self._lock:
                self._in_flight.discard(slug)


_SINGLETON: AiIconService | None = None


def get_ai_icon_service() -> AiIconService:
    global _SINGLETON
    if _SINGLETON is None:
        _SINGLETON = AiIconService()
    return _SINGLETON
