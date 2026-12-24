"""RippleLayer — материал-стайл волна от точки клика.

Поддерживает два режима окрашивания:

1. **Overlay (по умолчанию):** полупрозрачная тёмная/светлая «прослойка» —
   как в текущем M3-state-layer.
2. **Gradient:** при вызове `trigger(pos, color_from=A, color_to=B)` волна
   интерполирует цвет от A к B по ходу прогресса. Удобно для перехода между
   статусами кнопки (hover → checked, default → pressed и т.п.).

State хранится на самой кнопке в `_ripple: RippleEffect`. Layer стейтлесс,
читает состояние из `ctx.widget`.

Время волны — настенное (`QElapsedTimer`), не счётчик тиков: между тиками
может пройти больше интервала (тяжёлый слот, разметка, медленная покраска), и
счётчик тиков добавлял это отставание к длительности волны. Геометрия и фазы —
по референсным реализациям Material 3 (Compose `RippleAnimation`, Flutter
`InkRipple`): старт `0.3 x длинная сторона`, конец — полдиагонали от центра
(+10 dp), центр едет от точки нажатия к центру контрола, фазы 75 / 225 / 150 мс.
Фаза расширения — 225 мс на любой ширине (растягивать её до 450 мс пробовали:
получается медленно и вязко); шаг края на широком контроле (~60 px за кадр)
поглощает мягкий обод: внешние 15 % радиуса гаснут в прозрачность.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QRadialGradient
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.helpers.paint_contract import set_rounded_clip

from ..context import DrawContext
from ._base import Layer
from .background import rounded_rect_path


#: Material 3 ripple phases (Compose `RippleAnimation`, Flutter `InkRipple`):
#: fade in 75 ms, expand 225 ms, fade out 150 ms. The expand length is the
#: host-facing knob (`set_ripple_duration_ms`); the two fades are fixed.
FADE_IN_MS = 75
FADE_OUT_MS = 90
#: Compose starts the wave at `0.3 x longest side` and ends it at half the
#: diagonal (+ padding) — a circle measured from the CENTRE. This layer used
#: to grow from the press point to the farthest corner instead, which makes
#: the edge of a long control travel its whole width in the same time (a
#: 1200 px button moved the edge ~100 px per 60 Hz frame: it read as two
#: strobing fronts rather than a wave).
START_RADIUS_FRACTION = 0.30
END_RADIUS_PAD_DP = 10.0
#: Rim width as a fraction of the radius: the outer band fades to transparent.
#: The width is one 60 Hz frame of the edge's own travel (so consecutive frames
#: always overlap and the eye sees a moving band, not two edges), clamped to
#: 10–35 % of the radius: a short control keeps a crisp rim, a wide one gets
#: motion blur proportional to its speed.
SOFT_EDGE_MIN_FRACTION = 0.10
SOFT_EDGE_MAX_FRACTION = 0.35
#: FastOutSlowIn peaks at ~1.5x the average edge speed; the rim is sized on the
#: peak, not the average, or the fastest frames still show a seam.
SOFT_EDGE_SPEED_FACTOR = 1.5


def _bezier_axis(t: float, c1: float, c2: float) -> float:
    u = 1.0 - t
    return 3.0 * u * u * t * c1 + 3.0 * u * t * t * c2 + t * t * t


def ease_out_slow_in(progress: float) -> float:
    """Cubic-bezier(0.4, 0, 0.2, 1) — the M3 ripple expansion curve."""
    p = max(0.0, min(1.0, progress))
    if p <= 0.0:
        return 0.0
    if p >= 1.0:
        return 1.0
    lo, hi = 0.0, 1.0
    for _ in range(24):
        t = (lo + hi) / 2.0
        if _bezier_axis(t, 0.4, 0.2) < p:
            lo = t
        else:
            hi = t
    return _bezier_axis((lo + hi) / 2.0, 0.0, 1.0)


def wave_alpha(elapsed_ms: float, expand_ms: float) -> float:
    """Overlay opacity for the three M3 phases as a function of wall time."""
    t = max(0.0, elapsed_ms)
    if t < FADE_IN_MS:
        return t / FADE_IN_MS
    if t <= expand_ms:
        return 1.0
    return max(0.0, 1.0 - (t - expand_ms) / FADE_OUT_MS)


def wave_geometry(
    press: QPointF, rect: QRectF, progress: float, *, pad_px: float = 0.0
) -> tuple[QPointF, float]:
    """Centre and radius of the wave at ``progress`` (bounded M3 ripple).

    The radius interpolates from ``START_RADIUS_FRACTION`` of the long side to
    half the diagonal, while the centre slides from the press point to the
    rect's centre — so a long control ends with one centred circle instead of
    two fronts racing to the ends.
    """
    p = max(0.0, min(1.0, progress))
    start = START_RADIUS_FRACTION * max(rect.width(), rect.height())
    end = math.hypot(rect.width(), rect.height()) / 2.0 + pad_px
    radius = start + (end - start) * ease_out_slow_in(p)
    centre = rect.center()
    return (
        QPointF(
            press.x() + (centre.x() - press.x()) * p,
            press.y() + (centre.y() - press.y()) * p,
        ),
        radius,
    )


def wave_edge_step(
    press: QPointF, rect: QRectF, expand_ms: int, *, pad_px: float = 0.0
) -> float:
    """Peak edge travel per 60 Hz frame (px) for this press and control."""
    centre = rect.center()
    start = START_RADIUS_FRACTION * max(rect.width(), rect.height())
    end = math.hypot(rect.width(), rect.height()) / 2.0 + pad_px
    travel = (
        abs(centre.x() - press.x())
        + abs(centre.y() - press.y())
        + max(0.0, end - start)
    )
    return SOFT_EDGE_SPEED_FACTOR * travel * (1000.0 / 60.0) / max(1, expand_ms)


def wave_edge_band(radius: float, step_px: float) -> float:
    """Width in px of the rim that keeps consecutive frames overlapping."""
    return max(
        SOFT_EDGE_MIN_FRACTION * radius,
        min(SOFT_EDGE_MAX_FRACTION * radius, step_px),
    )


def _soft_disc(
    center: QPointF, radius: float, color: QColor, band_px: float
) -> QRadialGradient:
    """Radial brush with a ``band_px``-wide fade at the rim."""
    gradient = QRadialGradient(center, max(0.01, float(radius)))
    gradient.setColorAt(0.0, color)
    solid = 1.0 - max(0.0, min(1.0, float(band_px) / max(radius, 0.01)))
    gradient.setColorAt(solid, color)
    edge = QColor(color)
    edge.setAlpha(0)
    gradient.setColorAt(1.0, edge)
    return gradient


def _lerp_color(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(
        int(a.red() + (b.red() - a.red()) * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue() + (b.blue() - a.blue()) * t),
        int(a.alpha() + (b.alpha() - a.alpha()) * t),
    )


class RippleEffect:
    # Class attribute kept in sync by ``set_ripple_duration_ms``; prefer
    # ``get_ripple_duration_ms()`` for new code. This is the EXPANSION phase
    # (the M3 `RadiusDuration` is 225 ms); 240 ms buys one extra frame of
    # overlap on a wide control, where the edge still moves ~80 px per 60 Hz
    # frame. Stretching to 450 ms tested as slow and viscous.
    DURATION_MS = 240
    # 8 ms samples the wall clock finer than a 60 Hz frame, and because
    # ``update()`` coalesces, extra ticks never cost an extra paint — they
    # only remove the 62.5-vs-60 Hz beat a 16 ms timer produced.
    TICK_MS = 8
    PEAK_ALPHA_LIGHT = 31
    PEAK_ALPHA_DARK = 41

    def __init__(self, widget: QWidget) -> None:
        self._widget = widget
        self._timer = QTimer(widget)
        self._timer.setInterval(self.TICK_MS)
        self._timer.timeout.connect(self._on_tick)
        self._clock = QElapsedTimer()
        self._elapsed = 0
        self._expand_ms = self._duration_ms()
        self._center: QPointF | None = None
        self._color_from: QColor | None = None
        self._color_to: QColor | None = None

    def _duration_ms(self) -> int:
        from sli_ui_toolkit.ui.widgets.buttons.feedback import get_ripple_duration_ms

        return get_ripple_duration_ms()

    def trigger(
        self,
        pos: QPointF,
        *,
        color_from: QColor | None = None,
        color_to: QColor | None = None,
    ) -> None:
        """Запустить волну из точки `pos`.

        Если переданы оба `color_from` и `color_to` — волна интерполирует
        полный цвет (с alpha) от первого ко второму по мере распространения.
        Если хотя бы один None — используется дефолтный overlay (тёмный на
        светлой теме, светлый на тёмной).
        """
        self._center = QPointF(pos)
        self._elapsed = 0
        self._expand_ms = self._duration_ms()
        self._color_from = QColor(color_from) if color_from is not None else None
        self._color_to = QColor(color_to) if color_to is not None else None
        self._clock.start()
        self._timer.start()
        self._widget.update()

    def is_active(self) -> bool:
        return self._center is not None

    def remaining_ms(self) -> int:
        """Milliseconds left in the wave (expansion + fade), or ``0`` idle."""
        if self._center is None:
            return 0
        return max(0, self.total_ms() - self._elapsed)

    def expand_ms(self) -> int:
        """Length of this press's expansion phase (the M3 225 ms)."""
        return self._expand_ms

    def total_ms(self) -> int:
        """Expansion plus the fade-out that follows it."""
        return self._expand_ms + FADE_OUT_MS

    def elapsed_ms(self) -> int:
        """Wall-clock milliseconds since the press started."""
        return self._elapsed

    def cancel(self) -> None:
        """Stop and clear the wave immediately, e.g. when the widget is
        repositioned out from under it (layout reflow) and the animation
        would otherwise keep visibly playing at the wrong spot."""
        if self._center is None and not self._timer.isActive():
            return
        self._clear()
        self._widget.update()

    def _clear(self) -> None:
        self._timer.stop()
        self._elapsed = 0
        self._center = None
        self._color_from = None
        self._color_to = None

    @property
    def center(self) -> QPointF | None:
        return self._center

    @property
    def color_from(self) -> QColor | None:
        return self._color_from

    @property
    def color_to(self) -> QColor | None:
        return self._color_to

    def progress(self) -> float:
        duration = self._expand_ms
        if duration <= 0:
            return 1.0
        return min(1.0, self._elapsed / duration)

    def _on_tick(self) -> None:
        if not self._widget.isVisible():
            if self._center is not None or self._timer.isActive():
                self._clear()
                self._widget.update()
            return
        # Advance by MEASURED time, not by the nominal interval: a GUI thread
        # that spent 20 ms painting used to add those 20 ms to the wave (413 ms
        # for a 280 ms request) and kept 18 frames over the longer span. Any
        # hitch now shortens the remaining frames instead of stretching them.
        delta = int(self._clock.restart()) if self._clock.isValid() else self.TICK_MS
        self._elapsed += max(0, delta)
        if self._elapsed >= self.total_ms():
            self._clear()
        self._widget.update()


