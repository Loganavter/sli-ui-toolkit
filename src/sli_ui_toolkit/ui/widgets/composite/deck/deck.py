"""The deck: a grid of tiles, one of which opens into a stage beside a rail.

Why this exists (owner, 2026-12-03: *"иди думай как сделать хорошо наподобие этого"*, with a page of tiles that
morphs into a mini rail plus one large panel). A settings page that states six pipelines as six stacked forms reads
as a wall of rows; the same six as TILES read at a glance (what is on, which model, how much), and the parameters of
one stage are one click away.

The reference is a browser page using CSS grid plus the Web Animations API. Qt has neither, so this widget is built
from the two things Qt does have:

* **absolute placement.** A `QLayout` cannot animate its children, so the deck places its tiles itself and animates
  their `geometry`. That is what makes the rail slide and the stage grow instead of snapping;
* **one state machine.** `grid` (all tiles, equal) → `open` (one stage + a mini rail) → `grid`. Nothing else exists,
  so there is no third "in between" state to get stuck in.

What it deliberately does NOT do: SCALE a tile's CONTENT. The reference scales a DOM node; a Qt widget is painted at
its own size, and scaling a form would scale its font hinting into mush. Instead a `morph` property paints the face's
icon scale and label alpha while the frame grows - the content fades in, it is never scaled or swapped, and every
control stays legible at every moment. Painted alpha means no `QGraphicsOpacityEffect` offscreen pass per frame.

API (a host builds tiles, then listens):

    deck = TileDeck(parent)
    deck.add_tile("upscale", title="Upscale", detail="2x", icon=icon, accent=QColor("#0ea5e9"))
    deck.tile("upscale").set_panel(form_widget)      # the real controls, reparented
    deck.opened.connect(on_opened)                    # tile id
    deck.open("upscale") / deck.close() / deck.toggle("upscale")
"""

from __future__ import annotations

from PySide6.QtCore import (Property, QEasingCurve, QPoint, QPointF, QPropertyAnimation, QRect, QSize, Qt,
                            Signal)
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QPainter, QPen
from PySide6.QtWidgets import QApplication, QStyle, QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_font import ui_font
from sli_ui_toolkit.ui.managers.ui_metrics import connect_ui_metrics
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.helpers.icon_pixmap import normalized_icon_pixmap
from sli_ui_toolkit.ui.widgets.helpers.paint_device import painter_dpr

# -- design geometry (multiplied through `scaled_px`, never cached at import) -----------------------------
#: A tile in the grid: tall enough for an icon, a name and one detail line, and wide enough that five fit a
#: full-width settings column at 1.0.
TILE_HEIGHT = 104
#: The rail's width while one tile is open: a mini tile plus the deck's own padding.
RAIL_WIDTH = 72
#: A mini tile in the rail - square, so the icon stays centred and the label is elided, never wrapped.
MINI_SIZE = 60
#: Between tiles, and around the deck.
GAP = 12
#: The stage never renders shorter than this even when a panel's hint is tiny (a form with one row would collapse).
STAGE_MIN_HEIGHT = 176
#: ... and never longer than this: a taller panel scrolls inside itself (the host does that), the deck does not grow
#: without bound and push the page's other cards off screen.
STAGE_MAX_HEIGHT = 420
#: The style hint's 200 ms desktop default maps here. The LIVE duration is derived from
#: `QStyle.SH_Widget_Animation_Duration` and clamped to 320-400 ms (plan-tile-deck-motion-2026-12-04, P1); this
#: constant is the documented budget for hosts that quote it, not a hard-coded duration.
ANIM_MS = 360
MOTION_MIN_MS = 320
MOTION_MAX_MS = 400


def _motion_curve() -> QEasingCurve:
    """The mockup's cubic-bezier(.22, 1, .36, 1); OutQuint where PySide6 predates 6.12.

    The bezier's end point must stay exactly (1, 1) or Qt warns and falls back to linear.
    """
    if hasattr(QEasingCurve, "fromCubicBezier"):
        # PySide6-stubs predates 6.12's static factory; the runtime has it (guarded by hasattr above).
        return QEasingCurve.fromCubicBezier(QPointF(0.22, 1.0), QPointF(0.36, 1.0))  # type: ignore[attr-defined]
    return QEasingCurve(QEasingCurve.Type.OutQuint)


