"""Single source of truth for toolkit UI typefaces.

Why this exists
---------------
Qt has two traps that make widgets silently fall back to the system face:

1. ``QFont()`` / ``QApplication.font()`` / copying ``widget.font()`` after the
   widget was first resolved *before* the host swapped ``QApplication.font()``
   bakes the old family.
2. Any stylesheet on a text widget (even ``color: …`` only) makes Qt
   **ignore** ``setFont()`` when painting.

``UiFont`` is the toolkit-side answer (mirrors ``ThemeManager`` for color).

**Dogma:** toolkit paint / label / metrics code must not call ``QFont()`` or
``QApplication.font()`` for UI text. Use:

* ``ui_font(...)`` — resolve from the pinned UI face
* ``rebase_font(existing)`` — keep size/weight from a caller font, force UI family
* ``paint_font(widget)`` — UI family + size hints from a widget
* ``apply_text_color`` — color via palette, never color-only QSS

Host wiring (Improve-ImgSLI ``FontManager``)::

    from sli_ui_toolkit.managers import UiFont
    app.setFont(new_font)
    UiFont.get_instance().set_family(new_font.family())
    UiFont.get_instance().sync_from_application()
"""

from __future__ import annotations

import logging
import weakref
from typing import Any, Optional

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPalette
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.ui.managers.ui_metrics import UiMetrics
from sli_ui_toolkit.ui.managers.ui_scale import UiScale

_LOG = logging.getLogger(__name__)


def _application_families() -> list[str]:
    """Families installed on ``QApplication.font()`` (host fallback chain)."""
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        return []
    return [name for name in app.font().families() if name]


def _set_ui_family(font: QFont, family: str, *, source: QFont | None = None) -> None:
    """Set the UI family without discarding the host's fallback chain.

    ``QFont.setFamily`` *clears* families installed via ``QFont.setFamilies``.
    The host puts its bundled CJK fallback (Noto Sans SC) into that chain, so a
    bare ``setFamily`` silently sent CJK text back to whatever the system had:
    different glyphs per machine (non-reproducible help figures) and tofu on a
    runner with no CJK font. Keep the chain, primary first.
    """
    names = [family]
    # Host chain first (it is the product's declared fallback order), then any
    # extra families the caller's font carried.
    sources = [_application_families(), source.families() if source is not None else []]
    for source_names in sources:
        for name in source_names:
            if name and name not in names:
                names.append(name)
    if len(names) > 1:
        font.setFamilies(names)
    else:
        font.setFamily(family)