class RippleLayer(Layer):
    def applies(self, ctx: DrawContext) -> bool:
        ripple = _ripple_for(ctx)
        if ripple is None or not ripple.is_active():
            return False
        # Shared group ripple is painted once for the whole group capsule
        # (including any layout gap between siblings). Painting per-region
        # with a per-region fill clip left a dead strip in gaps.
        return _is_group_ripple_paint_owner(ctx)

    def draw(self, ctx: DrawContext, tm: ThemeManager) -> None:
        ripple = _ripple_for(ctx)
        if ripple is None:
            return
        center = ripple.center
        if center is None:
            return

        radius_rect = ctx.effective_ripple_rect
        draw_rect = radius_rect if _region_group(ctx) else ctx.effective_rect
        pad_px = float(scaled_px(END_RADIUS_PAD_DP))
        press = center
        center, radius = wave_geometry(press, radius_rect, ripple.progress(), pad_px=pad_px)
        if radius <= 0:
            return
        band_px = wave_edge_band(
            radius, wave_edge_step(press, radius_rect, ripple.expand_ms(), pad_px=pad_px)
        )

        p = ctx.painter
        p.save()
        set_rounded_clip(p, _ripple_clip_path(ctx))
        p.setPen(Qt.PenStyle.NoPen)

        if ripple.color_from is not None and ripple.color_to is not None:
            # Gradient-mode: state-layer заливается color_from на всю поверхность
            # (затирая мгновенно-применившийся новый bg от BackgroundLayer),
            # затем растущий круг color_to «открывает» новое состояние из точки клика.
            p.setBrush(QBrush(ripple.color_from))
            p.drawRect(draw_rect)
            p.setBrush(_soft_disc(center, radius, ripple.color_to, band_px))
            p.drawEllipse(center, radius, radius)
        else:
            # Overlay-mode: полупрозрачная тёмная/светлая прослойка, как M3-state-layer.
            is_dark = tm.is_dark()
            peak = (
                RippleEffect.PEAK_ALPHA_DARK if is_dark else RippleEffect.PEAK_ALPHA_LIGHT
            )
            alpha = int(round(peak * wave_alpha(ripple.elapsed_ms(), ripple.expand_ms())))
            if alpha > 0:
                color = (
                    QColor(255, 255, 255, alpha) if is_dark else QColor(0, 0, 0, alpha)
                )
                p.setBrush(_soft_disc(center, radius, color, band_px))
                p.drawEllipse(center, radius, radius)

        p.restore()