class DeckTile(QWidget):
    """ONE tile: a face that opens it, and the panel it opens into.

    The tile paints its own shell (surface, 1 px border, rounded) and its face (icon, name, detail). When it opens, a
    real child widget - the host's form - is placed under a header with the name and a close button. The tile never
    reaches into that widget: it is reparented, and every signal the host already connected keeps working.
    """

    #: Emitted when the face is activated (a click, Space or Return). The deck answers by opening this tile.
    activated = Signal(str)
    #: Emitted when the panel's close button is pressed.
    closed = Signal(str)

    RADIUS = 16

    def __init__(self, tile_id: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._id = str(tile_id)
        self._title = ""
        self._detail = ""
        self._icon: QIcon | None = None
        self._accent: QColor | None = None
        self._state = "grid"            # grid | mini | open
        self._panel: QWidget | None = None
        #: The box the deck is animating this tile toward. The panel is laid out against THIS (once), never
        #: against an intermediate frame - otherwise a form re-wraps its text on every tick.
        self._final_geometry: QRect | None = None
        #: Painted content progress (0 = hidden, 1 = fully shown), animated alongside `geometry`.
        self._morph = 1.0
        self._hover = False
        #: The stage header's close control: a real Button, so the stage can always be left without hunting for a key.
        from sli_ui_toolkit.ui.widgets.buttons import Button as _Button

        self._close = _Button(text="\u00d7", parent=self, variant="ghost", size=(24, 24))
        self._close.setObjectName(f"deckClose_{tile_id}")
        self._close.setToolTip("Close")
        self._close.clicked.connect(lambda _checked=False: self.closed.emit(self._id))
        self._close.hide()
        self._header_font = ui_font(pixel_size=11, bold=True)
        self._detail_font = ui_font(pixel_size=10)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        try:
            ThemeManager.get_instance().theme_changed.connect(self.update)
        except Exception:  # pragma: no cover - a manager without a theme
            pass
        connect_ui_metrics(self, self._metrics_changed)

    # -- content -------------------------------------------------------------------------------------

    def tile_id(self) -> str:
        return self._id

    def state(self) -> str:
        return self._state

    def set_content(self, *, title: str, detail: str = "", icon: QIcon | None = None,
                    accent: QColor | None = None) -> None:
        """State what the face says. `detail` is the one line under the name (a model, a factor, "off")."""
        self._title = str(title or "")
        self._detail = str(detail or "")
        self._icon = icon
        self._accent = QColor(accent) if accent is not None else None
        self.setAccessibleName(self._title)
        self.update()

    def set_title(self, title: str) -> None:
        """Restate only the name - a host whose captions come from a catalogue sets it on every language pass."""
        title = str(title or "")
        if title == self._title:
            return
        self._title = title
        self.setAccessibleName(title)
        self.update()

    def set_detail(self, detail: str) -> None:
        """Restate only the detail line - the live fact a host keeps up to date (a factor, a model, on/off)."""
        detail = str(detail or "")
        if detail == self._detail:
            return
        self._detail = detail
        self.update()

    def set_panel(self, panel: QWidget | None) -> None:
        """Hand the stage widget over. It is reparented to the tile and only shown while the tile is open."""
        if self._panel is not None and self._panel is not panel:
            self._panel.setParent(None)
        self._panel = panel
        if panel is not None:
            panel.setParent(self)
            panel.setVisible(self._state == "open")
            self._place_panel()
        self.updateGeometry()

    def panel(self) -> QWidget | None:
        return self._panel

    # -- morph ---------------------------------------------------------------------------------------

    def _morph_value(self) -> float:
        return self._morph

    def setMorph(self, value: float) -> None:  # noqa: N802 - a Qt-style property setter
        """Painted content progress, clamped to [0, 1].

        It is a real Qt property so `QPropertyAnimation(tile, b"morph")` can drive it. No `QGraphicsOpacityEffect`:
        that would render the whole panel subtree to an offscreen pixmap on every frame (Qt Creator and
        KMessageWidget both paint opacity themselves for this reason).
        """
        value = max(0.0, min(1.0, float(value)))
        if value == self._morph:
            return
        self._morph = value
        self.update()

    morph = Property(float, _morph_value, setMorph)

    # -- state ---------------------------------------------------------------------------------------

    def _set_state(self, state: str) -> None:
        if state == self._state:
            return
        self._state = state
        self.setCursor(Qt.CursorShape.PointingHandCursor if state != "open" else Qt.CursorShape.ArrowCursor)
        if self._panel is not None:
            self._panel.setVisible(state == "open")
            self._place_panel()
        self._close.setVisible(state == "open")
        self._place_close()
        self.update()

    # -- geometry ------------------------------------------------------------------------------------

    def header_height(self) -> int:
        return scaled_px(34)

    def set_final_geometry(self, rect: QRect) -> None:
        """The box this tile is heading for; called once per transition by the deck, before the animation.

        The panel and the close control are positioned against THIS box. While the frame grows, Qt clips the panel
        to the tile, so the content is REVEALED instead of re-laid out at every intermediate width.
        """
        self._final_geometry = QRect(rect)
        self._place_panel()
        self._place_close()
        self.update()

    def _place_close(self) -> None:
        pad = scaled_px(6)
        size = self._close.width() or scaled_px(24)
        width = self._final_geometry.width() if self._final_geometry is not None else self.width()
        self._close.move(max(pad, width - size - pad),
                         max(0, (self.header_height() - size) // 2))

    def _place_panel(self) -> None:
        """Give the stage widget its FINAL body rect - also while the tile is closed.

        A hidden widget still runs its layout, and its children keep the DEFAULT 640x480 they were built with: a
        host's fit rules read those widths (measured 2026-12-03: a label inside a closed stage reported 520 px in a
        470 px column). Using the final box (not the live `self.width()`) means the form is laid out ONCE; the
        growing frame merely clips it, which is what the reference's panel reveal reads like.
        """
        if self._panel is None:
            return
        box = self._final_geometry if self._final_geometry is not None else self.geometry()
        pad = scaled_px(GAP) // 2
        top = self.header_height()
        self._panel.setGeometry(pad, top, max(0, box.width() - 2 * pad), max(0, box.height() - top - pad))

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().resizeEvent(event)
        # NOT `_place_panel()`: an animation frame is a resize, and the panel must keep its final box through it.
        # The deck calls `set_final_geometry` for the real targets (including an outside resize of the deck).
        self._place_close()

    # -- input ---------------------------------------------------------------------------------------

    def enterEvent(self, event) -> None:  # noqa: N802 - Qt API
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt API
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt API
        if event.button() == Qt.MouseButton.LeftButton and self._state != "open" and self.rect().contains(event.position().toPoint()):
            self.activated.emit(self._id)
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt API
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter) and self._state != "open":
            self.activated.emit(self._id)
            event.accept()
            return
        super().keyPressEvent(event)

    # -- paint ---------------------------------------------------------------------------------------

    def _colour(self, token: str, fallback: str) -> QColor:
        try:
            colour = ThemeManager.get_instance().try_get_color(token)
        except Exception:  # pragma: no cover - a manager without a theme
            colour = None
        return QColor(colour) if colour is not None else QColor(fallback)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(0, 0, -1, -1)
        radius = scaled_px(self.RADIUS)
        surface = self._colour("surface.background", "#2c313c")
        border = self._colour("dialog.border", "#3a4150")
        if self._state == "open":
            surface = self._colour("surface.page", "#252a33")
        elif self._hover:
            surface = self._colour("button.toggle.background.hover", "#343b47")
        p.setPen(QPen(border, 1))
        p.setBrush(surface)
        p.drawRoundedRect(rect, radius, radius)

        if self._state == "open":
            self._paint_header(p, rect, radius)
            return
        self._paint_face(p, rect)

    def _paint_face(self, p: QPainter, rect: QRect) -> None:
        mini = self._state == "mini"
        accent = self._accent or self._colour("accent", "#4aa3ff")
        icon_px = scaled_px(20 if mini else 26)
        centre_x = rect.center().x()
        p.save()
        try:
            # The face fades in with `morph`; its icon grows 0.7 -> 1.0. Painting alpha ourselves is what keeps
            # this a single pass - a QGraphicsOpacityEffect would render the subtree offscreen on every tick.
            p.setOpacity(self._morph)
            drawn_px = max(1, int(icon_px * (0.7 + 0.3 * self._morph)))
            if self._icon is not None and not self._icon.isNull():
                icon_rect = QRect(centre_x - drawn_px // 2, rect.top() + (scaled_px(8) if mini else scaled_px(16)),
                                  drawn_px, drawn_px)
                # Rasterize at the PAINT DEVICE's ratio, not the application's (QIcon.pixmap's default):
                # under fractional scaling those differ and thin strokes go ragged.
                p.drawPixmap(icon_rect, normalized_icon_pixmap(self._icon, drawn_px, dpr=painter_dpr(p)))
            elif accent is not None:
                # No icon: an accent dot, so the tile still carries its colour.
                r = scaled_px(5)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(accent)
                p.drawEllipse(QPoint(centre_x, rect.top() + scaled_px(20)), r, r)

            title_font = self._header_font
            detail_font = self._detail_font
            p.setFont(title_font)
            p.setPen(self._colour("dialog.text", "#e8ebf2"))
            fm = QFontMetrics(title_font)
            if mini:
                return                  # a mini tile is its icon only; the header says the name when it opens
            title_rect = QRect(scaled_px(8), rect.top() + scaled_px(50), rect.width() - scaled_px(16), fm.height())
            p.drawText(title_rect, int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
                       fm.elidedText(self._title, Qt.TextElideMode.ElideRight, title_rect.width()))
            if self._detail:
                p.setFont(detail_font)
                p.setPen(self._colour("label.text.muted", "#9aa3b2"))
                dfm = QFontMetrics(detail_font)
                detail_rect = QRect(scaled_px(8), title_rect.bottom() + scaled_px(2),
                                    self.width() - scaled_px(16), dfm.height())
                p.drawText(detail_rect, int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
                           dfm.elidedText(self._detail, Qt.TextElideMode.ElideRight, detail_rect.width()))
        finally:
            p.restore()

    def _paint_header(self, p: QPainter, rect: QRect, radius: int) -> None:
        height = self.header_height()
        header = QRect(rect.left(), rect.top(), rect.width(), height)
        p.save()
        # The header is a band of the tile's own shell: a slightly raised fill, clipped to the tile's top corners.
        p.setClipRect(header)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._colour("dialog.button.hover", "#343b47"))
        p.drawRoundedRect(rect, radius, radius)
        p.restore()
        p.save()
        try:
            # The header's own content fades in on the same `morph` as the face - the shell is always there,
            # but neither the accent strip nor the name pops into existence at frame 0.
            p.setOpacity(self._morph)
            accent = self._accent or self._colour("accent", "#4aa3ff")
            strip = QRect(rect.left() + scaled_px(GAP), header.center().y() - scaled_px(6), scaled_px(3), scaled_px(12))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(accent)
            p.drawRoundedRect(strip, scaled_px(2), scaled_px(2))
            p.setFont(self._header_font)
            p.setPen(self._colour("dialog.text", "#e8ebf2"))
            fm = QFontMetrics(self._header_font)
            text_rect = QRect(strip.right() + scaled_px(8), header.top(),
                              max(0, header.width() - strip.right() - scaled_px(72)), header.height())
            p.drawText(text_rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                       fm.elidedText(self._title, Qt.TextElideMode.ElideRight, text_rect.width()))
        finally:
            p.restore()

    # -- scale ---------------------------------------------------------------------------------------

    def _metrics_changed(self, _axes=None) -> None:
        self._header_font = ui_font(pixel_size=11, bold=True)
        self._detail_font = ui_font(pixel_size=10)
        self._place_panel()
        self.updateGeometry()
        self.update()


class TileDeck(QWidget):
    """The grid, the rail and the stage: one open tile at a time, and the frames that move between them.

    The deck owns the geometry; the host owns the CONTENT (each tile's `set_panel`). Nothing here reads a form's
    values - a host listens to `opened`/`closed` if it needs to refresh something when a stage comes up. The rail is
    a fixed column of mini tiles BESIDE the stage (`target_rects`), not an overlay on it - Qt has no `position: sticky`,
    and a sibling column is the surveyed Qt pattern.
    """

    #: A tile was opened (its id).
    opened = Signal(str)
    #: The deck went back to the grid; the id is the tile that was open.
    closed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._tiles: list[DeckTile] = []
        self._columns = 5
        self._open: str | None = None
        self._animated = True
        #: ONE animation per tile, created once and RETARGETED. A parallel group that is `clear()`ed and refilled was
        #: the first version and it is what produced `QAnimationGroup::animationAt: index is out of bounds`: a
        #: `setFixedHeight` inside the relayout fired `resizeEvent`, which re-entered the layout and cleared the group
        #: while it was starting. Nothing here is ever deleted mid-flight, so that class of warning cannot happen.
        self._tile_anims: dict[str, QPropertyAnimation] = {}
        #: The face's content progress, one `morph` animation per tile, started with its geometry animation.
        self._morph_anims: dict[str, QPropertyAnimation] = {}
        #: Re-entrancy guard: a geometry change asks the deck's layout to re-run while it already IS running.
        self._place_guard = False
        connect_ui_metrics(self, lambda _axes=None: self._relayout(animate=False))

    # -- composition ---------------------------------------------------------------------------------

    def add_tile(self, tile_id: str, *, title: str = "", detail: str = "", icon: QIcon | None = None,
                 accent: QColor | None = None) -> DeckTile:
        """Add one tile. `title` may be empty: a host whose captions come from a translation catalogue fills the
        faces in its own `retranslate` (`set_content`), so the first language pass is not a second build."""
        tile = DeckTile(str(tile_id), self)
        # A name the control channel and the tests can address: a face is not a Button, so `click:` needs the widget.
        tile.setObjectName(f"deckTile_{tile_id}")
        tile.set_content(title=title, detail=detail, icon=icon, accent=accent)
        tile.activated.connect(self.toggle)
        tile.closed.connect(lambda _tile_id: self.close())
        tile.show()
        self._tiles.append(tile)
        self._relayout(animate=False)
        return tile

    def tile(self, tile_id: str) -> DeckTile | None:
        for tile in self._tiles:
            if tile.tile_id() == str(tile_id):
                return tile
        return None

    def tiles(self) -> list[DeckTile]:
        return list(self._tiles)

    def current(self) -> str | None:
        return self._open

    def set_columns(self, columns: int) -> None:
        self._columns = max(1, int(columns))
        self._relayout(animate=False)

    def set_animated(self, animated: bool) -> None:
        """Turn the frames off (tests, and a host that must rebuild geometry in one pass)."""
        self._animated = bool(animated)
        if not self._animated:
            # Settle any in-flight frame AND its morph: a tile must not be left half-faded.
            self._relayout(animate=False)

    # -- state ---------------------------------------------------------------------------------------

    def open(self, tile_id: str) -> None:
        if self.tile(tile_id) is None or self._open == str(tile_id):
            return
        self._open = str(tile_id)
        self._relayout(animate=True)
        self.opened.emit(self._open)

    def close(self) -> None:
        if self._open is None:
            return
        previous = self._open
        self._open = None
        self._relayout(animate=True)
        self.closed.emit(previous)

    def toggle(self, tile_id: str) -> None:
        self.close() if self._open == str(tile_id) else self.open(tile_id)

    # -- geometry ------------------------------------------------------------------------------------

    def _grid_columns(self) -> int:
        """The grid's column count: the host's wish, reduced until every tile fits the deck's width.

        A fixed five-across row was the first version and clipped the last tile in RVE's ~500 px settings column
        (measured live 2026-12-03): the grid is a function of the width, not of the tile count.
        """
        wanted = max(1, min(self._columns, len(self._tiles) or 1))
        if not self.width() or wanted == 1:
            return wanted
        gap = scaled_px(GAP)
        narrowest = scaled_px(120)
        fits = (self.width() + gap) // (narrowest + gap)
        return max(1, min(wanted, int(fits)))

    def _tile_size(self) -> tuple[int, int]:
        columns = self._grid_columns()
        gap = scaled_px(GAP)
        width = max(scaled_px(120), (self.width() - gap * (columns - 1)) // columns)
        return width, scaled_px(TILE_HEIGHT)

    def _stage_height(self) -> int:
        tile = self.tile(self._open) if self._open is not None else None
        panel = tile.panel() if tile is not None else None
        hint = 0
        if panel is not None:
            hint = panel.sizeHint().height() + tile.header_height() + scaled_px(GAP) // 2
        return max(scaled_px(STAGE_MIN_HEIGHT), min(scaled_px(STAGE_MAX_HEIGHT), max(hint, scaled_px(STAGE_MIN_HEIGHT))))

    def target_rects(self) -> dict[str, QRect]:
        """Where every tile belongs RIGHT NOW, in the deck's own coordinates (`resizeEvent` and `_relayout` use it;
        a test reads it without waiting for an animation)."""
        gap = scaled_px(GAP)
        if self._open is None:
            width, height = self._tile_size()
            columns = self._grid_columns()
            rects = {}
            for index, tile in enumerate(self._tiles):
                row, column = divmod(index, columns)
                rects[tile.tile_id()] = QRect(column * (width + gap), row * (height + gap), width, height)
            return rects
        rail = scaled_px(RAIL_WIDTH)
        mini = scaled_px(MINI_SIZE)
        stage_left = rail + gap
        stage_width = max(scaled_px(180), self.width() - stage_left)
        height = self._stage_height()
        rects = {}
        rail_index = 0
        for tile in self._tiles:
            if tile.tile_id() == self._open:
                rects[tile.tile_id()] = QRect(stage_left, 0, stage_width, height)
            else:
                rects[tile.tile_id()] = QRect((rail - mini) // 2, rail_index * (mini + gap), mini, mini)
                rail_index += 1
        return rects

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt API
        """Height from the mode, WIDTH from the host - never the other way round.

        A hint that named the grid's own width fed the page's scroll content (measured 2026-12-03: content 648 px in a
        470 px viewport, and every row inside the opened stage clipped). A deck fills the column it is given and
        reduces its columns to fit; it must not ask for a width.
        """
        rects = self.target_rects().values()
        if not rects:
            return QSize(0, 0)
        bottom = max(r.bottom() for r in rects)
        return QSize(0, bottom + 1)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt API
        return QSize(0, self.sizeHint().height())

    def _relayout(self, *, animate: bool) -> None:
        """Place every tile at its target - through its own geometry animation, or in one pass.

        The guard covers the HEIGHT change too: `setFixedHeight` resizes this widget, `resizeEvent` asks for a layout,
        and a layout started from inside a layout used to clear a running animation group (the `animationAt` warning,
        measured 2026-12-03). One pass, one owner.
        """
        if self._place_guard:
            return
        self._place_guard = True
        try:
            targets = self.target_rects()
            # Give every tile its FINAL box BEFORE a frame is drawn: the panel is laid out against that box once,
            # not re-laid out at each width the geometry animation passes through.
            for tile in self._tiles:
                target = targets.get(tile.tile_id())
                if target is not None:
                    tile.set_final_geometry(target)
            for tile in self._tiles:
                if tile.tile_id() == self._open:
                    tile._set_state("open")
                elif self._open is not None:
                    tile._set_state("mini")
                else:
                    tile._set_state("grid")
            moving = bool(self._animated and animate and self.isVisible() and self._duration_ms() > 0)
            for tile in self._tiles:
                target = targets.get(tile.tile_id())
                if target is None:
                    continue
                anim = self._tile_anims.get(tile.tile_id())
                morph_anim = self._morph_anims.get(tile.tile_id())
                if not moving or tile.geometry().isEmpty() or tile.geometry() == target:
                    if anim is not None:
                        anim.stop()
                    if morph_anim is not None:
                        morph_anim.stop()
                    tile.setGeometry(target)
                    tile.setMorph(1.0)          # a settled tile shows all its content
                    continue
                anim = anim or self._tile_animation(tile)
                morph_anim = morph_anim or self._morph_animation(tile)
                if anim.state() == QPropertyAnimation.State.Running and anim.endValue() == target:
                    # ALREADY HEADING THERE (`QWidgetAnimator`'s own dedupe): restarting a running animation to the
                    # same end value is what makes a second click flash the frame.
                    continue
                # RETARGET: a resize or a second click mid-flight continues from where the tile IS. `start()` on a
                # running animation is a NO-OP in Qt - the clock keeps its fraction and the tile jumps - so the stop
                # is not politeness, it is the correctness (verified against Qt 6.12 and lxqt-panel/flameshot, which
                # both retarget exactly this way). An unset start value is the one from CREATION (`setEndValue` alone
                # re-interpolates from it and jumps), so `setStartValue(current)` is load-bearing.
                anim.stop()
                anim.setStartValue(tile.geometry())
                anim.setEndValue(target)
                anim.start()
                # The face fades in on the SAME clock: fresh transition starts at 0 (set explicitly, so frame 0 is
                # blank rather than the old full-opacity face), a retarget continues from the morph's current value.
                was_morphing = morph_anim.state() == QPropertyAnimation.State.Running
                morph_anim.stop()
                morph_anim.setStartValue(tile.morph if was_morphing else 0.0)
                morph_anim.setEndValue(1.0)
                if not was_morphing:
                    tile.setMorph(0.0)
                morph_anim.start()
            tile = self.tile(self._open) if self._open is not None else None
            if tile is not None:
                self._fade_panel(tile, animate=moving)
            self._sync_height()
        finally:
            self._place_guard = False

    def _tile_animation(self, tile: DeckTile) -> QPropertyAnimation:
        """The tile's ONE geometry animation: parented to the deck, created on first use, retargeted for ever after."""
        anim = self._tile_anims.get(tile.tile_id())
        if anim is None:
            anim = QPropertyAnimation(tile, b"geometry", self)
            anim.setDuration(self._duration_ms())
            anim.setEasingCurve(_motion_curve())
            self._tile_anims[tile.tile_id()] = anim
        return anim

    def _morph_animation(self, tile: DeckTile) -> QPropertyAnimation:
        """The face's paint-progress animation: same duration and curve as the frame it rides on."""
        anim = self._morph_anims.get(tile.tile_id())
        if anim is None:
            anim = QPropertyAnimation(tile, b"morph", self)
            anim.setDuration(self._duration_ms())
            anim.setEasingCurve(_motion_curve())
            self._morph_anims[tile.tile_id()] = anim
        return anim

    @staticmethod
    def _duration_ms() -> int:
        """Derive the morph budget from `SH_Widget_Animation_Duration`, then clamp it to 320-400 ms.

        The hint is 200 in Qt's desktop styles; the mockup's 520 ms is a web convention, so the desktop budget is
        scaled (200 -> 360) and the reference's RATIOS are kept. A hint of 0 means "animations disabled" (a
        reduced-motion desktop or a platform that wants none): return 0 so `_relayout` places in one pass.
        """
        try:
            hint = int(QApplication.style().styleHint(QStyle.StyleHint.SH_Widget_Animation_Duration))
        except Exception:  # pragma: no cover - a style that cannot answer: assume the desktop default
            hint = 200
        if hint <= 0:
            return 0
        return max(MOTION_MIN_MS, min(MOTION_MAX_MS, int(hint * ANIM_MS / 200.0 + 0.5)))

    def isAnimating(self) -> bool:  # noqa: N802 - the toolkit's camelCase for a query
        return any(anim.state() == QPropertyAnimation.State.Running
                   for anim in (*self._tile_anims.values(), *self._morph_anims.values()))

    def _fade_panel(self, tile: DeckTile, *, animate: bool) -> None:
        """Reveal the stage's content - by CLIPPING, not by fading it.

        The first version wrapped the panel in a `QGraphicsOpacityEffect`. That effect renders the whole subtree to an
        offscreen pixmap on every tick, is documented as unsupported for OpenGL-backed children, and disables the
        widget's opaque optimisations - Qt Creator skips its fades on whole platforms for exactly this. The panel sits
        inside a frame that is already growing, so it is clipped by the tile while the animation runs: the content is
        REVEALED, which is the same read as a fade without a second render pass.
        """
        panel = tile.panel()
        if panel is None:
            return
        panel.setVisible(True)
        panel.raise_()

    def _sync_height(self) -> None:
        """The deck's own height follows the mode: a grid is rows of tiles, an open deck is its stage."""
        wanted = int(self.sizeHint().height())
        if wanted > 0 and wanted != self.height():
            self.setFixedHeight(wanted)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().resizeEvent(event)
        # A resize is not a transition: place everything at its target, no frames. The guard is what breaks the
        # `setFixedHeight -> resizeEvent -> relayout` cycle; a resize that arrives from the outside (the user dragging
        # the splitter) retargets the tiles that are still moving, from where they are.
        if self._place_guard:
            return
        self._relayout(animate=False)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt API
        if event.key() == Qt.Key.Key_Escape and self._open is not None:
            self.close()
            event.accept()
            return
        super().keyPressEvent(event)