class UiFont(QObject):
    """Process-wide UI typeface resolver for toolkit widgets."""

    _instance: Optional["UiFont"] = None
    font_changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._family_override: str | None = None
        self._event_filter_installed = False
        #: name -> family, see `register_role`.
        self._roles: dict[str, str] = {}
        # Live apply() wirings, keyed weakly by widget: re-applying to the
        # same widget first disconnects the previous resync instead of
        # stacking a duplicate (one font change then re-ran setFont N
        # times). Entries vanish on their own when the widget dies.
        self._apply_connections: weakref.WeakKeyDictionary[
            QWidget, list[tuple[Any, Any]]
        ] = weakref.WeakKeyDictionary()

    @classmethod
    def get_instance(cls) -> "UiFont":
        if cls._instance is None:
            cls._instance = UiFont()
        return cls._instance

    def family(self) -> str:
        """Active UI family (override, else ``QApplication.font()``)."""
        if self._family_override:
            return self._family_override
        app = QApplication.instance()
        if isinstance(app, QApplication):
            family = app.font().family()
            if family:
                return family
        return QFont().family()

    def set_family(self, family: str | None) -> None:
        """Pin a face (e.g. after the host loads a builtin TTF).

        Pass ``None`` to follow ``QApplication.font()`` again.
        """
        normalized = (family or "").strip() or None
        if normalized == self._family_override:
            return
        self._family_override = normalized
        self._emit_changed()

    def sync_from_application(self) -> None:
        """Notify listeners after the host's ``app.setFont(...)``."""
        self._install_event_filter()
        self._emit_changed()

    def base_font(self) -> QFont:
        """Copy of the current UI face (size from the application font).

        The inherited size is scaled by ``UiScale``: the application font
        itself always stays at the design size, and scaling happens here at
        resolution time. ``resolve()`` / ``rebase()`` build on this, so
        every UI text path ends up multiplied exactly once.
        """
        app = QApplication.instance()
        if isinstance(app, QApplication):
            font = QFont(app.font())
        else:
            font = QFont()
        family = self.family()
        if family:
            _set_ui_family(font, family)
        factor = UiScale.get_instance().factor()
        if factor != 1.0:
            if font.pixelSize() > 0:
                font.setPixelSize(UiScale.get_instance().scaled_px(font.pixelSize()))
            else:
                font.setPointSizeF(font.pointSizeF() * factor)
        # Assert the size into the font's resolve mask before it is handed to
        # a widget — see ``pin_font_size`` (a copy carries the size *value*
        # without the resolved bit, and ``QWidget.setFont`` would fill it from
        # the ancestor chain, which may still hold the pre-apply face).
        return pin_font_size(font)

    # -- font ROLES -----------------------------------------------------------------------------------------------
    #
    # A role is a NAME for a face ("mono") that a host registers once, so no call site has to carry a family string
    # that may not exist on the machine: `ui_font(family="monospace")` resolves to the proportional UI face with
    # byte-identical metrics on a host without that alias (measured 2026-12-02), i.e. a typo is silent. The registry
    # validates at registration (`QFontInfo.exactMatch` / `fixedPitch`) and warns once, so the one place a face is
    # named is also the one place a missing face is loud.

    def register_role(self, name: str, family: str, *, require_fixed_pitch: bool = False) -> str:
        """Register ``family`` under ``name`` and answer the family actually registered.

        A family that does not resolve exactly is still registered (a host may know better than this process's font
        database) but the mismatch is WARNED once, because the alternative is a silent proportional fallback painted
        under a role whose whole purpose is a fixed-pitch column.
        """
        from PySide6.QtGui import QFontInfo

        info = QFontInfo(QFont(family))
        if not info.exactMatch():
            _LOG.warning("font role %r: %r does not resolve exactly on this host (got %r) - it will paint as that",
                         name, family, info.family())
        elif require_fixed_pitch and not info.fixedPitch():
            _LOG.warning("font role %r: %r resolves but is not fixed-pitch", name, family)
        self._roles[str(name)] = str(family)
        return str(family)

    def role_family(self, name: str | None) -> str | None:
        """The family registered under ``name``, or ``None`` when it is not a registered role."""
        if not name:
            return None
        return self._roles.get(str(name))

    def roles(self) -> dict[str, str]:
        """A copy of the registry - for a host that wants to report what it registered."""
        return dict(self._roles)

    def resolve(
        self,
        *,
        pixel_size: int | None = None,
        point_size: int | float | None = None,
        bold: bool | None = None,
        italic: bool | None = None,
        underline: bool | None = None,
        strike_out: bool | None = None,
        family: str | None = None,
        weight: int | None = None,
    ) -> QFont:
        """Build a font from the UI face with optional local overrides.

        ``pixel_size`` / ``point_size`` are **design values** — they are
        multiplied by the current ``UiScale`` factor here (exactly once),
        so callers pass the 1.0-baseline size and never touch the factor
        themselves. ``rebase()`` passes source-font sizes through here too;
        its sources are design-sized (the application font is never scaled
        in place), so the multiply applies to them exactly once as well.
        """
        scale = UiScale.get_instance()
        font = self.base_font()
        if family:
            # A registered ROLE resolves to its face here; anything else is a literal family and keeps working.
            _set_ui_family(font, self._roles.get(str(family), family), source=font)
        if pixel_size is not None:
            font.setPixelSize(scale.scaled_px(pixel_size))
        elif point_size is not None:
            font.setPointSizeF(float(point_size) * scale.factor())
        if bold is not None:
            font.setBold(bool(bold))
        if italic is not None:
            font.setItalic(bool(italic))
        if underline is not None:
            font.setUnderline(bool(underline))
        if strike_out is not None:
            font.setStrikeOut(bool(strike_out))
        if weight is not None:
            font.setWeight(QFont.Weight(int(weight)))
        return font

    def rebase(self, source: QFont | None = None, **overrides) -> QFont:
        """Keep size/style from ``source``, but force the UI family.

        Use this when a caller hands you a ``QFont`` that may still carry a
        baked system face from before the host applied the builtin font.
        """
        kwargs = dict(overrides)
        if source is not None:
            if kwargs.get("pixel_size") is None and source.pixelSize() > 0:
                kwargs["pixel_size"] = source.pixelSize()
            elif kwargs.get("point_size") is None and source.pointSizeF() > 0:
                kwargs["point_size"] = source.pointSizeF()
            if kwargs.get("bold") is None:
                kwargs["bold"] = source.bold()
            if kwargs.get("italic") is None:
                kwargs["italic"] = source.italic()
            if kwargs.get("underline") is None:
                kwargs["underline"] = source.underline()
            if kwargs.get("strike_out") is None:
                kwargs["strike_out"] = source.strikeOut()
        return self.resolve(**kwargs)

    def paint_font(self, widget: QWidget | None = None, **overrides) -> QFont:
        """Font for custom painters: UI family + size/weight hints from a widget.

        A widget whose font came from `apply()` already carries a SCALED size, so its size is preserved instead of
        being multiplied by the factor a second time (`_applied_size_matches`). A caller's explicit
        `pixel_size=`/`point_size=` is design space and still wins - it goes through `rebase()` as before.
        """
        source = widget.font() if widget is not None else None
        merged = dict(overrides)
        if widget is not None and bool(widget.property("sliBold")):
            merged["bold"] = True
        if (
            source is not None
            and "pixel_size" not in merged
            and "point_size" not in merged
            and _applied_size_matches(widget, source)
        ):
            font = rebase_family(source)
            for key in ("bold", "italic", "underline", "strike_out", "weight"):
                if key in merged:
                    value = merged[key]
                    if key == "bold":
                        font.setBold(bool(value))
                    elif key == "italic":
                        font.setItalic(bool(value))
                    elif key == "underline":
                        font.setUnderline(bool(value))
                    elif key == "strike_out":
                        font.setStrikeOut(bool(value))
                    else:
                        font.setWeight(QFont.Weight(int(value)))
            return pin_font_size(font)
        return self.rebase(source, **merged)

    def apply(self, widget: QWidget, **overrides) -> QFont:
        """``setFont(resolve(...))`` on ``widget`` and return the font used.

        Also keeps ``widget`` in sync with any *future* real font change
        (``font_changed``) using these same ``overrides`` -- not just the
        one baked in by this call. ``resolve()`` reads
        ``QApplication.font()`` at the exact moment it runs, and
        ``QWidget.setFont()`` marks ``WA_SetFont``, so Qt never
        retroactively re-cascades a later ``ApplicationFontChange`` onto a
        widget on its own. A widget constructed before the host finishes
        its own startup font correction (``FontManager.apply_from_state()``
        in Improve-ImgSLI, or equivalent) would otherwise bake in whatever
        transient system-fallback font was active at that moment and never
        recover -- confirmed live via a plain ``QLabel`` stuck on a 10pt
        fallback face while the app's real UI font (12pt) was already/about
        to be set moments later in that same startup sequence, previously
        "fixed" only by accident (an unrelated full-widget-tree
        unpolish+polish pass happening to run for a different reason).
        ``Label`` already covers itself the same way internally (see its
        own ``font_changed``-connected ``_apply_style``) -- this generalizes
        the same protection to any other ``apply()`` caller, a bare
        ``QLabel`` included, so callers don't each need their own
        `font_changed` plumbing.

        Safe against ``widget`` being destroyed later: disconnects itself
        via ``widget.destroyed`` rather than leaving a dangling connection
        to a freed C++ object. The resync closure holds only a weak
        reference, so an applied widget is still released on teardown
        instead of being kept alive by the singleton's own signal."""
        font = self.resolve(**overrides)
        widget.setFont(font)
        _record_applied_size(widget, overrides)

        self._disconnect_apply(widget)
        ref = weakref.ref(widget)
        connections: list[tuple[Any, Any]] = []

        def _resync() -> None:
            target = ref()
            if target is None:
                # Widget gone without destroyed firing (GC path): drop our
                # connections rather than resyncing a corpse forever.
                for sig, conn in list(connections):
                    try:
                        sig.disconnect(conn)
                    except (RuntimeError, TypeError):
                        pass
                connections.clear()
                return
            target.setFont(self.resolve(**overrides))
            _record_applied_size(target, overrides)

        connections.append(
            (self.font_changed, self.font_changed.connect(_resync))
        )
        scale = UiScale.get_instance()
        connections.append(
            (scale.scale_changed, scale.scale_changed.connect(_resync))
        )
        self._apply_connections[widget] = connections

        def _cleanup() -> None:
            # Best-effort teardown: at interpreter/app shutdown the
            # connection may already be gone (sender destroyed first), and
            # shiboken emits a RuntimeWarning instead of raising — silence
            # the harmless noise.
            import warnings

            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                for sig, conn in connections:
                    try:
                        sig.disconnect(conn)
                    except (RuntimeError, TypeError):
                        pass
            # Look the widget up through the weakref: closing over `widget`
            # here would pin the wrapper from its own destroyed signal.
            target = ref()
            if target is not None:
                try:
                    self._apply_connections.pop(target, None)
                except Exception:
                    pass

        widget.destroyed.connect(_cleanup)
        return font

    def _disconnect_apply(self, widget: QWidget) -> None:
        """Drop a previous apply() wiring for *widget*, if any."""
        old = self._apply_connections.pop(widget, None)
        if not old:
            return
        import warnings

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            for sig, conn in old:
                try:
                    sig.disconnect(conn)
                except (RuntimeError, TypeError):
                    pass

    def eventFilter(self, obj, event):  # noqa: N802 — Qt API
        if event.type() == QEvent.Type.ApplicationFontChange:
            self._emit_changed()
        return False

    def _install_event_filter(self) -> None:
        if self._event_filter_installed:
            return
        app = QApplication.instance()
        if app is None:
            return
        app.installEventFilter(self)
        self._event_filter_installed = True

    def _emit_changed(self) -> None:
        self._install_event_filter()
        self.font_changed.emit()
        # Feed the unified appearance bus (UiMetrics.changed carries the
        # "font" axis), so widgets that derive geometry from the UI font
        # subscribe once instead of remembering to connect font_changed
        # *and* scale_changed.
        UiMetrics.get_instance().emit_appearance({"font"})