def _ripple_clip_path(ctx: DrawContext) -> QPainterPath:
    """The path the ripple is clipped to — the same shape the background fills.

    A ripple used to be clipped to the widget's uniform ``corner_radius`` plus
    the region's plain rect, so on a region that declares its own
    ``corner_radii`` (the row's "..." plate) the wave painted the region's
    square corners where the background had already rounded them away
    (owner 2026-12-02: "не всегда равен фактической площади кнопки ... не
    учитывает скругление"). The shape now follows the same decision order as
    ``BackgroundLayer.draw``: the widget capsule, then the region's own rounded
    rect when it has ``corner_radii``, else its ``path_fn`` path, else the
    fill-only path (hairline-overlap fix against abutting siblings), else the
    plain rect. Geometry of the wave itself is untouched.
    """
    outer = _widget_clip_path(ctx)
    region_clip = _region_clip_path(ctx)
    if region_clip is None:
        return outer
    return outer.intersected(region_clip)


def _widget_clip_path(ctx: DrawContext) -> QPainterPath:
    """The widget capsule, inset past the border stroke.

    ``BorderLayer`` strokes ON the widget rect and paints before the ripple, so
    a full-bleed clip would tint the border. The inset shrinks the corner radii
    by the same amount — the inset of a rounded rect with radius r has r - 1 —
    which keeps per-corner radii (``corner_radii``) honest instead of falling
    back to the uniform ``corner_radius``.
    """
    inset = 1
    rect = ctx.rect.adjusted(inset, inset, -inset, -inset)
    tl, tr, br, bl = (max(0, int(r) - inset) for r in ctx.corner_radii)
    if ctx.is_footer:
        return rounded_rect_path(rect, (0, 0, br, bl))
    return rounded_rect_path(rect, (tl, tr, br, bl))


