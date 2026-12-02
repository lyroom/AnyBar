"""app/styles/icons.py — AnyBar Apple SF Symbols 分层矢量图标库

全套 54 个图标按 Apple SF Symbols 光学规范设计：
- 16×16 逻辑画布，默认 1.65px 圆润几何笔触（RoundCap + RoundJoin），在 100%~200% DPI 均锐利饱满；
- 分层双色（Hierarchical）工艺：主体容器叠加 20%~28% 半透明同色内填，搭配 100% 实色关键锚点与清晰轮廓，
  呈现原生 macOS / iOS 系统符号的立体层次与辨识度；
- 应用图标采用 macOS Sequoia 连续曲率超椭圆（Squircle）与顶部光学高光工艺。
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from . import tokens


# ── SF Symbols 分层着色原语 ─────────────────────────────────────────────────

def _tint_color(p: QPainter, alpha: float = 0.22) -> QColor:
    """从当前画笔提取柔和半透明分层填充色（模拟 SF Symbols Hierarchical Secondary 层）。"""
    c = QColor(p.pen().color())
    c.setAlphaF(max(0.0, min(1.0, c.alphaF() * float(alpha))))
    return c


def _fill_tint(p: QPainter, path_or_fn, alpha: float = 0.22) -> None:
    """以无描边柔和分层色填充指定 QPainterPath 或绘制回调。"""
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_tint_color(p, alpha))
    if isinstance(path_or_fn, QPainterPath):
        p.drawPath(path_or_fn)
    else:
        path_or_fn(p)
    p.restore()


def _fill_solid(p: QPainter, path_or_fn) -> None:
    """以当前主色无描边实心填充关键锚点。"""
    p.save()
    c = QColor(p.pen().color())
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    if isinstance(path_or_fn, QPainterPath):
        p.drawPath(path_or_fn)
    else:
        path_or_fn(p)
    p.restore()


def _squircle_path(rect: QRectF, ratio: float = 0.225) -> QPainterPath:
    """构造近似 Apple 连续曲率超椭圆（Squircle）轮廓路径。"""
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    r = min(w, h) * ratio
    k = r * 1.28  # 连续曲率控制臂拉长，消除圆弧-直线硬折角
    c = r * 0.44
    path = QPainterPath()
    path.moveTo(x + k, y)
    path.lineTo(x + w - k, y)
    path.cubicTo(x + w - c, y, x + w, y + c, x + w, y + k)
    path.lineTo(x + w, y + h - k)
    path.cubicTo(x + w, y + h - c, x + w - c, y + h, x + w - k, y + h)
    path.lineTo(x + k, y + h)
    path.cubicTo(x + c, y + h, x, y + h - c, x, y + h - k)
    path.lineTo(x, y + k)
    path.cubicTo(x, y + c, x + c, y, x + k, y)
    path.closeSubpath()
    return path


# ── 基础 16×16 Apple SF Symbols 风格矢量画笔（逻辑坐标 0..16） ───────────────

def _ic_pause(p: QPainter):
    """SF pause.fill：两枚饱满圆角胶囊竖条。"""
    _fill_solid(p, lambda g: (
        g.drawRoundedRect(QRectF(4.0, 3.2, 2.9, 9.6), 1.35, 1.35),
        g.drawRoundedRect(QRectF(9.1, 3.2, 2.9, 9.6), 1.35, 1.35),
    ))


def _ic_play(p: QPainter):
    """SF play.fill：圆角柔顺播放三角。"""
    path = QPainterPath()
    path.moveTo(5.0, 3.6)
    path.quadTo(4.6, 3.4, 4.6, 4.1)
    path.lineTo(4.6, 11.9)
    path.quadTo(4.6, 12.6, 5.2, 12.3)
    path.lineTo(12.2, 8.4)
    path.quadTo(12.8, 8.0, 12.2, 7.6)
    path.closeSubpath()
    _fill_solid(p, path)


def _ic_focus(p: QPainter):
    """SF scope / target：同心专注瞄准环 + 分层柔光内环 + 实心核心。"""
    c = QPointF(8.0, 8.0)
    _fill_tint(p, lambda g: g.drawEllipse(c, 5.4, 5.4), 0.16)
    p.drawEllipse(c, 5.4, 5.4)
    _fill_solid(p, lambda g: g.drawEllipse(c, 1.65, 1.65))
    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        p.drawLine(
            QPointF(c.x() + dx * 3.6, c.y() + dy * 3.6),
            QPointF(c.x() + dx * 6.2, c.y() + dy * 6.2),
        )


def _ic_todo(p: QPainter):
    """SF checklist：圆润勾选对勾 + 列表条纹 + 实心圆点锚标。"""
    p.drawPolyline([QPointF(2.2, 4.2), QPointF(3.7, 5.7), QPointF(6.3, 2.9)])
    p.drawLine(QPointF(8.2, 4.4), QPointF(13.8, 4.4))
    p.drawPolyline([QPointF(2.2, 8.5), QPointF(3.7, 10.0), QPointF(6.3, 7.2)])
    p.drawLine(QPointF(8.2, 8.7), QPointF(13.8, 8.7))
    _fill_solid(p, lambda g: g.drawEllipse(QPointF(4.0, 12.8), 1.35, 1.35))
    p.drawLine(QPointF(8.2, 12.8), QPointF(13.8, 12.8))


def _ic_launch(p: QPainter):
    """SF paperplane / rocket launch：轻盈纸飞机 + 翼面分层填充。"""
    plane = QPainterPath()
    plane.moveTo(2.4, 7.6)
    plane.lineTo(13.4, 2.6)
    plane.lineTo(10.6, 13.4)
    plane.lineTo(7.4, 9.4)
    plane.closeSubpath()
    _fill_tint(p, plane, 0.24)
    p.drawPath(plane)
    p.drawLine(QPointF(13.2, 2.8), QPointF(7.4, 9.4))


def _ic_refresh(p: QPainter):
    """SF arrow.clockwise：饱满圆弧 + 精准回钩箭头。"""
    p.drawArc(QRectF(2.9, 2.9, 10.2, 10.2), 38 * 16, 286 * 16)
    p.drawPolyline([QPointF(10.2, 4.8), QPointF(12.6, 4.9), QPointF(12.7, 2.5)])


def _ic_reset(p: QPainter):
    """SF arrow.counterclockwise：逆时针重置弧线。"""
    p.drawArc(QRectF(2.9, 2.9, 10.2, 10.2), 142 * 16, -286 * 16)
    p.drawPolyline([QPointF(5.8, 4.8), QPointF(3.4, 4.9), QPointF(3.3, 2.5)])


def _ic_settings(p: QPainter):
    """SF gearshape：精密八齿齿轮 + 柔和内芯分层。"""
    c = QPointF(8.0, 8.0)
    _fill_tint(p, lambda g: g.drawEllipse(c, 4.4, 4.4), 0.22)
    p.drawEllipse(c, 4.2, 4.2)
    _fill_solid(p, lambda g: g.drawEllipse(c, 1.55, 1.55))
    for k in range(8):
        a = math.radians(k * 45)
        p.drawLine(
            QPointF(c.x() + 4.3 * math.cos(a), c.y() + 4.3 * math.sin(a)),
            QPointF(c.x() + 6.0 * math.cos(a), c.y() + 6.0 * math.sin(a)),
        )


def _ic_quit(p: QPainter):
    """SF xmark：干净克制的圆角交叉符号。"""
    p.drawLine(QPointF(4.1, 4.1), QPointF(11.9, 11.9))
    p.drawLine(QPointF(11.9, 4.1), QPointF(4.1, 11.9))


def _ic_music(p: QPainter):
    """SF music.note：饱满实心符头 + 倾斜双杠音旗。"""
    p.drawLine(QPointF(6.8, 3.2), QPointF(6.8, 11.4))
    p.drawLine(QPointF(12.2, 2.2), QPointF(12.2, 10.0))
    beam = QPainterPath()
    beam.moveTo(6.8, 3.2)
    beam.lineTo(12.2, 2.2)
    beam.lineTo(12.2, 4.6)
    beam.lineTo(6.8, 5.6)
    beam.closeSubpath()
    _fill_tint(p, beam, 0.30)
    p.drawLine(QPointF(6.8, 3.2), QPointF(12.2, 2.2))
    p.drawLine(QPointF(6.8, 5.6), QPointF(12.2, 4.6))
    _fill_solid(p, lambda g: (
        g.drawEllipse(QPointF(5.1, 11.8), 2.0, 1.55),
        g.drawEllipse(QPointF(10.5, 10.4), 2.0, 1.55),
    ))


def _ic_switch(p: QPainter):
    """SF circle.inset.filled：视图切换双环 + 分层中心珠。"""
    c = QPointF(8.0, 8.0)
    _fill_tint(p, lambda g: g.drawEllipse(c, 5.5, 5.5), 0.18)
    p.drawEllipse(c, 5.5, 5.5)
    _fill_solid(p, lambda g: g.drawEllipse(c, 2.3, 2.3))


def _ic_trash(p: QPainter):
    """SF trash：圆角垃圾桶 + 柔和分层桶身。"""
    body = QPainterPath()
    body.addRoundedRect(QRectF(4.0, 4.6, 8.0, 9.0), 2.0, 2.0)
    _fill_tint(p, body, 0.22)
    p.drawLine(QPointF(5.8, 2.6), QPointF(10.2, 2.6))
    p.drawLine(QPointF(2.7, 4.5), QPointF(13.3, 4.5))
    p.drawPath(body)
    p.drawLine(QPointF(6.6, 7.2), QPointF(6.6, 11.2))
    p.drawLine(QPointF(9.4, 7.2), QPointF(9.4, 11.2))


def _ic_edit(p: QPainter):
    """SF pencil.line：精密铅笔轮廓 + 笔杆分层填充。"""
    p.save()
    p.translate(8.1, 7.3)
    p.rotate(-45)
    body = QPainterPath()
    body.moveTo(-2.2, -1.7)
    body.lineTo(4.5, -1.7)
    body.lineTo(4.5, 1.7)
    body.lineTo(-2.2, 1.7)
    body.lineTo(-5.0, 0.0)
    body.closeSubpath()
    _fill_tint(p, body, 0.24)
    p.drawPath(body)
    p.drawLine(QPointF(-2.0, -1.7), QPointF(-2.0, 1.7))
    p.drawLine(QPointF(2.5, -1.7), QPointF(2.5, 1.7))
    p.restore()
    p.drawLine(QPointF(2.6, 13.5), QPointF(13.4, 13.5))


def _ic_capsule(p: QPainter):
    """SF rectangle.split.2x1：双胶囊微件视图，左实感分层右通透。"""
    left = QPainterPath()
    left.addRoundedRect(QRectF(2.4, 3.8, 4.8, 8.4), 2.4, 2.4)
    right = QPainterPath()
    right.addRoundedRect(QRectF(8.8, 3.8, 4.8, 8.4), 2.4, 2.4)
    _fill_tint(p, left, 0.30)
    _fill_tint(p, right, 0.14)
    p.drawPath(left)
    p.drawPath(right)


def _ic_check(p: QPainter):
    """SF checkmark：Apple 经典加粗柔角对勾。"""
    p.drawPolyline([QPointF(3.0, 8.3), QPointF(6.4, 11.7), QPointF(13.0, 4.5)])


def _ic_empty(p: QPainter):
    pass


def _ic_rotate(p: QPainter):
    """SF arrow.2.circlepath：双向自动轮播闭环。"""
    p.drawArc(QRectF(2.9, 2.9, 10.2, 10.2), 28 * 16, 126 * 16)
    p.drawPolyline([QPointF(10.8, 4.0), QPointF(12.8, 4.7), QPointF(12.1, 6.7)])
    p.drawArc(QRectF(2.9, 2.9, 10.2, 10.2), 208 * 16, 126 * 16)
    p.drawPolyline([QPointF(5.2, 12.0), QPointF(3.2, 11.3), QPointF(3.9, 9.3)])


def _ic_schedule(p: QPainter):
    """SF calendar：顶部着色页眉 + 柔和分层日历卡 + 今日实心锚点。"""
    card = QPainterPath()
    card.addRoundedRect(QRectF(2.3, 3.2, 11.4, 10.5), 2.5, 2.5)
    _fill_tint(p, card, 0.18)
    hdr = QPainterPath()
    hdr.addRoundedRect(QRectF(2.3, 3.2, 11.4, 3.5), 2.2, 2.2)
    _fill_tint(p, hdr, 0.28)
    p.drawPath(card)
    p.drawLine(QPointF(2.5, 6.7), QPointF(13.5, 6.7))
    p.drawLine(QPointF(5.4, 1.9), QPointF(5.4, 4.2))
    p.drawLine(QPointF(10.6, 1.9), QPointF(10.6, 4.2))
    _fill_solid(p, lambda g: g.drawEllipse(QPointF(5.6, 9.9), 1.2, 1.2))
    p.drawLine(QPointF(8.3, 9.9), QPointF(11.1, 9.9))


def _ic_cpu(p: QPainter):
    """SF cpu：Apple Silicon 风格芯片外框 + 实心核心 + 精密引脚。"""
    outer = QPainterPath()
    outer.addRoundedRect(QRectF(4.0, 4.0, 8.0, 8.0), 2.0, 2.0)
    _fill_tint(p, outer, 0.22)
    p.drawPath(outer)
    _fill_solid(p, lambda g: g.drawRoundedRect(QRectF(6.4, 6.4, 3.2, 3.2), 0.9, 0.9))
    for pos in (6.1, 9.9):
        p.drawLine(QPointF(pos, 1.9), QPointF(pos, 3.9))
        p.drawLine(QPointF(pos, 12.1), QPointF(pos, 14.1))
        p.drawLine(QPointF(1.9, pos), QPointF(3.9, pos))
        p.drawLine(QPointF(12.1, pos), QPointF(14.1, pos))


def _ic_spark(p: QPainter):
    """SF sparkles：Apple Intelligence 风格柔美四芒星 + 分层星辉。"""
    star = QPainterPath()
    star.moveTo(8.0, 1.8)
    star.quadTo(8.5, 7.5, 14.2, 8.0)
    star.quadTo(8.5, 8.5, 8.0, 14.2)
    star.quadTo(7.5, 8.5, 1.8, 8.0)
    star.quadTo(7.5, 7.5, 8.0, 1.8)
    star.closeSubpath()
    _fill_tint(p, star, 0.28)
    p.drawPath(star)


def _ic_weather(p: QPainter):
    """SF cloud.sun：柔和分层蓬松云朵 + 右上太阳微弧。"""
    p.drawArc(QRectF(2.5, 2.5, 5.2, 5.2), 25 * 16, 215 * 16)
    cloud = QPainterPath()
    cloud.addRoundedRect(QRectF(4.0, 7.6, 9.8, 5.0), 2.5, 2.5)
    puff = QPainterPath()
    puff.addEllipse(QRectF(6.0, 5.1, 5.4, 5.4))
    merged = cloud.united(puff).simplified()
    _fill_tint(p, merged, 0.24)
    p.drawPath(merged)


def _ic_git(p: QPainter):
    """SF point.3.connected.trianglepath.dotted / git branch：分层提交节点 + 优雅贝塞尔分支弧。"""
    for pt in (QPointF(4.8, 3.7), QPointF(4.8, 12.3), QPointF(11.4, 5.6)):
        _fill_tint(p, lambda g, c=pt: g.drawEllipse(c, 1.7, 1.7), 0.30)
        p.drawEllipse(pt, 1.7, 1.7)
    p.drawLine(QPointF(4.8, 5.4), QPointF(4.8, 10.6))
    path = QPainterPath()
    path.moveTo(11.4, 7.3)
    path.quadTo(11.4, 10.5, 6.5, 11.6)
    p.drawPath(path)


def _ic_layers(p: QPainter):
    """SF square.3.layers.3d：顶层柔和填充菱形 + 底部两层精确叠影。"""
    top = QPainterPath()
    top.moveTo(8.0, 2.2)
    top.lineTo(13.8, 5.5)
    top.lineTo(8.0, 8.8)
    top.lineTo(2.2, 5.5)
    top.closeSubpath()
    _fill_tint(p, top, 0.28)
    p.drawPath(top)
    p.drawPolyline([QPointF(2.4, 8.7), QPointF(8.0, 11.8), QPointF(13.6, 8.7)])
    p.drawPolyline([QPointF(2.4, 11.5), QPointF(8.0, 14.4), QPointF(13.6, 11.5)])


def _ic_plugin(p: QPainter):
    """SF puzzlepiece / powerplug：扩展插件插座 + 分层机壳。"""
    body = QPainterPath()
    body.addRoundedRect(QRectF(3.0, 4.6, 10.0, 8.8), 2.4, 2.4)
    _fill_tint(p, body, 0.22)
    p.drawPath(body)
    p.drawLine(QPointF(5.9, 2.1), QPointF(5.9, 4.6))
    p.drawLine(QPointF(10.1, 2.1), QPointF(10.1, 4.6))
    p.drawLine(QPointF(6.2, 9.0), QPointF(9.8, 9.0))


def _ic_folder(p: QPainter):
    """SF folder：macOS 经典圆润文件夹轮廓 + 分层内填。"""
    fld = QPainterPath()
    fld.moveTo(2.2, 5.2)
    fld.quadTo(2.2, 3.8, 3.6, 3.8)
    fld.lineTo(6.3, 3.8)
    fld.lineTo(7.7, 5.4)
    fld.lineTo(12.4, 5.4)
    fld.quadTo(13.8, 5.4, 13.8, 6.8)
    fld.lineTo(13.8, 11.6)
    fld.quadTo(13.8, 13.0, 12.4, 13.0)
    fld.lineTo(3.6, 13.0)
    fld.quadTo(2.2, 13.0, 2.2, 11.6)
    fld.closeSubpath()
    _fill_tint(p, fld, 0.24)
    p.drawPath(fld)


def _ic_bolt(p: QPainter):
    """SF bolt.fill：果断利落的闪电符号 + 分层强填充。"""
    bolt = QPainterPath()
    bolt.moveTo(9.4, 1.9)
    bolt.lineTo(4.0, 8.8)
    bolt.lineTo(7.8, 8.8)
    bolt.lineTo(6.6, 14.1)
    bolt.lineTo(12.0, 7.2)
    bolt.lineTo(8.2, 7.2)
    bolt.closeSubpath()
    _fill_tint(p, bolt, 0.32)
    p.drawPath(bolt)


def _ic_search(p: QPainter):
    """SF magnifyingglass：玻璃镜片柔和分层 + 斜柄。"""
    _fill_tint(p, lambda g: g.drawEllipse(QPointF(7.0, 7.0), 4.4, 4.4), 0.16)
    p.drawEllipse(QPointF(7.0, 7.0), 4.4, 4.4)
    p.drawLine(QPointF(10.3, 10.3), QPointF(13.7, 13.7))


def _ic_shield(p: QPainter):
    """SF checkmark.shield：Apple 安全盾牌 + 分层盾面 + 居中对勾。"""
    path = QPainterPath()
    path.moveTo(8.0, 1.9)
    path.lineTo(13.2, 3.9)
    path.lineTo(13.2, 8.2)
    path.quadTo(13.2, 12.3, 8.0, 14.3)
    path.quadTo(2.8, 12.3, 2.8, 8.2)
    path.lineTo(2.8, 3.9)
    path.closeSubpath()
    _fill_tint(p, path, 0.22)
    p.drawPath(path)
    p.drawPolyline([QPointF(5.7, 8.2), QPointF(7.4, 9.9), QPointF(10.5, 6.4)])


def _ic_info(p: QPainter):
    """SF info.circle：圆润信息圆徽 + 实心点。"""
    _fill_tint(p, lambda g: g.drawEllipse(QPointF(8.0, 8.0), 5.6, 5.6), 0.18)
    p.drawEllipse(QPointF(8.0, 8.0), 5.6, 5.6)
    p.drawLine(QPointF(8.0, 7.5), QPointF(8.0, 11.3))
    _fill_solid(p, lambda g: g.drawEllipse(QPointF(8.0, 5.0), 0.95, 0.95))


def _ic_terminal(p: QPainter):
    """SF terminal：macOS 终端圆角窗 + 分层屏面 + 提示符。"""
    box = QPainterPath()
    box.addRoundedRect(QRectF(2.1, 2.9, 11.8, 10.2), 2.4, 2.4)
    _fill_tint(p, box, 0.20)
    p.drawPath(box)
    p.drawPolyline([QPointF(4.6, 6.1), QPointF(6.9, 8.0), QPointF(4.6, 9.9)])
    p.drawLine(QPointF(8.5, 10.0), QPointF(11.4, 10.0))


def _ic_radar(p: QPainter):
    """SF dot.radiowaves.left.and.right / radar：同心雷达扫描。"""
    c = QPointF(8.0, 8.0)
    _fill_tint(p, lambda g: g.drawEllipse(c, 5.4, 5.4), 0.16)
    p.drawEllipse(c, 5.4, 5.4)
    p.drawEllipse(c, 2.6, 2.6)
    p.drawLine(c, QPointF(12.2, 3.8))
    _fill_solid(p, lambda g: g.drawEllipse(c, 1.0, 1.0))


def _ic_pin(p: QPainter):
    """SF mappin.and.ellipse：Apple Maps 水滴坐标针 + 分层主体。"""
    path = QPainterPath()
    path.moveTo(8.0, 14.1)
    path.quadTo(3.2, 9.8, 3.2, 6.4)
    path.arcTo(QRectF(3.2, 1.8, 9.6, 9.6), 180, -180)
    path.quadTo(12.8, 9.8, 8.0, 14.1)
    path.closeSubpath()
    _fill_tint(p, path, 0.24)
    p.drawPath(path)
    _fill_solid(p, lambda g: g.drawEllipse(QPointF(8.0, 6.4), 1.7, 1.7))


def _ic_network(p: QPainter):
    """SF arrow.up.arrow.down：对称上下行网速双箭头。"""
    p.drawLine(QPointF(5.3, 12.6), QPointF(5.3, 3.5))
    p.drawPolyline([QPointF(3.1, 5.8), QPointF(5.3, 3.5), QPointF(7.5, 5.8)])
    p.drawLine(QPointF(10.7, 3.4), QPointF(10.7, 12.5))
    p.drawPolyline([QPointF(8.5, 10.2), QPointF(10.7, 12.5), QPointF(12.9, 10.2)])


def _ic_plus(p: QPainter):
    """SF plus：均衡加号。"""
    p.drawLine(QPointF(8.0, 3.2), QPointF(8.0, 12.8))
    p.drawLine(QPointF(3.2, 8.0), QPointF(12.8, 8.0))


def _ic_chevron_down(p: QPainter):
    """SF chevron.down：精密柔角下尖括号。"""
    p.drawPolyline([QPointF(3.9, 6.0), QPointF(8.0, 10.2), QPointF(12.1, 6.0)])


def _ic_chevron_up(p: QPainter):
    """SF chevron.up：精密柔角上尖括号。"""
    p.drawPolyline([QPointF(3.9, 10.0), QPointF(8.0, 5.8), QPointF(12.1, 10.0)])


def _ic_chevron_right(p: QPainter):
    """SF chevron.right：精密柔角右尖括号。"""
    p.drawPolyline([QPointF(6.0, 3.9), QPointF(10.2, 8.0), QPointF(6.0, 12.1)])


def _ic_sun(p: QPainter):
    """SF sun.max.fill：分层日光核心 + 均匀 8 向光柱。"""
    c = QPointF(8.0, 8.0)
    _fill_tint(p, lambda g: g.drawEllipse(c, 3.1, 3.1), 0.34)
    p.drawEllipse(c, 3.1, 3.1)
    for k in range(8):
        a = math.radians(k * 45)
        p.drawLine(
            QPointF(c.x() + 5.0 * math.cos(a), c.y() + 5.0 * math.sin(a)),
            QPointF(c.x() + 6.4 * math.cos(a), c.y() + 6.4 * math.sin(a)),
        )


def _ic_moon(p: QPainter):
    """SF moon.fill：温润弯月轮廓 + 分层月面。"""
    path = QPainterPath()
    path.moveTo(10.8, 3.0)
    path.cubicTo(6.0, 3.4, 3.4, 7.6, 5.1, 11.3)
    path.cubicTo(6.6, 14.0, 10.7, 14.2, 12.9, 11.4)
    path.cubicTo(9.8, 11.8, 7.7, 9.5, 8.2, 6.3)
    path.cubicTo(8.5, 4.7, 9.6, 3.6, 10.8, 3.0)
    path.closeSubpath()
    _fill_tint(p, path, 0.28)
    p.drawPath(path)


def _ic_theme(p: QPainter):
    """SF circle.lefthalf.filled：明暗主题对比圆徽。"""
    rect = QRectF(2.5, 2.5, 11.0, 11.0)
    _fill_tint(p, lambda g: g.drawEllipse(rect), 0.14)
    p.drawEllipse(rect)
    half = QPainterPath()
    half.moveTo(8.0, 2.5)
    half.arcTo(rect, 90, -180)
    half.closeSubpath()
    _fill_solid(p, half)


def _ic_ai_hub(p: QPainter):
    """AI 快捷入口聚合图标：主星芒分层 + 伴星微闪。"""
    star = QPainterPath()
    star.moveTo(6.9, 2.2)
    star.quadTo(7.4, 7.5, 12.5, 8.0)
    star.quadTo(7.4, 8.5, 6.9, 13.8)
    star.quadTo(6.4, 8.5, 1.3, 8.0)
    star.quadTo(6.4, 7.5, 6.9, 2.2)
    star.closeSubpath()
    _fill_tint(p, star, 0.28)
    p.drawPath(star)
    p.drawLine(QPointF(12.6, 2.2), QPointF(12.6, 4.8))
    p.drawLine(QPointF(11.3, 3.5), QPointF(13.9, 3.5))


def _ic_ai_studio(p: QPainter):
    """Google AI Studio：Squircle 工作台 + 居中分层星芒。"""
    frame = _squircle_path(QRectF(2.1, 2.5, 11.8, 11.0), 0.24)
    _fill_tint(p, frame, 0.16)
    p.drawPath(frame)
    star = QPainterPath()
    star.moveTo(8.0, 4.5)
    star.quadTo(8.3, 7.7, 11.5, 8.0)
    star.quadTo(8.3, 8.3, 8.0, 11.5)
    star.quadTo(7.7, 8.3, 4.5, 8.0)
    star.quadTo(7.7, 7.7, 8.0, 4.5)
    star.closeSubpath()
    _fill_tint(p, star, 0.30)
    p.drawPath(star)


def _ic_ai_gemini(p: QPainter):
    """Gemini：双子四芒星。"""
    star = QPainterPath()
    star.moveTo(8.0, 1.8)
    star.quadTo(8.5, 7.5, 14.2, 8.0)
    star.quadTo(8.5, 8.5, 8.0, 14.2)
    star.quadTo(7.5, 8.5, 1.8, 8.0)
    star.quadTo(7.5, 7.5, 8.0, 1.8)
    star.closeSubpath()
    _fill_tint(p, star, 0.30)
    p.drawPath(star)


def _ic_ai_deepseek(p: QPainter):
    """DeepSeek：简约跃海蓝鲸轮廓 + 分层鲸身。"""
    body = QPainterPath()
    body.moveTo(2.4, 9.8)
    body.cubicTo(2.6, 4.9, 7.4, 3.5, 10.6, 5.4)
    body.cubicTo(12.2, 6.3, 12.6, 8.6, 11.2, 10.6)
    body.cubicTo(9.4, 12.6, 4.8, 12.4, 2.4, 9.8)
    body.closeSubpath()
    _fill_tint(p, body, 0.24)
    p.drawPath(body)
    p.drawPolyline([QPointF(11.4, 9.2), QPointF(13.8, 7.6), QPointF(13.2, 10.8)])
    _fill_solid(p, lambda g: g.drawEllipse(QPointF(6.2, 7.6), 0.85, 0.85))


def _ic_ai_kimi(p: QPainter):
    """Kimi：月之暗面弯月 + 分层月辉 + 伴星。"""
    moon = QPainterPath()
    moon.moveTo(10.0, 2.9)
    moon.cubicTo(5.3, 3.3, 2.7, 7.6, 4.5, 11.2)
    moon.cubicTo(6.1, 13.9, 10.2, 14.1, 12.3, 11.4)
    moon.cubicTo(9.2, 11.6, 7.1, 9.4, 7.7, 6.2)
    moon.cubicTo(8.0, 4.7, 9.0, 3.5, 10.0, 2.9)
    moon.closeSubpath()
    _fill_tint(p, moon, 0.28)
    p.drawPath(moon)
    p.drawLine(QPointF(12.4, 3.2), QPointF(12.4, 6.0))
    p.drawLine(QPointF(11.0, 4.6), QPointF(13.8, 4.6))


def _ic_ai_doubao(p: QPainter):
    """豆包：圆润气泡头像 + 分层内填 + 微笑双眼。"""
    bubble = QPainterPath()
    bubble.addRoundedRect(QRectF(2.3, 2.5, 11.4, 9.8), 4.4, 4.4)
    _fill_tint(p, bubble, 0.22)
    p.drawPath(bubble)
    p.drawLine(QPointF(5.6, 12.3), QPointF(4.0, 14.0))
    _fill_solid(p, lambda g: (
        g.drawEllipse(QPointF(6.0, 7.1), 0.9, 0.9),
        g.drawEllipse(QPointF(10.0, 7.1), 0.9, 0.9),
    ))
    p.drawArc(QRectF(6.2, 7.6, 3.6, 2.6), 200 * 16, 140 * 16)


def _ic_ai_qianwen(p: QPainter):
    """通义千问：交织星轨圆环 + 实心核心。"""
    p.save()
    p.translate(8.0, 8.0)
    p.rotate(28)
    p.drawEllipse(QPointF(0.0, 0.0), 5.6, 2.7)
    p.rotate(62)
    p.drawEllipse(QPointF(0.0, 0.0), 5.6, 2.7)
    p.restore()
    _fill_solid(p, lambda g: g.drawEllipse(QPointF(8.0, 8.0), 1.35, 1.35))


def _ic_external(p: QPainter):
    """SF arrow.up.right.square：外链打开图标。"""
    p.drawPolyline([
        QPointF(7.2, 3.1), QPointF(3.1, 3.1), QPointF(3.1, 12.9),
        QPointF(12.9, 12.9), QPointF(12.9, 8.8),
    ])
    p.drawLine(QPointF(7.4, 8.6), QPointF(13.0, 3.0))
    p.drawPolyline([QPointF(9.4, 3.0), QPointF(13.0, 3.0), QPointF(13.0, 6.6)])


def _ic_battery(p: QPainter):
    """SF battery.75：macOS 圆润电池外壳 + 柔和分层电芯 + 正极帽。"""
    shell = QPainterPath()
    shell.addRoundedRect(QRectF(1.7, 4.3, 11.0, 7.4), 2.1, 2.1)
    _fill_tint(p, shell, 0.16)
    p.drawPath(shell)
    _fill_solid(p, lambda g: g.drawRoundedRect(QRectF(3.4, 5.9, 6.4, 4.2), 1.0, 1.0))
    p.drawLine(QPointF(14.3, 6.5), QPointF(14.3, 9.5))


def _ic_bluetooth(p: QPainter):
    """Bluetooth 符文：锐利均匀几何折线。"""
    p.drawPolyline([
        QPointF(4.6, 5.1),
        QPointF(11.3, 10.7),
        QPointF(7.8, 13.5),
        QPointF(7.8, 2.5),
        QPointF(11.3, 5.3),
        QPointF(4.6, 10.9),
    ])


def _ic_mouse(p: QPainter):
    """SF computermouse：Apple Magic Mouse 柔和轮廓 + 分层机身 + 滚轮锚点。"""
    body = QPainterPath()
    body.addRoundedRect(QRectF(3.9, 2.1, 8.2, 11.8), 4.1, 4.1)
    _fill_tint(p, body, 0.22)
    p.drawPath(body)
    p.drawLine(QPointF(8.0, 4.4), QPointF(8.0, 6.8))


def _ic_keyboard(p: QPainter):
    """SF keyboard：Magic Keyboard 圆润机身 + 分层键区 + 空格栏。"""
    body = QPainterPath()
    body.addRoundedRect(QRectF(1.7, 3.9, 12.6, 8.2), 2.3, 2.3)
    _fill_tint(p, body, 0.20)
    p.drawPath(body)
    _fill_solid(p, lambda g: (
        [g.drawEllipse(QPointF(x, 6.5), 0.72, 0.72) for x in (4.2, 6.7, 9.3, 11.8)],
        [g.drawEllipse(QPointF(x, 8.5), 0.72, 0.72) for x in (4.2, 6.7, 9.3, 11.8)],
    ))
    p.drawLine(QPointF(5.0, 10.4), QPointF(11.0, 10.4))


def _ic_headset(p: QPainter):
    """SF headphones：AirPods Max 风格头梁 + 柔和分层耳罩。"""
    p.drawArc(QRectF(2.5, 2.5, 11.0, 11.0), 0 * 16, 180 * 16)
    l_cup = QPainterPath()
    l_cup.addRoundedRect(QRectF(2.0, 7.9, 2.8, 5.0), 1.4, 1.4)
    r_cup = QPainterPath()
    r_cup.addRoundedRect(QRectF(11.2, 7.9, 2.8, 5.0), 1.4, 1.4)
    _fill_tint(p, l_cup, 0.30)
    _fill_tint(p, r_cup, 0.30)
    p.drawPath(l_cup)
    p.drawPath(r_cup)


def _ic_gamepad(p: QPainter):
    """SF gamecontroller：圆润手柄机身 + 分层壳体 + 十字方向键。"""
    body = QPainterPath()
    body.addRoundedRect(QRectF(1.9, 4.3, 12.2, 7.8), 3.6, 3.6)
    _fill_tint(p, body, 0.22)
    p.drawPath(body)
    p.drawLine(QPointF(4.2, 8.2), QPointF(6.8, 8.2))
    p.drawLine(QPointF(5.5, 6.9), QPointF(5.5, 9.5))
    _fill_solid(p, lambda g: (
        g.drawEllipse(QPointF(10.2, 7.3), 0.8, 0.8),
        g.drawEllipse(QPointF(11.8, 8.9), 0.8, 0.8),
    ))


ICON_PAINTERS = {
    "switch": _ic_switch,
    "pause": _ic_pause,
    "play": _ic_play,
    "focus": _ic_focus,
    "todo": _ic_todo,
    "launch": _ic_launch,
    "refresh": _ic_refresh,
    "reset": _ic_reset,
    "settings": _ic_settings,
    "quit": _ic_quit,
    "music": _ic_music,
    "trash": _ic_trash,
    "edit": _ic_edit,
    "rotate": _ic_rotate,
    "check": _ic_check,
    "empty": _ic_empty,
    "capsule": _ic_capsule,
    "schedule": _ic_schedule,
    "cpu": _ic_cpu,
    "spark": _ic_spark,
    "weather": _ic_weather,
    "git": _ic_git,
    "layers": _ic_layers,
    "plugin": _ic_plugin,
    "folder": _ic_folder,
    "bolt": _ic_bolt,
    "search": _ic_search,
    "shield": _ic_shield,
    "info": _ic_info,
    "terminal": _ic_terminal,
    "radar": _ic_radar,
    "pin": _ic_pin,
    "network": _ic_network,
    "plus": _ic_plus,
    "chevron_down": _ic_chevron_down,
    "chevron_up": _ic_chevron_up,
    "chevron_right": _ic_chevron_right,
    "sun": _ic_sun,
    "moon": _ic_moon,
    "theme": _ic_theme,
    "ai_hub": _ic_ai_hub,
    "ai_studio": _ic_ai_studio,
    "ai_gemini": _ic_ai_gemini,
    "ai_deepseek": _ic_ai_deepseek,
    "ai_kimi": _ic_ai_kimi,
    "ai_doubao": _ic_ai_doubao,
    "ai_qianwen": _ic_ai_qianwen,
    "external": _ic_external,
    "battery": _ic_battery,
    "bluetooth": _ic_bluetooth,
    "mouse": _ic_mouse,
    "keyboard": _ic_keyboard,
    "headset": _ic_headset,
    "gamepad": _ic_gamepad,
}


def paint_icon(painter: QPainter, rect: QRectF, name: str, color: str | QColor,
               pen_w: float = 1.65) -> None:
    """在指定矩形内居中绘制 Apple SF Symbols 风格 16×16 矢量图标。"""
    fn = ICON_PAINTERS.get(name)
    if fn is None:
        return
    side = min(rect.width(), rect.height())
    if side <= 1.0:
        return
    x0 = rect.x() + (rect.width() - side) / 2.0
    y0 = rect.y() + (rect.height() - side) / 2.0
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.translate(x0, y0)
    scale = side / 16.0
    painter.scale(scale, scale)
    pen = QPen(QColor(color), pen_w)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    fn(painter)
    painter.restore()


def make_qicon(name: str, color: str | QColor, size: int = 16,
               pen_w: float = 1.65) -> QIcon:
    """生成高分率 2x 渲染的 QIcon。"""
    sz = max(12, int(round(size)))
    pm = QPixmap(sz * 2, sz * 2)
    pm.setDevicePixelRatio(2.0)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    paint_icon(p, QRectF(0.0, 0.0, float(sz), float(sz)), name, color, pen_w=pen_w)
    p.end()
    return QIcon(pm)


def make_state_qicon(off_name: str, on_name: str, color: str | QColor,
                     size: int = 16, pen_w: float = 1.65) -> QIcon:
    """生成支持 Checkable Action Off/On 自动切换状态的双态 QIcon。"""
    sz = max(12, int(round(size)))
    icon = QIcon()
    for nm, state in ((off_name, QIcon.State.Off), (on_name, QIcon.State.On)):
        pm = QPixmap(sz * 2, sz * 2)
        pm.setDevicePixelRatio(2.0)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        paint_icon(p, QRectF(0.0, 0.0, float(sz), float(sz)), nm, color, pen_w=pen_w)
        p.end()
        icon.addPixmap(pm, QIcon.Mode.Normal, state)
    return icon


def build_menu_icons(dark: bool, size: int = 16) -> dict[str, QIcon]:
    """构建右键菜单全套 SF Symbols 风格矢量图标（颜色取自统一 tokens）。"""
    color = tokens.get_tokens(dark).icon
    out = {name: make_qicon(name, color, size=size) for name in ICON_PAINTERS}
    out["capsule"] = make_state_qicon("capsule", "check", color, size=size)
    out["launch"] = make_state_qicon("launch", "check", color, size=size)
    out["ai_dock"] = make_state_qicon("ai_hub", "check", color, size=size)
    out["auto_rotate"] = make_state_qicon("rotate", "check", color, size=size)
    out["pause_hover"] = make_state_qicon("pause", "check", color, size=size)
    return out


def paint_app_icon(p: QPainter, size: float) -> None:
    """绘制 macOS Sequoia Squircle 精密应用图标（供 app_window_icon 与 make_icon.py 共用）。

    - 连续曲率超椭圆阳极氧化深石墨底板（#2A2A30 -> #161618）+ 顶部 1px 光学高光环；
    - 居中 Apple 精密活动圆环（#0A84FF -> #30D158）与中心微光进度胶囊。
    """
    s = float(size)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    outer_rect = QRectF(s * 0.055, s * 0.055, s * 0.89, s * 0.89)
    squircle = _squircle_path(outer_rect, ratio=0.228)

    # 1. 阳极氧化深石墨底板（受顶光）
    bg = QLinearGradient(0.0, outer_rect.top(), 0.0, outer_rect.bottom())
    bg.setColorAt(0.0, QColor("#222227"))
    bg.setColorAt(0.45, QColor("#18181C"))
    bg.setColorAt(1.0, QColor("#101013"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(bg)
    p.drawPath(squircle)

    # 2. 顶部极克制漫反射高光（Dusk / Ribbon 顶光感）
    p.save()
    p.setClipPath(squircle)
    top_glow = QRadialGradient(s * 0.5, outer_rect.top() + s * 0.08, s * 0.62)
    top_glow.setColorAt(0.0, QColor(255, 255, 255, 18))
    top_glow.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.setBrush(top_glow)
    p.drawRect(outer_rect)
    p.restore()

    # 3. 1px 光学内描边（上亮下敛）
    rim = QLinearGradient(0.0, outer_rect.top(), 0.0, outer_rect.bottom())
    rim.setColorAt(0.0, QColor(255, 255, 255, 78))
    rim.setColorAt(0.5, QColor(255, 255, 255, 22))
    rim.setColorAt(1.0, QColor(255, 255, 255, 10))
    inset = max(0.75, s * 0.015)
    inner_sq = _squircle_path(outer_rect.adjusted(inset, inset, -inset, -inset), ratio=0.224)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(rim, max(1.0, s * 0.022)))
    p.drawPath(inner_sq)

    # 4. 居中精密活动圆环（Apple System Blue -> Apple System Green）
    r = s * 0.255
    cx, cy = s * 0.5, s * 0.5
    stroke = max(2.2, s * 0.105)
    ring_rect = QRectF(cx - r, cy - r, 2.0 * r, 2.0 * r)

    track_pen = QPen(QColor(255, 255, 255, 34), stroke)
    track_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(track_pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(ring_rect)

    arc_grad = QLinearGradient(ring_rect.left(), ring_rect.top(), ring_rect.right(), ring_rect.bottom())
    arc_grad.setColorAt(0.0, QColor("#0A84FF"))
    arc_grad.setColorAt(0.55, QColor("#34C759"))
    arc_grad.setColorAt(1.0, QColor("#30D158"))
    arc_pen = QPen(arc_grad, stroke)
    arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(arc_pen)
    p.drawArc(ring_rect, 90 * 16, -int(275 * 16))

    # 5. 中心微型 Touch Bar 胶囊条（呼应 AnyBar 形态标识）
    pill_w = s * 0.20
    pill_h = max(1.8, s * 0.068)
    pill_r = pill_h / 2.0
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(245, 245, 247, 230))
    p.drawRoundedRect(QRectF(cx - pill_w / 2.0, cy - pill_h / 2.0, pill_w, pill_h), pill_r, pill_r)


def app_window_icon() -> QIcon:
    """绘制 macOS Sequoia Squircle 风格应用窗口图标。"""
    icon = QIcon()
    for sz in (32, 64, 128):
        pm = QPixmap(sz, sz)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        paint_app_icon(p, float(sz))
        p.end()
        icon.addPixmap(pm)
    return icon


class IconWidget(QWidget):
    """轻量级矢量图标小部件：支持高 DPI 缩放与动态换色。"""

    def __init__(self, name: str, color: str | QColor, size: int = 16,
                 pen_w: float = 1.65, parent: QWidget | None = None):
        super().__init__(parent)
        self._name = str(name)
        self._color = QColor(color)
        self._pen_w = float(pen_w)
        sz = max(12, int(round(size)))
        self.setFixedSize(sz, sz)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def set_icon(self, name: str) -> None:
        if name != self._name:
            self._name = str(name)
            self.update()

    def set_color(self, color: str | QColor) -> None:
        c = QColor(color)
        if c != self._color:
            self._color = c
            self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        paint_icon(p, QRectF(self.rect()), self._name, self._color, pen_w=self._pen_w)
        p.end()