def pin_font_size(font: QFont) -> QFont:
    """Assert *font*'s size so Qt cannot merge a stale ancestor's (in place).

    ``QFont`` copies carry a size *value* without necessarily a resolved size
    bit, and ``QWidget.setFont`` fills every unresolved attribute from the
    widget's inherited font — the *ancestor chain*, which may still carry the
    pre-apply face. Measured live (2026-10-19): Improve-ImgSLI's workspace tab
    bar pinned ``Source Sans 3`` 12 pt, Qt applied 11 pt from the window chain,
    the first tab was sized 178x37 instead of 186x38, and the pill jumped a
    beat later when the shown window re-resolved the chain — the "first tab
    wrong for a couple of frames, then resizes" report.

    Every font copy a widget is going to be given goes through this, or
    through ``ui_font``/``paint_font``/``apply_ui_font``/``rebase_*`` (which
    call it). ``tests/test_font_resolution_contract.py`` fails a raw copy, so
    the class cannot come back silently.
    """
    if font.pixelSize() > 0:
        font.setPixelSize(font.pixelSize())
    elif font.pointSizeF() > 0:
        font.setPointSizeF(font.pointSizeF())
    return font


#: Dynamic widget property recording what `apply()` last resolved, as ``("px"|"pt", design_value)``.
#:
#: `apply()` writes a *resolved* (already scaled) font onto the widget, while `rebase()`/`paint_font()` treat a
#: source size as DESIGN space and multiply it by the factor again - so a painter measuring an applied widget used
#: to see the size twice (measured 2026-11-24: a toolkit `Button` applied with `pixel_size=12` painted at 27 px at
#: factor 1.5 and 48 px at 2.0, i.e. squared; the process tab strip then needed 1475 px at 2.0 instead of ~886).
#: The marker lets `paint_font()` tell the two apart WITHOUT changing `apply()`'s contract, and it self-validates:
#: if someone later sets a different font on the widget, the recorded value no longer matches the live size and
#: the design-space path is used again.
APPLIED_SIZE_PROPERTY = "sliAppliedSize"


