"""The deck: a grid of tiles, one of which opens into a stage beside a rail.

Why this exists (owner, 2026-12-03: *"иди думай как сделать хорошо наподобие этого"*, with a page of tiles that
morphs into a mini rail plus one large panel). A settings page that states six pipelines as six stacked forms reads
as a wall of rows; the same six as TILES read at a glance (what is on, which model, how much), and the parameters of
one stage are one click away.

The reference is a browser page using CSS grid plus the Web Animations API. Qt has neither, so this widget is built
from the two things Qt does have:

* **absolute placement.** A `QLayout` cannot animate its children, so the deck places its tiles itself;
* **one state machine.** `grid` (all tiles, equal) → `open` (one stage + a mini rail) → `grid`. Nothing else exists,
  so there is no third "in between" state to get stuck in;
* **the transition animates a SNAPSHOT painted over the live tree.** The reference (Telegram Desktop's
  `PanelAnimation` / `PopupMenu`) grabs its settled content once and paints one image per tick from a single progress
  value. Here the deck grabs the settled `from` and `to` renderings once per transition and paints one composite frame
  per tick in a dedicated overlay child that is raised above every tile: the two layouts crossfade and the opened card
  is a moving window (the destination card scaled into an interpolated box) between its old and new boxes. State flags,
  the panel body and the deck's fixed height are resolved BEFORE the first frame, so no frame can flip a radius, erase
  a name or open the stage at full size while the card is still small.

What stays LIVE during a transition, and why: the tiles, their hosted pictures and the open panel keep their real
visibility, enabled state and focus. A host owns that contract - RVE's `general_settings._deck_opened` runs
synchronously on `opened`, focuses the panel and measures it one event-loop turn later, and Qt refuses `setFocus` on a
hidden or disabled widget (a hidden panel also measures 640x480). So the overlay is the input gate instead of the deck:
it is mouse-opaque (`NoFocus`, so a click cannot move focus) and a `QApplication` event filter swallows
key/shortcut events aimed at the deck's subtree while the clock runs. Disabling or hiding the deck is forbidden - it
would break that synchronous open.

API (a host builds tiles, then listens):

    deck = TileDeck(parent)
    deck.add_tile("upscale", title="Upscale", detail="2x", icon=icon, accent=QColor("#0ea5e9"))
    deck.tile("upscale").set_panel(form_widget)      # the real controls, reparented into the body scroller
    deck.tile("upscale").set_face_picture(preview)   # host-owned preview, placed by the deck
    deck.tile("upscale").set_header_picture(preview) # ... and its mate in the open stage's header
    deck.opened.connect(on_opened)                    # tile id
    deck.open("upscale") / deck.close() / deck.toggle("upscale")

The mockup (`tiles(1).html`) supplies the geometry: a 190 wide grid card at 24 px radius, 96x88 mini tiles, a
SQUARE picture slot above a bottom-centred name block, a 128x80 stage-header slot, and 20 px of body padding. The
card's height is derived from that square slot plus the pads and the name strip (`TILE_HEIGHT`), so a 1:1 preview
fits whole. The card is ONE design box resolved at the live `UiScale` factor: the deck's own width picks how many
cards fit a row (and leaves the rest as margin), it never stretches or squashes one. Both picture slots are rounded 16/12 px plates, and
a hosted preview is masked to its slot so a child widget cannot paint square corners over the plate. The deck
strokes ONE 1 px border last, after every fill, so all four edges read the same width; and a panel taller than
the stage cap scrolls inside a frame-less `OverlayScrollArea` instead of being clipped at the bottom.
"""

from __future__ import annotations

from typing import cast

from PySide6.QtCore import (Property, QEasingCurve, QEvent, QLineF, QPointF, QPropertyAnimation, QRect, QRectF,
                            QSize, Qt, QTimer, Signal)
from PySide6.QtGui import (QColor, QFontMetrics, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
                           QRegion)
from PySide6.QtWidgets import QApplication, QStyle, QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.nav_rows import group_visual_rows
from sli_ui_toolkit.ui.managers.ui_font import ui_font
from sli_ui_toolkit.ui.managers.ui_metrics import connect_ui_metrics
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.atomic.focus_ring import paint_focus_ring
from sli_ui_toolkit.ui.widgets.atomic.minimalist_scrollbar import OverlayScrollArea
from sli_ui_toolkit.ui.widgets.helpers.icon_pixmap import normalized_icon_pixmap
from sli_ui_toolkit.ui.widgets.helpers.paint_device import painter_dpr

# -- design geometry (design px, multiplied through `scaled_px`, never cached at import) -----------------
#: The mockup's grid slot (`tiles(1).html`): 190 wide at its own column, 24 radius. ONE card box for every tile of
#: the deck, resolved through `scaled_px` at the live `UiScale` factor and NEVER from the deck's own width or height:
#: a wider settings column changes how many cards stand in a row and leaves the excess as margin, while the card
#: itself changes only when the UI factor does (owner, 2026-12-04: "нужно убрать скейлинг по ширине и высоте у этих
#: карточек за исключением изменения размера всего интерфейса UI").
TILE_WIDTH = 190
#: The rail's width while one tile is open: a mini tile plus the deck's own padding.
RAIL_WIDTH = 112
#: A mini tile in the rail - 96x88, not square: the picture slot keeps the mockup's aspect.
MINI_SIZE = 96
MINI_HEIGHT = 88
#: Between tiles, and around the deck.
GAP = 16
#: Corner radii, all design px (mockup `tiles(1).html`).
TILE_RADIUS = 24
MINI_RADIUS = 16
FACE_PICTURE_RADIUS = 16
HEADER_PICTURE_RADIUS = 12
BODY_CARD_RADIUS = 16
#: Face: 8 px sides, 8 px top, 10 px bottom, 8 px between the picture slot and the name block, and a 38 px strip
#: reserved for the name line, its 2 px gap and the detail line (20 + 2 + 15 at the default metrics, plus one spare
#: pixel so a taller hinted face cannot push the detail baseline into the bottom pad).
FACE_PAD_X = 8
FACE_PAD_TOP = 8
FACE_PAD_BOTTOM = 10
FACE_GAP = 8
FACE_NAME_BLOCK = 38
#: The face's picture slot is SQUARE: its side is the card's inner width (`190 - 2 * 8 = 174`), so a 1:1 preview
#: fits whole instead of being covered and cut top and bottom (owner, 2026-12-05: "по высоте немного квадратные
#: гифки не влазят, где-то на пикселей 8 обрезается"). The card's height is DERIVED from that side plus the strip
#: below it - never a separate magic number, so the slot can never drift back out of square.
FACE_SLOT = TILE_WIDTH - 2 * FACE_PAD_X
TILE_HEIGHT = FACE_PAD_TOP + FACE_SLOT + FACE_GAP + FACE_NAME_BLOCK + FACE_PAD_BOTTOM
#: Stage header: `padding: 18px 20px` (vertical/horizontal), 14 px gaps, a 128x80 picture, a 22 px title and a
#: 40 px circular close control on a surface plate.
HEADER_PAD_X = 20
HEADER_PAD_Y = 18
HEADER_GAP = 14
HEADER_PICTURE_W = 128
HEADER_PICTURE_H = 80
HEADER_TITLE_PX = 22
CLOSE_SIZE = 36
#: The close control's glyph: a 24 px viewBox drawn at 18 px inside a 36 px circular plate.
CLOSE_ICON = 18
#: Stage body padding; cards inside it own a 16 px radius and their own plate (see BODY_CARD_RADIUS).
BODY_PAD = 20
#: Accent wash over the surface: 10 % on a resting face (the mockup's gradient, which mostly shows in the name
#: strip because the picture covers the slot), 8 % more on hover, 12 % for the header band.
FACE_ACCENT = 0.10
FACE_HOVER_ACCENT = 0.08
HEADER_ACCENT = 0.12
#: The stage never renders shorter than this even when a panel's hint is tiny (a form with one row would collapse).
STAGE_MIN_HEIGHT = 176
#: ... and never narrower than this: with the rail, it is the deck's narrowest open box (`minimumSizeHint`).
STAGE_MIN_WIDTH = 180
#: ... and never longer than this: a taller panel scrolls inside itself (the deck does that now, in an
#: internal overlay scroll area), the deck does not grow without bound and push the page off screen.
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


def _tint(surface: QColor, accent: QColor, fraction: float) -> QColor:
    """The mockup's wash: *fraction* of `accent` over an opaque `surface`.

    Both tokens are opaque, so a plain channel lerp IS the composite - there is no transparency to resolve. Alpha
    stays 255: a translucent fill would let the page behind the tile change the wash between themes.
    """
    amount = max(0.0, min(1.0, float(fraction)))
    return QColor(
        int(round(surface.red() + (accent.red() - surface.red()) * amount)),
        int(round(surface.green() + (accent.green() - surface.green()) * amount)),
        int(round(surface.blue() + (accent.blue() - surface.blue()) * amount)),
    )