def _region_clip_path(ctx: DrawContext) -> QPainterPath | None:
    """Clip contributed by the scoped region, or ``None`` when the capsule is enough."""
    region_rect = ctx.region_rect
    if region_rect is None:
        return None
    # A grouped ripple is painted once over the united group rect (it covers
    # layout gaps between siblings by design), so it clips to that rect, not to
    # one member's plate. When the group IS the widget, the capsule above
    # already states the shape — a plain rect here would square its corners.
    if _region_group(ctx) is not None:
        group_rect = ctx.effective_ripple_rect
        if group_rect == ctx.rect:
            return None
        path = QPainterPath()
        path.addRect(group_rect)
        return path
    if ctx.region_corner_radii is not None:
        return rounded_rect_path(region_rect, ctx.region_corner_radii)
    if _region_has_path_fn(ctx):
        # effective_fill_path == the path_fn path for a path region.
        return QPainterPath(ctx.effective_fill_path)
    # A plain region covering the whole widget has no shape of its own; its
    # rect fill would square off the capsule's rounded corners.
    if region_rect == ctx.rect:
        return None
    # effective_fill_path (not effective_path) keeps the hairline-overlap fix
    # from BackgroundLayer against fractional split boundaries.
    return ctx.effective_fill_path


def _region_has_path_fn(ctx: DrawContext) -> bool:
    if ctx.region_id is None:
        return False
    controller = getattr(ctx.widget, "_controller", None)
    regions = (
        controller.regions
        if controller is not None
        else getattr(ctx.widget, "_regions", [])
    )
    for region in regions:
        if region.id == ctx.region_id:
            return getattr(region, "path_fn", None) is not None
    return False


def _ripple_for(ctx: DrawContext) -> RippleEffect | None:
    if ctx.region_id is not None:
        controller = getattr(ctx.widget, "_controller", None)
        ripple = controller.ripple(ctx.region_id) if controller is not None else None
        if ripple is not None:
            return ripple
        ripples = getattr(ctx.widget, "_region_ripple", {})
        ripple = ripples.get(ctx.region_id)
        if ripple is not None:
            return ripple
    return getattr(ctx.widget, "_ripple", None)


def _region_group(ctx: DrawContext) -> str | None:
    if ctx.region_id is None:
        return None
    controller = getattr(ctx.widget, "_controller", None)
    regions = controller.regions if controller is not None else getattr(ctx.widget, "_regions", [])
    for region in regions:
        if region.id == ctx.region_id:
            return getattr(region, "group", None)
    return None


def _is_group_ripple_paint_owner(ctx: DrawContext) -> bool:
    """True if this scoped region should emit the (possibly shared) ripple.

    Ungrouped regions always own their own ripple. For ``group=``, only the
    first region in the button's region list that belongs to that group paints,
    so a layout gap between siblings is covered once via the united ripple rect.
    """
    group = _region_group(ctx)
    if group is None:
        return True
    if ctx.region_id is None:
        return False
    controller = getattr(ctx.widget, "_controller", None)
    regions = controller.regions if controller is not None else getattr(ctx.widget, "_regions", [])
    for region in regions:
        if getattr(region, "group", None) == group:
            return region.id == ctx.region_id
    return True