def _record_applied_size(widget, overrides) -> None:
    """Remember the design size `apply()` resolved onto ``widget`` (no size override -> no marker)."""
    pixel_size = overrides.get("pixel_size")
    point_size = overrides.get("point_size")
    if pixel_size is not None:
        widget.setProperty(APPLIED_SIZE_PROPERTY, ("px", int(pixel_size)))
    elif point_size is not None:
        widget.setProperty(APPLIED_SIZE_PROPERTY, ("pt", float(point_size)))
    else:
        try:
            widget.setProperty(APPLIED_SIZE_PROPERTY, None)
        except Exception:
            pass


def _applied_size_matches(widget, font: QFont) -> bool:
    """True when ``font`` is exactly what `apply()` resolved for this widget (so its size is already scaled)."""
    if widget is None or font is None:
        return False
    marker = widget.property(APPLIED_SIZE_PROPERTY)
    if not isinstance(marker, (tuple, list)) or len(marker) != 2:
        return False
    kind, value = marker
    scale = UiScale.get_instance()
    if kind == "px":
        return font.pixelSize() > 0 and font.pixelSize() == scale.scaled_px(int(value))
    if kind == "pt":
        return font.pointSizeF() > 0 and abs(font.pointSizeF() - float(value) * scale.factor()) < 0.01
    return False