class DeckTile(QWidget):
    """ONE tile: a face that opens it, and the panel it opens into.

    The tile paints its own shell (surface, one 1 px stroke LAST, rounded) and its face (picture slot, bottom-centred
    name and detail). When it opens, the host's form is placed in a frame-less scroller under a header with a picture
    slot, a title and a close button. The tile never reaches into that form: it is reparented, and every signal the
    host already connected keeps working.
    """

    #: Emitted when the face is activated (a click, Space or Return). The deck answers by opening this tile.
    activated = Signal(str)
    #: Emitted when the panel's close button is pressed.
    closed = Signal(str)
    #: The pointer entered/left the tile. A host that owns the face/header picture uses it to play the artwork only
    #: while the card is pointed at (owner, 2026-12-04).
    hovered_changed = Signal(bool)

    RADIUS = TILE_RADIUS
    MINI_RADIUS = 16

    def __init__(self, tile_id: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._id = str(tile_id)
        self._title = ""
        self._detail = ""
        self._icon: QIcon | None = None
        self._accent: QColor | None = None
        self._state = "grid"            # grid | mini | open
        self._panel: QWidget | None = None
        #: The host panel lives inside this frame-less, transparent scroll area. The DECK positions it against the
        #: final box; the AREA only provides scrolling when the panel is taller than the stage body.
        self._scroll: OverlayScrollArea | None = None
        #: Preview widgets are the host's; the deck parents and positions them, never paints or animates them.
        self._face_picture: QWidget | None = None
        self._header_picture: QWidget | None = None
        #: The box this tile owns in the settled mode. The panel is laid out against THIS (once), never against an
        #: intermediate frame - otherwise a form re-wraps its text on every tick.
        self._final_geometry: QRect | None = None
        #: Painted content progress (0 = hidden, 1 = fully shown). The live tree always holds 1.0; the deck's snapshot
        #: transition paints grabbed frames instead of animating this value.
        self._morph = 1.0
        self._hover = False
        #: Ring modality: set by focusInEvent through the shared resolver, never by a literal (mouse focus must not
        #: light a ring on a card). The tile paints its own ring with `paint_focus_ring`, the same helper Slider and
        #: Switch use — there is no second ring implementation here.
        self._keyboard_focus = False
        #: The stage header's close control: a real Button, so the stage can always be left without hunting for a key.
        from sli_ui_toolkit.ui.widgets.buttons import Button as _Button

        # The app's OWN control, not a painted disc: a round, bordered button (owner, 2026-12-04: "make an ordinary
        # square rounded button with a border instead of this unclear thing", then "сделай её скругленной и вместо
        # текста, используй иконку svg крестика"). `surface` paints the plate and the 1 px border from the dialog
        # tokens; the radius is half the control, so the plate is a circle, and the glyph is the bundled `close` icon -
        # a real SVG stroke, not the "×" character, which rendered at the text face's weight instead of the icon set.
        self._close = _Button(icon="close", parent=self, variant="surface",
                              size=(CLOSE_SIZE, CLOSE_SIZE), icon_size=CLOSE_ICON,
                              corner_radius=CLOSE_SIZE // 2)
        # Square, not "as tall as the text": the button's own hint came out 34x32 and a close control that is 2 px
        # off square reads as a mistake at this size.
        self._close.setFixedSize(scaled_px(CLOSE_SIZE), scaled_px(CLOSE_SIZE))
        self._close.setObjectName(f"deckClose_{tile_id}")
        # No tooltip (owner, 2026-12-04): a cross in a bordered circle is the label, and the bubble hung over the card
        # header it was attached to. The accessible name carries "Close" for screen readers instead.
        self._close.setAccessibleName("Close")
        self._close.clicked.connect(lambda _checked=False: self.closed.emit(self._id))
        self._close.hide()
        self._name_font = ui_font(pixel_size=15, weight=600)
        self._detail_font = ui_font(pixel_size=11)
        self._header_font = ui_font(pixel_size=HEADER_TITLE_PX, weight=600)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        # The keymap is a fact about the control, not about its current title (timeline_widget does the same).
        self.setAccessibleDescription("Enter opens the stage; arrows move between stages")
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
        """Hand the stage widget over; it is reparented into the internal scroll area, identity preserved.

        `QScrollArea.setWidget` deletes the previous widget, so take it back first: a host that swaps a panel must
        still own the old one. The scroll area is frame-less and transparent, so visually the panel is still a
        child of the tile - it just scrolls instead of being cut when it is taller than the stage body.
        """
        if self._panel is not None and self._panel is not panel:
            if self._scroll is not None and self._scroll.widget() is self._panel:
                self._scroll.takeWidget()
            self._panel.setParent(None)
        self._panel = panel
        if panel is not None:
            scroll = self._ensure_scroll()
            if scroll.widget() is not panel:
                scroll.takeWidget()     # never let Qt destroy the host's previous widget
                scroll.setWidget(panel)
            panel.setVisible(self._state == "open")
            self._place_panel()
        elif self._scroll is not None:
            self._scroll.hide()
        self.updateGeometry()

    def panel(self) -> QWidget | None:
        """The EXACT widget the host passed in - reparenting into the scroll area does not wrap its identity."""
        return self._panel

    def prepare_stage_measure(self) -> None:
        """Force the panel's layout CHAIN to answer its real size hint before the deck measures the stage.

        A `QWidget` that has never been laid out answers from widgets whose own layouts never ran; the panel a host
        hands over at build time is exactly that. Measured on the live window (2026-12-04): the same panel answered
        106 px on the first measure and 232 px one event-loop turn later, so the stage opened with every card row
        compressed to zero until something else resized it. Activating the chain is cheap - the open tile only, and
        only while measuring - and makes the first answer the true one.
        """
        panel = self._panel
        if panel is None:
            return
        panel.ensurePolished()
        for widget in (panel, *panel.findChildren(QWidget)):
            layout = widget.layout()
            if layout is not None:
                layout.activate()

    def scroll_area(self) -> OverlayScrollArea | None:
        """The internal body scroller (exposed so a host/test can inspect the overflow without guessing)."""
        return self._scroll

    def _ensure_scroll(self) -> OverlayScrollArea:
        if self._scroll is None:
            scroll = OverlayScrollArea(self, widget_resizable=False,
                                       reserve_scrollbar_space=False, corner_radius=0)
            scroll.setObjectName(f"deckScroll_{self._id}")
            scroll.setAutoFillBackground(False)
            scroll.hide()
            self._scroll = scroll
        return self._scroll

    # -- picture slots -------------------------------------------------------------------------------

    def set_face_picture(self, widget: QWidget | None) -> None:
        """Host-owned preview for the face slot; the deck parents, positions and CUTS it, never paints it.

        The slot is the mockup's rounded plate, so the deck owns its SHAPE too: the hosted widget is masked to the
        slot's rounded rect (`_clip_picture`). A painter clip would not do - the picture is a child widget and
        paints itself after this tile's `paintEvent` returns, so an unmasked child covers the plate's corners with
        its own square ones (owner, 2026-12-04: the first frame reads square and only the playing artwork looks
        clipped).
        """
        if widget is self._face_picture:
            return
        if self._face_picture is not None:
            self._face_picture.removeEventFilter(self)
            self._face_picture.setParent(None)
        self._face_picture = widget
        if widget is not None:
            widget.setParent(self)
            widget.installEventFilter(self)      # its OWN resize rebuilds the mask (`eventFilter`)
            # A click anywhere on the face must still activate the tile - the preview is decoration, not a target.
            widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            widget.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
            widget.show()
        self._place_face_picture()
        self._sync_picture_visibility()
        self.update()

    def face_picture(self) -> QWidget | None:
        return self._face_picture

    def set_header_picture(self, widget: QWidget | None) -> None:
        """Host-owned preview for the stage header's 128x80 slot; shown only while the tile is open."""
        if widget is self._header_picture:
            return
        if self._header_picture is not None:
            self._header_picture.removeEventFilter(self)
            self._header_picture.setParent(None)
        self._header_picture = widget
        if widget is not None:
            widget.setParent(self)
            widget.installEventFilter(self)      # its OWN resize rebuilds the mask (`eventFilter`)
            widget.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
            widget.raise_()
        self._place_header_picture()
        self._sync_picture_visibility()
        self.update()

    def header_picture(self) -> QWidget | None:
        return self._header_picture

    # -- picture slot clipping -----------------------------------------------------------------------

    def face_picture_radius(self) -> int:
        """The face slot's corner radius: the ONE number `_paint_face` fills and the child's mask cuts."""
        return scaled_px(FACE_PICTURE_RADIUS)

    def header_picture_radius(self) -> int:
        """The stage-header slot's corner radius - the mockup's smaller 12 px preview."""
        return scaled_px(HEADER_PICTURE_RADIUS)

    @staticmethod
    def _rounded_region(rect: QRect, radius: int) -> QRegion:
        """*rect* as a rounded `QRegion`, for `QWidget.setMask` on a host-owned child.

        Qt has no rounded-rect `QRegion` constructor, so the path is rasterized to its fill polygon: the region is
        pixel-exact to the arc and its bounding rect stays the slot, which is what a mask needs (it clips the
        child's own paint; a parent painter clip cannot).
        """
        if rect.isEmpty():
            return QRegion()
        if radius <= 0:
            return QRegion(rect)
        path = QPainterPath()
        path.addRoundedRect(QRectF(rect), float(radius), float(radius))
        return QRegion(path.toFillPolygon().toPolygon())

    def _clip_picture(self, widget: QWidget, radius: int) -> None:
        """Cut *widget* to its own rounded slot; called wherever the slot is re-placed or the scale changes."""
        region = self._rounded_region(widget.rect(), radius)
        if widget.mask() != region:
            widget.setMask(region)

    def _sync_picture_visibility(self) -> None:
        """Show the one preview slot the state owns; the transition never hides either.

        The deck's snapshot overlay paints ABOVE the live tree, so the children stay visible for the whole flight -
        the host's `opened` handler focuses and measures the panel synchronously and would fail on a hidden widget.
        """
        opened = self._state == "open"
        if self._face_picture is not None:
            self._face_picture.setVisible(not opened)
        if self._header_picture is not None:
            self._header_picture.setVisible(opened)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt API
        """A hosted picture's rounded mask follows the WIDGET's own size, not the slot it was placed in.

        `_place_pictures` places and masks in one pass, so a tile-driven resize is always aligned. A host preview
        that corrects its own size after placement (an aspect-fit surface, a decoder that rounds to even
        dimensions) kept the OLD, larger mask: its right/bottom corners then fell inside the stale region's straight
        edges and painted square over the card (owner, 2026-12-05, circled bottom corners of the face picture).
        Rebuild the mask whenever the child itself resizes; never touch a widget the host has taken back.
        """
        if event.type() == QEvent.Type.Resize and obj.parentWidget() is self:
            if obj is self._face_picture:
                self._clip_picture(obj, self.face_picture_radius())
            elif obj is self._header_picture:
                self._clip_picture(obj, self.header_picture_radius())
        return super().eventFilter(obj, event)

    # -- morph ---------------------------------------------------------------------------------------

    def _morph_value(self) -> float:
        return self._morph

    def setMorph(self, value: float) -> None:  # noqa: N802 - a Qt-style property setter
        """Painted content progress, clamped to [0, 1].

        It stays a real Qt property, so a host (or a test) can drive it, and the face/header paint from it. No
        `QGraphicsOpacityEffect`: that would render the whole panel subtree to an offscreen pixmap on every frame (Qt
        Creator and KMessageWidget both paint opacity themselves for this reason).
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
        opened = state == "open"
        if self._panel is not None:
            self._panel.setVisible(opened)
        if self._scroll is not None:
            self._scroll.setVisible(opened)
        self._close.setVisible(opened)
        self._place_close()
        self._place_pictures()
        self._sync_picture_visibility()
        self._place_panel()
        self.update()

    # -- geometry ------------------------------------------------------------------------------------

    def header_height(self) -> int:
        """The mockup's band: 80 px picture + 18 px padding above and below."""
        return scaled_px(HEADER_PICTURE_H) + 2 * scaled_px(HEADER_PAD_Y)

    def face_picture_rect(self) -> QRect:
        """The picture slot on a face, in tile coordinates (name/detail own the strip below it).

        Resolved against the LIVE `rect()`, the same box `paintEvent` draws the slot plate in: a hosted picture is
        placed against the box the card actually has. Placing it against the FINAL (open) box instead left the child
        wider than the card, so the card cut the picture's right/bottom edge while the left pad stayed visible (owner,
        2026-12-05: "справа кропнуто, а слева нет" on a freshly opened card; the rail cards were exact because a
        closed deck never moved them).
        """
        return self._face_parts(self.rect())[0]

    def face_name_rect(self) -> QRect:
        """The bottom name strip - the mockup puts the caption under the picture, not over it."""
        return self._face_parts(self.rect())[1]

    def header_picture_rect(self) -> QRect:
        """The 128x80 preview slot inside the stage header, in tile coordinates."""
        return QRect(scaled_px(HEADER_PAD_X), scaled_px(HEADER_PAD_Y),
                     scaled_px(HEADER_PICTURE_W), scaled_px(HEADER_PICTURE_H))

    def body_rect(self) -> QRect:
        """The stage body box (20 px padding on every side), in tile coordinates."""
        box = self._box()
        pad = scaled_px(BODY_PAD)
        top = self.header_height()
        return QRect(pad, top + pad,
                     max(0, box.width() - 2 * pad),
                     max(0, box.height() - top - 2 * pad))

    def _box(self) -> QRect:
        """The final SIZE in TILE coordinates, for the one slot laid out ONCE against the target box.

        Only `body_rect()` (the host panel and its scroller) uses it: a form re-wraps its text at every intermediate
        width, so the panel is measured at the box it will occupy and placed there once, behind the overlay.
        The picture slots use the LIVE `rect()` instead - a preview placed against a box it did not have read as a
        crop (see `face_picture_rect`).

        NOT the deck-space `_final_geometry`: the slot it produces is handed to `setGeometry` on CHILD widgets,
        whose coordinates are local to this tile. Returning the deck-space box put every tile's preview at its
        deck X inside itself - the first tile (x = 0) looked right and every other one was clipped away (measured
        live 2026-12-04: tile at x = 289 px, its preview asked for x = 168 px inside it).
        """
        if self._final_geometry is not None:
            return QRect(0, 0, self._final_geometry.width(), self._final_geometry.height())
        return QRect(self.rect())

    def _face_parts(self, box: QRect) -> tuple[QRect, QRect, QRect]:
        """(picture slot, name strip, detail strip) for the face at *box*.

        The slot is SQUARE and its side is the face's inner width, unless the box is too short to hold the slot and
        the name strip - then the height is the limit and the square shrinks with it. Anchoring the name block below
        the slot (instead of growing the slot up from the card's bottom) is what keeps a 1:1 preview whole: the old
        bottom-anchored name strip left a 174x156 slot, and a square loop covered it with ~10 px cut off each edge
        (owner, 2026-12-05: "по высоте немного квадратные гифки не влазят, где-то на пикселей 8 обрезается").
        """
        px, pt = scaled_px(FACE_PAD_X), scaled_px(FACE_PAD_TOP)
        if self._state == "mini":
            slot = QRect(box.left() + px, box.top() + pt,
                         max(0, box.width() - 2 * px), max(0, box.height() - 2 * pt))
            return slot, QRect(), QRect()
        pb, gap = scaled_px(FACE_PAD_BOTTOM), scaled_px(FACE_GAP)
        name_h = QFontMetrics(self._name_font).height()
        dfm = QFontMetrics(self._detail_font)
        detail_h = dfm.height() if self._detail else 0
        line_gap = scaled_px(2)
        block_h = name_h + (line_gap + detail_h if detail_h else 0)
        available = max(0, box.height() - pt - pb - gap - block_h)
        side = min(max(0, box.width() - 2 * px), available)
        slot = QRect(box.left() + px, box.top() + pt, side, side)
        block_top = slot.bottom() + 1 + gap
        name_rect = QRect(box.left() + px, block_top, side, name_h)
        detail_rect = (QRect(name_rect.left(), name_rect.bottom() + 1 + line_gap, name_rect.width(), detail_h)
                       if detail_h else QRect())
        return slot, name_rect, detail_rect

    def set_final_geometry(self, rect: QRect) -> None:
        """The box this tile owns in the settled mode; called by the deck before a frame is painted.

        The PANEL is positioned against THIS box and never re-laid out at an intermediate width; during a transition
        the frame does not actually grow (the overlay paints the morph), so the panel is placed once at this box and
        stays visible behind the overlay (a host focuses and measures it synchronously). The picture slots are
        resolved against the box the card has right now (`_place_pictures`), so a preview can never outrun its card.
        """
        self._final_geometry = QRect(rect)
        self._place_panel()
        self._place_close()
        self._place_pictures()
        self.update()

    def _place_close(self) -> None:
        pad = scaled_px(HEADER_PAD_X)
        size = self._close.width() or scaled_px(CLOSE_SIZE)
        width = self._final_geometry.width() if self._final_geometry is not None else self.width()
        self._close.move(max(pad, width - size - pad),
                         max(0, (self.header_height() - size) // 2))

    def _place_face_picture(self) -> None:
        picture = self._hosted(self._face_picture)
        if picture is not None:
            picture.setGeometry(self.face_picture_rect())
            self._clip_picture(picture, self.face_picture_radius())

    def _place_header_picture(self) -> None:
        picture = self._hosted(self._header_picture)
        if picture is not None:
            picture.setGeometry(self.header_picture_rect())
            self._clip_picture(picture, self.header_picture_radius())
            picture.raise_()

    def _hosted(self, widget: QWidget | None) -> QWidget | None:
        """*widget* while it is still this tile's child, else None - the tile places what it parents only.

        A host owns its preview and may take it back (an artwork player reparents itself into the page, a card hands
        the same widget to another surface). Writing this tile's LOCAL slot into a widget that now lives elsewhere
        puts it at a meaningless offset in its new parent, so the deck stops placing it the moment it is adopted.
        """
        if widget is None or widget.parentWidget() is not self:
            return None
        return widget

    def _place_pictures(self) -> None:
        """Slot every hosted picture against the card's box and rebuild its rounded mask.

        Called when the card actually CHANGES SIZE (a layout pass, a metrics change, an outside resize) and once by the
        deck before a snapshot transition's boundary - never per animation frame: the transition paints a grabbed image,
        so the live children do not move while it runs. Placement and mask are rebuilt in ONE pass -
        `_clip_picture` is inside it - because a child masked to the previous slot paints square corners over the new
        one.
        """
        self._place_face_picture()
        self._place_header_picture()

    def _place_panel(self) -> None:
        """Give the host panel its FINAL width and natural height inside the body scroller.

        A hidden widget still runs its layout, and its children keep the DEFAULT 640x480 they were built with: a
        host's fit rules read those widths (measured 2026-12-03: a label inside a closed stage reported 520 px in a
        470 px column). Using the final box (not the live `self.width()`) means the form is laid out ONCE; a
        transition paints over it instead of clipping it per frame, and the panel stays visible (a host focuses and
        measures it synchronously on `opened`). With `widgetResizable=False` the panel
        keeps its own height, so a panel that outgrows the body becomes scrollable instead of losing its bottom rows.
        """
        if self._panel is None or self._scroll is None:
            return
        body = self.body_rect()
        self._scroll.setGeometry(body)
        width = max(1, body.width())
        self._panel.resize(width, max(1, self._panel.sizeHint().height()))

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().resizeEvent(event)
        # NOT `_place_panel()`: a snapshot transition does not resize the tile at all (the deck jumps it to its final
        # box before the first frame), so a resize is always a real layout change. The panels are positioned against
        # `_final_geometry`; the PICTURES follow the box the card actually has.
        self._place_close()
        self._place_pictures()

    # -- input ---------------------------------------------------------------------------------------

    def enterEvent(self, event) -> None:  # noqa: N802 - Qt API
        self._hover = True
        self.update()
        self.hovered_changed.emit(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt API
        self._hover = False
        self.update()
        self.hovered_changed.emit(False)
        super().leaveEvent(event)

    def focusInEvent(self, event) -> None:  # noqa: N802 - Qt API
        # Same modality path as Slider/Switch/Button: the input device is the source of truth, the reason only a
        # hint. A keyboard arrow into a mini tile must remember that mini as the rail's cursor for Right from the
        # stage; a pointer click must not paint a ring.
        reason = cast(Qt.FocusReason, getattr(event, "reason", lambda: None)())
        try:
            from sli_ui_toolkit.ui.managers.navigation_manager import resolve_keyboard_focus

            self._keyboard_focus = resolve_keyboard_focus(reason)
        except Exception:  # pragma: no cover - degraded, no manager
            self._keyboard_focus = reason not in (
                Qt.FocusReason.MouseFocusReason,
                Qt.FocusReason.MenuBarFocusReason,
                Qt.FocusReason.PopupFocusReason,
            )
        if self._state == "mini":
            deck = self.parentWidget()
            if isinstance(deck, TileDeck):
                deck._rail_focus = self._id
        self.update()
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:  # noqa: N802 - Qt API
        self._keyboard_focus = False
        self.update()
        super().focusOutEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt API
        if event.button() == Qt.MouseButton.LeftButton and self._state != "open" and self.rect().contains(event.position().toPoint()):
            self.activated.emit(self._id)
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt API
        key = event.key()
        if key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter) and self._state != "open":
            self.activated.emit(self._id)
            event.accept()
            return
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down,
                   Qt.Key.Key_Home, Qt.Key.Key_End):
            # Arrows move focus only; they never activate a tile. A move with no target INSIDE the deck must be an
            # explicit ignore — never left to super(), which may accept it — so NavigationManager can route the key
            # out to a neighbouring section (docs/dev/NAVIGATION.md §1).
            deck = self.parentWidget()
            if isinstance(deck, TileDeck) and deck._move_focus(self, key):
                event.accept()
            else:
                event.ignore()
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
        width, height = self.width(), self.height()
        radius = scaled_px(self.MINI_RADIUS if self._state == "mini" else self.RADIUS)
        # The OPEN stage keeps the same surface token as a grid tile. Using `surface.page` here made the card
        # blend into the page (owner, 2026-12-04: "no contrast at all"); the hierarchy comes from the tinted
        # header band and the cards' own plates inside the body, not from a dimmer shell.
        surface = self._colour("surface.background", "#2c313c")
        accent = self._accent or self._colour("accent", "#4aa3ff")
        border = self._colour("dialog.border", "#3a4150")

        # THE BORDER IS A FILLED RING, not a stroked path - BlinkTable's `SourceInsetFrame` idiom
        # (tabs/image_gallery/ui/quick_look/overlay_build/inset_frame.py: an outer path, an inner path inset by half
        # the pen, and the border painted as the difference). A 1 px STROKE on a 24 px arc spreads its coverage over
        # the curve and reads thinner at the corners than along the straight edges (owner, 2026-12-04: "the corners
        # look like a narrower outline"); a ring is exactly one pixel wide everywhere, by construction.
        outer = QRectF(0.0, 0.0, max(0, width), max(0, height))
        inner = outer.adjusted(1.0, 1.0, -1.0, -1.0)
        inner_radius = max(0, radius - 1)
        inner_path = QPainterPath()
        inner_path.addRoundedRect(inner, inner_radius, inner_radius)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(border)
        p.drawRoundedRect(outer, radius, radius)

        p.save()
        p.setClipPath(inner_path)
        p.setBrush(surface)
        p.drawRoundedRect(inner, inner_radius, inner_radius)

        if self._state == "open":
            # The band is the card's own tinted strip, clipped to the inner plate so the ring stays clean.
            band = QRectF(inner.left(), inner.top(), inner.width(), max(0, self.header_height() - 1))
            p.save()
            p.setClipRect(band)
            p.setBrush(_tint(surface, accent, HEADER_ACCENT))
            p.drawRoundedRect(inner, inner_radius, inner_radius)
            p.restore()
            # One pixel separator under the band - the contrast edge between the stage head and its body.
            separator_y = self.header_height() - 0.5
            p.setPen(QPen(self._colour("separator.color", "#c0c0c0"), 1))
            p.drawLine(QLineF(inner.left(), separator_y, max(inner.left(), inner.right()), separator_y))
            p.setPen(Qt.PenStyle.NoPen)
        elif self._hover:
            p.setBrush(_tint(surface, accent, FACE_HOVER_ACCENT))
            p.drawRoundedRect(inner, inner_radius, inner_radius)
        else:
            # The accent lives in the NAME STRIP, not behind the picture. The mockup washes the whole face, but
            # behind the rounded canvas that wash fills the corner wedge outside the picture's 16 px corner - with a
            # blue/purple asset and its matching accent the picture then reads as having square corners (owner,
            # 2026-12-04, circling exactly the Denoise tile). The strip keeps the colour identity; the slot keeps a
            # neutral plate, so the picture's own corner is visible.
            slot, name_rect, detail_rect = self._face_parts(self.rect())
            if not name_rect.isEmpty():
                top = max(inner.top(), name_rect.top() - scaled_px(FACE_GAP))
                wash_rect = QRectF(inner.left(), top, inner.width(), inner.bottom() - top + 1)
                wash = QColor(accent)
                wash.setAlphaF(FACE_ACCENT)
                gradient = QLinearGradient(QPointF(wash_rect.left(), wash_rect.top()),
                                           QPointF(wash_rect.right(), wash_rect.bottom()))
                gradient.setColorAt(0.0, wash)
                gradient.setColorAt(1.0, QColor(0, 0, 0, 0))
                p.setBrush(gradient)
                p.drawRect(wash_rect)

        if self._state == "open":
            self._paint_header(p, self.rect(), accent)
        else:
            self._paint_face(p, self.rect(), accent)
        p.restore()
        if self._keyboard_focus and self.hasFocus():
            # Outside the clipped inner plate: the ring wraps the card's own corner radius, matching FocusLayer.
            paint_focus_ring(self, p, corner_radius=float(radius))
        p.end()

    def _draw_picture_placeholder(self, p: QPainter, slot: QRect, accent: QColor, base_px: int,
                                  *, has_picture: bool) -> None:
        """When the host supplies no preview, the reserved slot still carries the tile's icon or accent dot."""
        if has_picture:
            return
        if self._icon is not None and not self._icon.isNull():
            drawn = max(1, min(int(base_px * (0.7 + 0.3 * self._morph)), slot.width(), slot.height()))
            icon_rect = QRect(slot.center().x() - drawn // 2, slot.center().y() - drawn // 2, drawn, drawn)
            # Rasterize at the PAINT DEVICE's ratio, not the application's (QIcon.pixmap's default).
            p.drawPixmap(icon_rect, normalized_icon_pixmap(self._icon, drawn, dpr=painter_dpr(p)))
        else:
            dot = scaled_px(5)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(accent)
            p.drawEllipse(slot.center(), dot, dot)

    def _paint_face(self, p: QPainter, rect: QRect, accent: QColor) -> None:
        mini = self._state == "mini"
        slot, name_rect, detail_rect = self._face_parts(rect)
        p.save()
        try:
            # The face fades in with `morph`; its icon grows 0.7 -> 1.0. Painting alpha ourselves is what keeps
            # this a single pass - a QGraphicsOpacityEffect would render the subtree offscreen on every tick.
            p.setOpacity(self._morph)
            # The mockup's plate: a rounded slot that fills the face above the name block. The host's preview is
            # a CHILD placed here by `_place_face_picture` and masked to this same radius, so the plate's corner is
            # what shows through the picture's cut corner.
            radius = self.face_picture_radius()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self._colour("label.image.background", "#161922"))
            p.drawRoundedRect(QRectF(slot), radius, radius)
            self._draw_picture_placeholder(p, slot, accent, 20 if mini else 26,
                                           has_picture=self._face_picture is not None)
            if mini:
                return                  # a mini tile is its picture only; the header names it when it opens
            p.setFont(self._name_font)
            p.setPen(self._colour("dialog.text", "#e8ebf2"))
            fm = QFontMetrics(self._name_font)
            p.drawText(name_rect, int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
                       fm.elidedText(self._title, Qt.TextElideMode.ElideRight, name_rect.width()))
            if self._detail and not detail_rect.isEmpty():
                p.setFont(self._detail_font)
                p.setPen(self._colour("label.text.muted", "#9aa3b2"))
                dfm = QFontMetrics(self._detail_font)
                p.drawText(detail_rect, int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
                           dfm.elidedText(self._detail, Qt.TextElideMode.ElideRight, detail_rect.width()))
        finally:
            p.restore()

    def _paint_header(self, p: QPainter, rect: QRect, accent: QColor) -> None:
        height = self.header_height()
        p.save()
        try:
            # The header's content fades in on the same `morph` as the face; the tinted band itself is painted in
            # `paintEvent` before this, so neither the plate nor the title can ever sit on top of the border.
            p.setOpacity(self._morph)
            slot = self.header_picture_rect()
            radius = self.header_picture_radius()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self._colour("label.image.background", "#161922"))
            p.drawRoundedRect(QRectF(slot), radius, radius)
            self._draw_picture_placeholder(p, slot, accent, 26,
                                           has_picture=self._header_picture is not None)

            gap = scaled_px(HEADER_GAP)
            text_x = slot.right() + gap
            text_right = max(text_x + 1, self._close.geometry().left() - gap)
            text_rect = QRect(text_x, rect.top(), text_right - text_x, height)
            p.setFont(self._header_font)
            p.setPen(self._colour("dialog.text", "#e8ebf2"))
            fm = QFontMetrics(self._header_font)
            p.drawText(text_rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                       fm.elidedText(self._title, Qt.TextElideMode.ElideRight, text_rect.width()))
        finally:
            p.restore()

    # -- scale ---------------------------------------------------------------------------------------

    def _metrics_changed(self, _axes=None) -> None:
        self._name_font = ui_font(pixel_size=15, weight=600)
        self._detail_font = ui_font(pixel_size=11)
        self._header_font = ui_font(pixel_size=HEADER_TITLE_PX, weight=600)
        self._place_panel()
        self._place_pictures()
        self.updateGeometry()
        self.update()


class _DeckTransitionOverlay(QWidget):
    """The snapshot surface: the composite is painted here, above every tile, never into the deck itself.

    A child widget is what lets the live tree stay visible and focusable underneath (a host's synchronous `opened`
    handler focuses and measures the panel): the overlay simply covers it. Being a real widget also makes it the
    input gate - it is mouse-opaque (every pointer event is accepted here, so no click reaches a tile) and `NoFocus`,
    so a click cannot move focus away from the panel. Keys are swallowed by the deck's application event filter
    while `_transition_active`; the deck itself is never disabled or hidden.
    """

    def __init__(self, deck: "TileDeck") -> None:
        super().__init__(deck)
        self._deck = deck
        self.setObjectName("deckTransitionOverlay")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        # The composite covers the whole rect with grabbed images: no system background fill and no erase before paint.
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setMouseTracking(True)
        self.hide()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        self._deck._paint_composite(self)

    # -- the input gate (never `setEnabled(False)`: it would drop the focus the host just moved into the panel) ------
    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt API
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt API
        event.accept()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 - Qt API
        event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt API
        event.accept()

    def wheelEvent(self, event) -> None:  # noqa: N802 - Qt API
        event.accept()

    def contextMenuEvent(self, event) -> None:  # noqa: N802 - Qt API
        event.accept()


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
        self._escape = None
        self._watched: list = []
        self._tiles: list[DeckTile] = []
        self._columns = 5
        self._open: str | None = None
        #: Which mini holds the rail's cursor while a stage is open. Left from a mini enters the stage; Right from
        #: the stage comes back to THIS mini, not an arbitrary first one.
        self._rail_focus: str | None = None
        self._animated = True
        #: Optional host override of the stage cap, in WIDGET px (no design scaling - it is an override).
        self._stage_max: int | None = None
        #: ONE animation for the whole deck. The old model owned a geometry animation and a morph animation PER TILE;
        #: that made the live tree the thing being animated and re-laid out five children sixty times a second. The
        #: transition now animates one progress scalar and paints two grabbed frames in `_overlay`.
        self._transition = 0.0
        self._transition_anim: QPropertyAnimation | None = None
        #: The settled deck BEFORE the transition and the settled deck AFTER it, grabbed once each per transition.
        self._from_image: QPixmap | None = None
        self._to_image: QPixmap | None = None
        #: The morphing card: the open tile's old box, new box, and the corner radius at each end. The composite paints
        #: the destination card (or the departing one) scaled into an interpolated box between these two.
        self._card_id: str | None = None
        #: Which tile `_relayout(animate=True)` should morph; `open`/`close` set it before calling in.
        self._transition_card: str | None = None
        self._card_from: QRect | None = None
        self._card_to: QRect | None = None
        self._card_from_radius = 0
        self._card_to_radius = 0
        #: Progress the current composite started from. A retarget keeps the scalar running (tdesktop's `change(to)`);
        #: alpha is re-normalized so the frame painted at the retarget instant is the composite already on screen.
        self._alpha_origin = 0.0
        self._transition_active = False
        #: True between the boundary (final state + height applied) and the first animated frame: one event-loop turn
        #: exists so the host's `opened` work and the panel's layout are inside the grabbed `to` image.
        self._start_pending = False
        #: The snapshot surface, created once and raised above every tile while a transition paints. It is the input
        #: gate (mouse-opaque, `NoFocus`) precisely so the live tree can stay visible, enabled and focusable.
        self._overlay = _DeckTransitionOverlay(self)
        #: The deck's application-wide event filter is installed (and only then) while a transition swallows keys.
        self._key_gated = False
        #: Re-entrancy guard: a geometry change asks the deck's layout to re-run while it already IS running.
        self._place_guard = False
        connect_ui_metrics(self, lambda _axes=None: self._relayout(animate=False))
        try:
            # A theme switch mid-transition must not leave the OLD palette's snapshot on screen: settle at once so the
            # live tree repaints in the new palette (the images cannot be repainted in place).
            ThemeManager.get_instance().theme_changed.connect(self._theme_changed)
        except Exception:  # pragma: no cover - a manager without a theme
            pass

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
        # A tile created after the overlay (a host building during `opened`) must not land above the snapshot.
        self._overlay.raise_()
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

    def set_stage_max_height(self, px: int | None) -> None:
        """Override the stage cap in widget pixels; `None` restores the design cap.

        A panel taller than the cap scrolls in the tile's internal overlay area, it is never clipped.
        """
        self._stage_max = None if px is None else max(scaled_px(STAGE_MIN_HEIGHT), int(px))
        if self._open is not None:
            self._relayout(animate=False)

    def stage_max_height(self) -> int:
        """The live cap in widget pixels (the design cap scaled, or the host's override)."""
        return self._stage_max if self._stage_max is not None else scaled_px(STAGE_MAX_HEIGHT)

    # -- state ---------------------------------------------------------------------------------------

    def nav_contain(self) -> bool:
        """May an arrow leave the deck horizontally right now?

        While a stage is open the panel is the surface: its own controls end at its edge, and leaving there is Escape's
        or the close button's job, not an arrow's. Answering true makes the nested section consume the edge move.
        """
        return self._open is not None

    def nav_rows(self):
        """The deck's walkable rows RIGHT NOW: the open stage's panel, or the tiles.

        While a stage is open it is the surface. Without this the island scanned every focusable inside the deck - the
        panel and the tiles behind it - and an arrow from the panel landed on another tile or on the page behind it
        (measured 2026-12-04: 30 leaks over the five stages). Leaving the panel is the deck's own edge decision.

        Both modes answer GROUPED rows - the exact shape `group_visual_rows` produces - so every composite row inside
        an open card is ONE keyboard row: a side-by-side pair used to come back as a flat list sorted by (y, x), which
        made the pair two vertical stops (measured 2026-12-05: a bare deck with one QHBoxLayout pair answered two rows
        while `group_visual_rows([a, b])` answered one). A flat list is still accepted by the section for backwards
        compatibility, but the deck stopped emitting one.
        """
        if self._open is not None:
            tile = self.tile(self._open)
            panel = tile.panel() if tile is not None else None
            # The open TILE is the surface, not just the panel: the stage's close button and the panel widget itself sit
            # beside the panel inside the tile, and declaring only the panel left them outside the rows - an arrow from
            # the close button reached the neighbouring stage (measured 2026-12-04: two leaks at the right edge).
            if tile is not None and tile.isVisible():
                # The card's ROWS are its leaves' VISUAL BANDS, not the tile as one lump: declared as one row, Down
                # from the close button left the card on the first press (measured 2026-12-04, the walk "top to bottom
                # through the open Upscale card" never entered it).
                from sli_ui_toolkit.ui.managers.nav_rows import accepts_keyboard_focus

                # The candidates are the card's focusable LEAVES: the panel holds six controls stacked vertically, and
                # declaring the panel as one row let Down leave the card after the first control inside it (measured
                # 2026-12-04). `group_visual_rows` then bands them, so a vertical stack is one row per control and a
                # side-by-side pair is ONE row (owner, 2026-12-05).
                # THE SURFACE'S CHROME IS NOT THE ENTRY (contract §2.4, review 10.2): the tile's close button and its
                # plate are focusable, and sorting by y put the close button first - entering the card landed on "close"
                # instead of on the first control the card is made of (measured 2026-12-04 by the traversal's entry).
                # They stay focusable for Tab, and Escape is the contract's way out; the ROWS start at the content.
                chrome = set()
                close_button = getattr(tile, "_close", None)
                if close_button is not None:
                    chrome.add(id(close_button))
                plate = panel
                leaves = [child for child in tile.findChildren(QWidget)
                          if accepts_keyboard_focus(child) and child.isVisible()
                          and id(child) not in chrome
                          and child is not plate
                          # A scroll pane is not a keyboard stop: its arrows scroll it, and as a row it swallowed Down
                          # and the card could not be walked past it (measured 2026-12-04).
                          and not callable(getattr(child, "verticalScrollBar", None))]
                if leaves:
                    return group_visual_rows(leaves)
                return [[tile]]
            if panel is not None and panel.isVisible():
                return [[panel]]
        # CLOSED: the tiles as VISUAL rows, not one row per tile. A row per tile made Down step the list index, so from
        # the top-left tile it went to the tile beside it instead of the one below, and Left/Right did nothing at all
        # (measured 2026-12-04 with the 3-column grid: `nav_rows()` -> 5 rows, one per tile).
        tiles = [tile for tile in self._tiles if tile.isVisible()]
        return group_visual_rows(tiles) or [[tile] for tile in self._tiles]

    def open(self, tile_id: str) -> None:
        if self.tile(tile_id) is None or self._open == str(tile_id):
            return
        self._open = str(tile_id)
        self._watch_panel(self._open)
        rail = [tile for tile in self._tiles if tile.tile_id() != self._open]
        self._rail_focus = rail[0].tile_id() if rail else None
        self._transition_card = self._open
        self._relayout(animate=True)
        self.opened.emit(self._open)
        # ONE deferred re-measure. A host fills its panel in `opened` (a card's rows, a preview's picture) and that
        # work lands AFTER the boundary above, so the stage can be a face too short until something else resizes it.
        # The retarget continues the running composite instead of snapping, and this never re-schedules itself.
        QTimer.singleShot(0, self._settle_open_stage)

    def _settle_open_stage(self) -> None:
        """Re-measure the open stage once the host's `opened` work has landed; retarget, never re-schedule.

        Also re-installs the Escape filter: the host builds the panel's controls in its `opened` handler, i.e. AFTER
        `open()` ran, so a filter installed there covered a panel with no children yet (measured 2026-12-04: five
        `no_escape` findings offscreen while the running app closed the stage).

        The settle is also a PLACEMENT boundary for a non-animated open: the pictures are re-slotted here even when
        the target did not move, because the box this card now has is the one its hosted preview must sit in (owner,
        2026-12-05). A running snapshot transition defers that pass to its boundary instead.
        """
        if self._open is not None:
            self._watch_panel(self._open)
        if self._open is None or self._place_guard:
            return
        tile = self.tile(self._open)
        if tile is None:
            return
        target = self.target_rects().get(self._open)
        if target is not None and tile.geometry() != target:
            # The host's work changed the panel's hint: the stage grew after the boundary. Re-resolve the target and
            # recapture the destination frame, keeping the composite (and its progress) on screen.
            self._transition_card = self._open
            self._relayout(animate=bool(self._animated and self.isVisible()))
        elif not self._transition_active:
            tile._place_pictures()

    def close(self) -> None:
        if self._open is None:
            return
        previous = self._open
        self._open = None
        self._watch_panel(None)
        self._transition_card = previous
        self._relayout(animate=True)
        self.closed.emit(previous)

    def toggle(self, tile_id: str) -> None:
        self.close() if self._open == str(tile_id) else self.open(tile_id)

    # -- geometry ------------------------------------------------------------------------------------

    def _grid_columns(self) -> int:
        """The grid's column count: the host's wish, reduced until a whole card fits the deck's width.

        A card is a FIXED design box (`TILE_WIDTH` at the live UI scale), so the deck's width may only change HOW
        MANY cards stand in a row - never how wide one is. A fixed five-across row was the first version and clipped
        the last tile in RVE's ~500 px settings column (measured live 2026-12-03); shrinking the card to fill the
        width was the second and made every card grow with the window (owner, 2026-12-04).
        """
        wanted = max(1, min(self._columns, len(self._tiles) or 1))
        if not self.width() or wanted == 1:
            return wanted
        gap = scaled_px(GAP)
        card = scaled_px(TILE_WIDTH)
        fits = (self.width() + gap) // (card + gap)
        return max(1, min(wanted, int(fits)))

    def _tile_size(self) -> tuple[int, int]:
        """The card box: the mockup's design numbers at the live `UiScale` factor, nothing else.

        `target_rects` reads this same box for every tile, so a window resize re-flows the columns and the margin
        around them, not the card. `UiScale` (through `scaled_px`) is the ONE allowed scaler - a deck that grew its
        cards with its own width is exactly the defect the owner reported (2026-12-04).
        """
        return scaled_px(TILE_WIDTH), scaled_px(TILE_HEIGHT)

    def _stage_height(self) -> int:
        """Header + the panel's content hint + the body's 20 px padding on both sides, clamped to the cap.

        The panel is not cut when it outgrows this: `DeckTile` wraps it in a frame-less overlay scroll area, so
        the extra rows live inside the stage body instead of under the tile edge.
        """
        tile = self.tile(self._open) if self._open is not None else None
        panel = tile.panel() if tile is not None else None
        if tile is not None:
            # A panel that has never been laid out answers the height of widgets whose own layouts never ran -
            # measured live 2026-12-04: 106 px at the first measure and 232 px one event-loop turn later, so the
            # stage opened too short and the cards' rows were compressed to zero. Activation makes the first
            # measure the real one instead of opening short and fixing it a frame later.
            tile.prepare_stage_measure()
        hint = 0
        if panel is not None:
            hint = (panel.sizeHint().height() + tile.header_height() + 2 * scaled_px(BODY_PAD))
        minimum = scaled_px(STAGE_MIN_HEIGHT)
        return max(minimum, min(self.stage_max_height(), max(hint, minimum)))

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
        mini_height = scaled_px(MINI_HEIGHT)
        stage_left = rail + gap
        stage_width = max(scaled_px(STAGE_MIN_WIDTH), self.width() - stage_left)
        height = self._stage_height()
        rects = {}
        rail_index = 0
        for tile in self._tiles:
            if tile.tile_id() == self._open:
                rects[tile.tile_id()] = QRect(stage_left, 0, stage_width, height)
            else:
                rects[tile.tile_id()] = QRect((rail - mini) // 2, rail_index * (mini_height + gap), mini, mini_height)
                rail_index += 1
        return rects

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt API
        """Height from the mode, WIDTH from the host - never the other way round.

        A hint that named the grid's own width fed the page's scroll content (measured 2026-12-03: content 648 px in a
        470 px viewport, and every row inside the opened stage clipped). A deck fills the column it is given and
        reduces its columns to fit; it must not ask for a width. The one width it does declare is the card floor in
        `minimumSizeHint`.
        """
        rects = self.target_rects().values()
        if not rects:
            return QSize(0, 0)
        bottom = max(r.bottom() for r in rects)
        return QSize(0, bottom + 1)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt API
        """The narrowest box the deck can draw in the CURRENT mode, so a layout never squeezes the cards.

        A card's box is fixed (`_tile_size`), so a column narrower than one card has nowhere to put it: the deck
        asks for the card's own design width at the live UI scale instead of squashing the card, which is exactly
        the window scaling the owner asked to remove (2026-12-04). With a stage open the same rule is the rail plus
        the stage's own floor. The height stays the drawn hint's - it follows the mode's rows, not the cards.
        """
        if self._open is not None:
            width = scaled_px(RAIL_WIDTH) + scaled_px(GAP) + scaled_px(STAGE_MIN_WIDTH)
        else:
            width = scaled_px(TILE_WIDTH)
        return QSize(width, self.sizeHint().height())

    # -- the snapshot transition ---------------------------------------------------------------------

    def _theme_changed(self, *_args) -> None:
        if self._transition_active:
            self._end_transition()

    def _transition_value(self) -> float:
        return self._transition

    def setTransition(self, value: float) -> None:  # noqa: N802 - a Qt-style property setter
        """The deck's ONE transition scalar (0 = the `from` frame, 1 = the `to` frame), clamped."""
        value = max(0.0, min(1.0, float(value)))
        if value == self._transition:
            return
        self._transition = value
        # The composite lives in a child widget: only it repaints per tick. The live tree underneath does not change
        # during the flight, so repainting the deck (and every tile with it) would be pure waste.
        self._overlay.update()

    transition = Property(float, _transition_value, setTransition)

    def transitionProgress(self) -> float:  # noqa: N802 - the toolkit's camelCase for a query
        """How far the current composite is from its `from` frame (0) to its `to` frame (1).

        A fresh transition starts at 0; a retarget keeps the scalar running (it is never reset), which is tdesktop's
        `change(to)` and what keeps a second click from flashing frame 0.
        """
        return self._transition

    def _alpha(self) -> float:
        """The scalar re-normalized against the progress the current composite started from."""
        if self._alpha_origin >= 1.0:
            return 1.0
        return max(0.0, min(1.0, (self._transition - self._alpha_origin) / (1.0 - self._alpha_origin)))

    def _capture_frame(self, mode: str) -> QPixmap:
        """Grab the deck in one of its two capture modes.

        `"live"` renders the widget tree as it stands (the overlay is hidden for the grab, so the frame is the real
        tree); `"composite"` renders the frame currently on screen, i.e. the overlay itself, which is what a retarget
        must continue from.
        """
        overlay = self._overlay
        restore = overlay.isVisible()
        if mode == "live":
            overlay.hide()
        try:
            return self.grab()
        finally:
            if mode == "live" and restore:
                overlay.show()

    @staticmethod
    def _state_radius(tile: DeckTile | None) -> int:
        if tile is None:
            return 0
        return scaled_px(tile.MINI_RADIUS if tile.state() == "mini" else tile.RADIUS)

    def _card_box(self, t: float) -> QRect | None:
        if self._card_from is None or self._card_to is None:
            return None
        start, end = self._card_from, self._card_to
        return QRect(
            int(round(start.x() + (end.x() - start.x()) * t)),
            int(round(start.y() + (end.y() - start.y()) * t)),
            max(0, int(round(start.width() + (end.width() - start.width()) * t))),
            max(0, int(round(start.height() + (end.height() - start.height()) * t))),
        )

    def _card_radius(self, t: float) -> int:
        return int(round(self._card_from_radius + (self._card_to_radius - self._card_from_radius) * t))

    def _relayout(self, *, animate: bool) -> None:
        """Move to the current mode's layout - a snapshot transition, or one settling pass.

        The morphing card (`_transition_card`) is the one being opened or closed; it is set by `open`/`close`
        before this call. The guard covers the HEIGHT change too: `setFixedHeight` resizes this widget and
        `resizeEvent` asks for a layout, and a layout started from inside a layout must not restart it.
        """
        if self._place_guard:
            return
        moving = bool(animate and self._animated and self.isVisible() and self._duration_ms() > 0)
        if not moving:
            self._apply_layout_state()
            self._end_transition()
            return
        self._begin_transition()

    def _apply_layout_state(self) -> None:
        """Resolve BOTH the geometry and the state of every tile in one pass, and set the deck's height once."""
        self._place_guard = True
        try:
            targets = self.target_rects()
            # Give every tile its FINAL box BEFORE anything paints: the panel is laid out against that box once,
            # never re-laid out at an intermediate width.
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
            for tile in self._tiles:
                target = targets.get(tile.tile_id())
                if target is None:
                    continue
                tile.setGeometry(target)
                tile.setMorph(1.0)          # the live tree is always settled; the transition paints a snapshot
            self._sync_height()
        finally:
            self._place_guard = False

    def _begin_transition(self) -> None:
        """Grab what is on screen, resolve the destination, and put the composite up at once.

        The destination is resolved synchronously (state, boxes, panel body, height) so that the first animated frame
        already paints a COMPLETE target; only its `to` grab is deferred by one event-loop turn (`_start_transition`),
        so a host's `opened` work and the panel's layout land inside it.
        """
        card_id = self._transition_card if self._transition_card is not None else self._open
        tile = self.tile(card_id) if card_id is not None else None
        # A retarget stops the clock BEFORE the boundary re-places the children: the placement pass happens at a
        # boundary (progress frozen), never while frames are being painted. The scalar's VALUE is kept, so `start()`
        # below continues from it instead of restarting.
        if self._transition_anim is not None and self._transition_anim.state() == QPropertyAnimation.State.Running:
            self._transition_anim.stop()
        if self._transition_active:
            t = self._alpha()
            frame = self._capture_frame("composite")
            from_rect = self._card_box(t)
            from_radius = self._card_radius(t)
        else:
            frame = self._capture_frame("live")
            from_rect = QRect(tile.geometry()) if tile is not None else None
            from_radius = self._state_radius(tile)
        self._from_image = frame
        self._card_id = card_id
        self._card_from = from_rect
        self._card_from_radius = from_radius
        self._alpha_origin = self._transition if self._transition_active else 0.0
        if not self._transition_active:
            self._transition = 0.0
        self._transition_active = True
        # The live tree is resolved to its settled layout here (state, boxes, panel body, height) and STAYS on screen:
        # the overlay above it paints the composite, and it is the overlay - never a hidden/disabled deck - that gates
        # input. The host's synchronous `opened` handler must see a visible, focusable panel at this point.
        self._apply_layout_state()
        targets = self.target_rects()
        self._card_to = QRect(targets[card_id]) if card_id is not None and card_id in targets else None
        self._card_to_radius = self._state_radius(self.tile(card_id) if card_id is not None else None)
        self._show_overlay()
        self._install_key_gate()
        self.update()
        self._request_transition_start()

    def _request_transition_start(self) -> None:
        """Schedule the one-turn gap between the boundary and the first frame; idempotent while pending."""
        if not self._transition_active or self._start_pending:
            return
        self._start_pending = True
        QTimer.singleShot(0, self._start_transition)

    def _start_transition(self) -> None:
        """Capture the settled destination and run the one clock; input is already gated by the overlay."""
        self._start_pending = False
        if not self._transition_active:
            return
        # The host's `opened` work and the panel's layout have landed by now: re-resolve the boundary and recapture.
        self._apply_layout_state()
        if self._open is not None:
            tile = self.tile(self._open)
            if tile is not None:
                tile.prepare_stage_measure()
        # The destination frame is the settled LIVE tree, so the grab hides the overlay for its duration.
        self._to_image = self._capture_frame("live")
        if self._card_id is not None:
            targets = self.target_rects()
            if self._card_id in targets:
                self._card_to = QRect(targets[self._card_id])
            self._card_to_radius = self._state_radius(self.tile(self._card_id))
        self._overlay.update()
        self.update()
        anim = self._transition_animation()
        anim.setDuration(self._duration_ms())
        if anim.state() != QPropertyAnimation.State.Running:
            anim.stop()
            anim.setStartValue(self._transition)
            anim.setEndValue(1.0)
            anim.start()

    def _transition_animation(self) -> QPropertyAnimation:
        """The deck's ONE animation: a progress property, created once and never re-created."""
        if self._transition_anim is None:
            anim = QPropertyAnimation(self, b"transition", self)
            anim.setEasingCurve(_motion_curve())
            anim.finished.connect(self._finish_transition)
            self._transition_anim = anim
        return self._transition_anim

    def _finish_transition(self) -> None:
        """The last frame is the settled tree: clear the snapshot, restore the children and the input gate."""
        if not self._transition_active:
            return
        self._release_snapshot()
        self.update()

    def _end_transition(self) -> None:
        """Drop any snapshot state and settle the live tree (the non-animated path, a reduced-motion desktop)."""
        if self._transition_anim is not None:
            self._transition_anim.stop()
        self._release_snapshot()
        self.update()

    def _release_snapshot(self) -> None:
        """One exit for both endings: the settled tree is the screen again and the input gate is gone.

        Focus is NOT restored here: the host owns it (`opened`/`closed` handlers), and the live tree was never
        disabled or hidden, so whatever the host focused is still focused.
        """
        self._transition = 1.0
        self._transition_active = False
        self._start_pending = False
        self._from_image = None
        self._to_image = None
        self._card_from = None
        self._card_to = None
        self._remove_key_gate()
        self._overlay.hide()

    def _show_overlay(self) -> None:
        """Put the composite above every tile at the deck's current size; called at each boundary."""
        self._overlay.setGeometry(self.rect())
        self._overlay.raise_()
        self._overlay.show()

    def _install_key_gate(self) -> None:
        """Swallow keys aimed at the deck's subtree for the duration; the live tree stays enabled and focusable."""
        if self._key_gated:
            return
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)
            self._key_gated = True

    def _remove_key_gate(self) -> None:
        if not self._key_gated:
            return
        self._key_gated = False
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)

    def _paint_composite(self, target: QWidget) -> None:
        """Paint the transition composite into *target* (the overlay): the two frames crossfade, the card is a window.

        At t = 0 the `from` frame covers the deck exactly; at t = 1 the `to` frame does. In between, the destination
        layout is crossfaded everywhere EXCEPT the card window, and inside the window the source card and the
        destination card are scaled into one interpolated box. That is the tdesktop mechanism: one image, one scalar,
        an interpolated rect - the rail and the other cards come from the images, so no frame can flip a radius or
        erase a name.

        The target is filled with the deck's window colour first: an opening transition makes the deck TALLER at the
        boundary, so the `from` image is shorter than the overlay, and the live settled stage must not show through
        that strip. The colour is exactly what `grab()` fills unpainted areas with, so it matches the snapshot's own
        background.
        """
        if not self._transition_active or self._from_image is None:
            return
        t = self._alpha()
        p = QPainter(target)
        try:
            p.fillRect(target.rect(), self.palette().window())
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            if self._to_image is None or t <= 0.0:
                p.drawPixmap(0, 0, self._from_image)
                return
            if t >= 1.0:
                p.drawPixmap(0, 0, self._to_image)
                return
            box = self._card_box(t)
            if box is None:
                p.setOpacity(max(0.0, 1.0 - t))
                p.drawPixmap(0, 0, self._from_image)
                p.setOpacity(t)
                p.drawPixmap(0, 0, self._to_image)
                return
            radius = max(0, self._card_radius(t))
            path = QPainterPath()
            path.addRoundedRect(QRectF(box), float(radius), float(radius))
            window = QRegion(path.toFillPolygon().toPolygon())
            card_from = QRegion(self._card_from) if self._card_from is not None else QRegion()
            card_to = QRegion(self._card_to) if self._card_to is not None else QRegion()
            settled = card_from.united(card_to)
            growing = (self._card_to is not None and self._card_from is not None
                       and self._card_to.width() * self._card_to.height()
                       >= self._card_from.width() * self._card_from.height())
            # A - the rest of the deck: both settled layouts crossfade (the rail and the other cards come from the
            # images, so their names dissolve instead of vanishing and no radius flips).
            p.save()
            p.setClipRegion(QRegion(target.rect()).subtracted(settled))
            p.drawPixmap(0, 0, self._from_image)
            p.setOpacity(t)
            p.drawPixmap(0, 0, self._to_image)
            p.restore()
            # B - the card's old/new area outside the moving window. Growing: the old content there dissolves as the
            # window arrives. Shrinking: the destination is revealed behind the departing card.
            p.save()
            p.setClipRegion(settled.subtracted(window))
            if growing:
                p.setOpacity(max(0.0, 1.0 - t))
                p.drawPixmap(0, 0, self._from_image)
            else:
                p.drawPixmap(0, 0, self._to_image)
            p.restore()
            # The window itself: the source and destination card scaled into ONE interpolated box. Clipping the base
            # out of it is what keeps a card from being painted twice (full-size through the crossfade plus scaled).
            p.save()
            p.setClipPath(path)
            if self._card_from is not None and not self._card_from.isEmpty():
                p.drawPixmap(QRectF(box), self._from_image, QRectF(self._card_from))
            if self._card_to is not None and not self._card_to.isEmpty():
                p.setOpacity(t)
                p.drawPixmap(QRectF(box), self._to_image, QRectF(self._card_to))
            p.restore()
        finally:
            p.end()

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
        """True while the composite's clock runs (the one-turn pre-roll is not a frame yet)."""
        return (self._transition_anim is not None
                and self._transition_anim.state() == QPropertyAnimation.State.Running)

    def _sync_height(self) -> None:
        """The deck's own height follows the mode: a grid is rows of tiles, an open deck is its stage."""
        wanted = int(self.sizeHint().height())
        if wanted > 0 and wanted != self.height():
            self.setFixedHeight(wanted)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().resizeEvent(event)
        # The snapshot surface covers the deck exactly; it is a child, so it never resizes with the deck by itself.
        self._overlay.setGeometry(self.rect())
        # The guard is what breaks the `setFixedHeight -> resizeEvent -> relayout` cycle: the boundary's own height
        # change must not re-enter the layout. An outside resize mid-flight recaptures the composite at the new size
        # and keeps the clock running instead of snapping.
        if self._place_guard:
            return
        if self._transition_active:
            self._transition_card = self._card_id
            self._relayout(animate=True)
            return
        self._relayout(animate=False)

    # -- keyboard navigation --------------------------------------------------------------------------

    def _rail_tiles(self) -> list[DeckTile]:
        """The mini column beside an open stage, in the deck's construction (== visual) order."""
        return [tile for tile in self._tiles if tile.tile_id() != self._open]

    @staticmethod
    def _center_x(tile: DeckTile) -> float:
        """Screen x of a tile's centre — the same reference `ToolbarRowsSection._focus_near_x` uses."""
        return float(tile.mapToGlobal(tile.rect().center()).x())

    def _focus_target(self, tile: DeckTile, key: int) -> DeckTile | None:
        """The tile an arrow/Home/End from *tile* lands on, or None to yield the key to navigation.

        The grid is the shared centre-y rows with an x sort inside each row (`group_visual_rows`), so Up/Down use
        the 2-D rule: land on the tile in the neighbouring row whose x is closest to the departing tile's. A stage
        swaps the grid for one mini column: Up/Down walk that column, Left enters the stage, Right leaves it back
        to the mini the rail was on.
        """
        if self._open is not None:
            rail = self._rail_tiles()
            if tile.tile_id() == self._open:
                if key == Qt.Key.Key_Right:
                    if self._rail_focus is not None:
                        target = self.tile(self._rail_focus)
                        if target is not None and target in rail:
                            return target
                    return rail[0] if rail else None
                # The stage is not part of the rail walk; Left/Up/Down here are the deck's edges.
                return None
            if tile not in rail:
                return None
            if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
                index = rail.index(tile)
                step = 1 if key == Qt.Key.Key_Down else -1
                target_index = index + step
                return rail[target_index] if 0 <= target_index < len(rail) else None
            if key == Qt.Key.Key_Left:
                return self.tile(self._open)
            if key in (Qt.Key.Key_Home, Qt.Key.Key_End):
                return rail[0] if key == Qt.Key.Key_Home else rail[-1]
            return None

        rows = cast(list[list[DeckTile]], group_visual_rows(self._tiles))
        if not rows:
            return None
        if key in (Qt.Key.Key_Home, Qt.Key.Key_End):
            row = rows[0] if key == Qt.Key.Key_Home else rows[-1]
            return row[0] if key == Qt.Key.Key_Home else row[-1]
        row_index = next((index for index, row in enumerate(rows) if tile in row), None)
        if row_index is None:
            return None
        row = rows[row_index]
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            index = row.index(tile)
            target_index = index + (1 if key == Qt.Key.Key_Right else -1)
            return row[target_index] if 0 <= target_index < len(row) else None
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            target_row = row_index + (1 if key == Qt.Key.Key_Down else -1)
            if not 0 <= target_row < len(rows):
                return None
            ref_x = self._center_x(tile)
            return min(rows[target_row], key=lambda candidate: abs(self._center_x(candidate) - ref_x))
        return None

    def _move_focus(self, tile: DeckTile, key: int) -> bool:
        """Move the keyboard cursor to the target; False means the key must be yielded at the deck's edge."""
        target = self._focus_target(tile, key)
        if target is None or target is tile:
            return False
        from sli_ui_toolkit.ui.managers.nav_graph import focus_reason

        target.setFocus(focus_reason())
        if self._open is not None and target.state() == "mini":
            self._rail_focus = target.tile_id()
        return True

    def _escape_shortcut(self) -> None:
        """Escape closes the open stage from ANY descendant.

        `keyPressEvent` below runs only while the DECK holds focus; with focus inside the open panel - a checkbox, the
        model combo, a spin field - Escape went to that child and the panel stayed open, which the audit reported as
        `no_escape` on all five stages (measured 2026-12-04). A `WidgetWithChildrenShortcut` reaches the deck from its
        own subtree, which is exactly the TV rule: a surface closes from anywhere inside it.
        """
        from PySide6.QtGui import QKeySequence, QShortcut

        if getattr(self, "_escape", None) is not None:
            return
        shortcut = QShortcut(QKeySequence("Escape"), self)
        shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut.activated.connect(self._close_from_anywhere)
        self._escape = shortcut

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt API
        """Two jobs: gate input during a transition, and close the stage on Escape from any descendant.

        While `_transition_active` the overlay owns the screen, so keys aimed at the deck's subtree (its tiles, the
        open panel's controls and the deck itself) are swallowed here - the live tree stays enabled and focused, which
        is what a host's synchronous `opened` handler needs. This runs as an application filter (`_install_key_gate`)
        and, for the panel's children, as the Escape filter below; swallowing before the Escape branch is deliberate:
        Escape must not close a stage mid-flight.

        The Escape branch exists because a `QShortcut` never fired for the panel's controls (measured 2026-12-04):
        the panel's widgets are not in the shortcut's widget chain, so a filter installed on them when the stage opens
        is the mechanism that does not depend on where the panel is parented.
        """
        from PySide6.QtCore import QEvent, Qt

        kind = event.type()
        if self._transition_active and kind in (
                QEvent.Type.KeyPress, QEvent.Type.KeyRelease,
                QEvent.Type.ShortcutOverride, QEvent.Type.Shortcut):
            if watched is self or (isinstance(watched, QWidget) and self.isAncestorOf(watched)):
                return True
        if self._open is not None and kind == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self._close_from_anywhere()
            return True
        return super().eventFilter(watched, event)

    def _watch_panel(self, tile_id: str | None) -> None:
        """Install/uninstall the Escape filter on the open panel's descendants."""
        from PySide6.QtWidgets import QWidget

        if self._watched:
            for widget in self._watched:
                try:
                    widget.removeEventFilter(self)
                except RuntimeError:
                    pass
            self._watched = []
        if tile_id is None:
            return
        tile = self.tile(tile_id)
        panel = tile.panel() if tile is not None else None
        if panel is None:
            return
        for widget in [panel, *panel.findChildren(QWidget)]:
            widget.installEventFilter(self)
            self._watched.append(widget)

    def _close_from_anywhere(self) -> None:
        """Close the open stage and give focus back to the tile that opened it (the opener rule)."""
        if self._open is None:
            return
        previous = self._open
        self.close()
        opener = self.tile(previous)
        if opener is not None and not opener.hasFocus():
            from sli_ui_toolkit.ui.managers.nav_graph import focus_reason

            opener.setFocus(focus_reason())

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt API
        if event.key() == Qt.Key.Key_Escape and self._open is not None:
            previous = self._open
            self.close()
            opener = self.tile(previous)
            if opener is not None and not opener.hasFocus():
                from sli_ui_toolkit.ui.managers.nav_graph import focus_reason

                opener.setFocus(focus_reason())
            event.accept()
            return
        super().keyPressEvent(event)