def ui_font(**overrides) -> QFont:
    """Resolve a UI font — preferred entry point for paint / layout code."""
    return UiFont.get_instance().resolve(**overrides)


def rebase_font(source: QFont | None = None, **overrides) -> QFont:
    """Force UI family onto an existing font (or build a fresh UI font)."""
    return UiFont.get_instance().rebase(source, **overrides)


def rebase_family(font: QFont | None = None) -> QFont:
    """Force the UI family onto ``font``, preserving its size exactly.

    ``rebase_font`` treats the source size as design space and multiplies it
    by the UiScale factor; fonts that are *already* scale-resolved
    (``paint_font()``/``ui_font()`` results, or live widget metrics such as
    ``getItemFont()``) must not be scaled a second time — this is the
    size-preserving, family-only variant for those.
    """
    result = QFont(font if font is not None else QFont())
    family = UiFont.get_instance().family()
    if family:
        _set_ui_family(result, family, source=result)
    return pin_font_size(result)


def paint_font(widget: QWidget | None = None, **overrides) -> QFont:
    """Painter helper: UI family + size/weight hints from ``widget``."""
    return UiFont.get_instance().paint_font(widget, **overrides)


def apply_ui_font(widget: QWidget, **overrides) -> QFont:
    """Apply ``ui_font(**overrides)`` onto ``widget``."""
    return UiFont.get_instance().apply(widget, **overrides)


def apply_text_color(widget: QWidget, color: QColor | None) -> None:
    """Set text color via palette; clear color-only stylesheets.

    Never use ``setStyleSheet("color:…")`` on toolkit text widgets — Qt then
    ignores ``setFont()`` when painting.

    Starts from the application palette so Window/Base roles track the active
    theme; only WindowText/Text are overridden. Re-call after reparent —
    Qt can wipe ``WA_SetPalette`` colors on ``ParentChange``.
    """
    sheet = widget.styleSheet() or ""
    if sheet.strip():
        stripped = sheet.strip().rstrip(";")
        if stripped.lower().startswith("color:") and "{" not in stripped:
            widget.setStyleSheet("")
    if color is None or not color.isValid():
        return
    app = QApplication.instance()
    palette = QPalette(app.palette()) if isinstance(app, QApplication) else QPalette(widget.palette())
    palette.setColor(QPalette.ColorRole.WindowText, color)
    palette.setColor(QPalette.ColorRole.Text, color)
    widget.setPalette(palette)
    widget.setAttribute(Qt.WidgetAttribute.WA_SetPalette, True)


# Fudge added by measure_text_width so panels sized from it never clip glyphs.
_TEXT_WIDTH_FUDGE = 8


def measure_text_width(fm: QFontMetrics, text: str) -> int:
    """Layout-safe text width: ``max(horizontalAdvance, boundingRect) + 8px``.

    Plain ``horizontalAdvance`` under-measures some UI fonts (kerning,
    hinting, wide glyphs like "…"), so a panel sized exactly to it clips the
    painted text. This is the toolkit's text-width normalizer — rows, menu
    items and flyout cells should size from it (see ``ButtonRow.size`` /
    ``ContextMenuRow``), not from raw ``QFontMetrics``.
    """
    if not text:
        return 0
    return max(fm.horizontalAdvance(text), fm.boundingRect(text).width()) + _TEXT_WIDTH_FUDGE


__all__ = [
    "UiFont",
    "apply_text_color",
    "apply_ui_font",
    "measure_text_width",
    "paint_font",
    "pin_font_size",
    "rebase_font",
    "ui_font",
]
