"""Host-facing facade over ``Text``: one options contract for three modes.

A host that wants a caption, a markdown page, an HTML body or a code buffer
otherwise has to know which constructor kwargs and which setters belong to
which of ``Text``'s modes — and which of them the widget re-resolves on its
own. ``TextOptions`` states the display intent once; ``TextFacade`` translates
it into ``Text`` calls. These are thin adapters over the existing widget: no
second rendering path, no per-mode host code.

The shared contract of the text refactor (both lanes implement the same one):

* **size** — design space only (:class:`TextSize`). ``ui_font`` multiplies it
  by the UI scale exactly once, and no host surface mutates a ``QFont`` size.
* **format** — explicit and never coerced: a conversion the surface cannot
  render raises ``ValueError`` instead of reinterpreting the content silently.
* **selection/copy** — ``copy()`` writes the visible text to the clipboard and
  ends the selection gesture; ``selected(as_source=True)`` answers the source
  markdown in document mode. Both delegate to ``Text``, which owns the rule.
* **geometry** — ``fit="hint"`` leaves ``Text``'s own size hint alone;
  ``fit="content"`` pins the height to the content height (the engine's, in
  engine modes) — the one case where a host declares it wants the widget
  exactly as tall as the body.
* **typography** — ``text_key`` binds the toolkit translator; size and family
  are the only font inputs, and ``ui_font`` resolves them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtGui import QFont, QFontInfo
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.ui.managers.ui_font import ui_font
from sli_ui_toolkit.ui.managers.ui_metrics import (
    AXIS_FONT,
    AXIS_SCALE,
    connect_ui_metrics,
)
from sli_ui_toolkit.ui.managers.ui_scale import UiScale
from sli_ui_toolkit.ui.widgets.text.text import Text
from sli_ui_toolkit.ui.widgets.text.variants import get_text_variant

ContentFormat = Literal["plain", "markdown", "html", "blocks", "code"]
Fit = Literal["hint", "content"]
Surface = Literal["text", "rich"]

_FORMATS = frozenset({"plain", "markdown", "html", "blocks", "code"})
#: Formats the document engine renders (all three share ``mode="document"``).
_DOCUMENT_FORMATS = frozenset({"markdown", "html", "blocks"})
_FITS = frozenset({"hint", "content"})
_UNITS = frozenset({"pt", "px"})
_SURFACES = frozenset({"text", "rich"})

#: Dynamic properties the facade leaves on a handle (its own bookkeeping).
_FORMAT_PROPERTY = "sliTextFacadeFormat"
_SURFACE_PROPERTY = "sliTextFacadeSurface"


@dataclass(frozen=True)
class TextSize:
    """A text size in *design space* — never pre-multiplied by the UI scale.

    ``unit="px"`` is what ``Text``'s ``pixel_size`` channel consumes;
    ``unit="pt"`` keeps a point size for hosts whose design states points.
    Both resolve through ``ui_font`` exactly once, at the surface that applies
    them, so a size never depends on the call order of a scale change.
    """

    value: float
    unit: Literal["pt", "px"] = "pt"

    def __post_init__(self) -> None:
        if self.unit not in _UNITS:
            raise ValueError(
                f"TextSize unit must be 'pt' or 'px', got {self.unit!r}"
            )
        if not float(self.value) > 0:
            raise ValueError(f"TextSize value must be positive, got {self.value!r}")


@dataclass(frozen=True)
class TextOptions:
    """The whole display intent of one text surface (see the module docstring)."""

    content: str = ""
    format: ContentFormat = "plain"
    size: TextSize | None = None
    variant: str = "body"
    family: str | None = None
    selectable: bool = False
    context_menu: bool = True
    fit: Fit = "hint"
    text_key: str | None = None

    def __post_init__(self) -> None:
        if self.format not in _FORMATS:
            raise ValueError(
                f"TextOptions format must be one of {sorted(_FORMATS)}, "
                f"got {self.format!r}"
            )
        if self.fit not in _FITS:
            raise ValueError(
                f'TextOptions fit must be "hint" or "content", got {self.fit!r}'
            )


def _design_pixels(size: TextSize) -> int:
    """Design-space pixel size for a :class:`TextSize`.

    ``Text``'s size channel is design pixels: ``Text._apply_style`` hands them
    to ``ui_font(pixel_size=...)``, which multiplies by ``UiScale`` exactly
    once. A ``px`` size is already in that space. A ``pt`` size is converted
    at the current UI scale and divided back out, so the point keeps its DPI
    meaning while the scale still applies exactly once (12 pt is 16 design px
    at Qt's 96 DPI, whatever the factor).
    """
    if size.unit == "px":
        return max(1, int(round(float(size.value))))
    factor = UiScale.get_instance().factor() or 1.0
    resolved = QFontInfo(ui_font(point_size=float(size.value))).pixelSize()
    if resolved <= 0:
        resolved = int(round(float(size.value) * 96.0 / 72.0 * factor))
    return max(1, int(round(resolved / factor)))


def _as_text(handle: QWidget) -> Text:
    if not isinstance(handle, Text):
        raise TypeError(
            f"TextFacade handles are Text widgets, not {type(handle).__name__}"
        )
    return handle


def _attached(handle: QWidget, kind: type) -> object | None:
    """The facade helper of ``kind`` parented to ``handle`` (``None`` if absent)."""
    for child in handle.children():
        if isinstance(child, kind):
            return child
    return None


def _created_format(handle: QWidget) -> str:
    return str(handle.property(_FORMAT_PROPERTY) or "plain")


class _ContentFit(QObject):
    """Pin a handle's height to its content (``TextOptions.fit="content"``).

    The engine's content height is authoritative in engine modes (the same
    value ``Text.size_hint_from_content`` reports); plain mode measures its own
    text at the current width — the widget's plain ``sizeHint`` is a
    single-line hint even when wrapped, so relying on it would clip the body.

    A width change re-lays the content out, so the pass is deferred one event
    loop turn: measuring inside ``resizeEvent`` reads the width the widget is
    about to leave (the stale-width defect the rich pane was fixed for).
    """

    def __init__(self, handle: Text) -> None:
        super().__init__(handle)
        self._handle = handle
        self._syncing = False
        handle.installEventFilter(self)
        engine = handle.canvas()
        if engine is not None:
            engine.contentHeightChanged.connect(self.schedule)
        self.schedule()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt API
        if obj is self._handle and event.type() == QEvent.Type.Resize:
            self.schedule()
        return False

    def schedule(self, *_args: object) -> None:
        # Receiver overload: a bare functor keeps this helper alive past a
        # host that destroys the widget first (see RichTextView._sync_height).
        QTimer.singleShot(0, self, self.sync)

    def sync(self) -> None:
        handle = self._handle
        if self._syncing or handle.width() <= 1:
            return
        engine = handle.canvas()
        if engine is not None:
            height = engine.minimumHeight()
        elif handle.hasHeightForWidth():
            height = handle.heightForWidth(handle.width())
        else:
            height = handle.sizeHint().height()
        height = max(1, int(height))
        if (
            handle.minimumHeight() == height
            and handle.maximumHeight() == height
        ):
            return
        self._syncing = True
        try:
            handle.setFixedHeight(height)
            handle.updateGeometry()
        finally:
            self._syncing = False


class _NoContextMenu(QObject):
    """Swallow right-click on a surface that declared ``context_menu=False``.

    ``Text``'s built-in plain-mode label menu is opened from
    ``contextMenuEvent``; filtering the event before it is the one way to turn
    the menu off without a second menu rule. A suppressed menu also suppresses
    ``textContextMenuRequested`` for that surface — the option means "this
    surface has no menu", not "menu with no entries".
    """

    def __init__(self, handle: Text) -> None:
        super().__init__(handle)
        self._handle = handle
        handle.installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt API
        if obj is self._handle and event.type() == QEvent.Type.ContextMenu:
            event.accept()
            return True
        return False


class _RichTypography(QObject):
    """Keep a rich (``set_html``) body's font resolved from design options.

    ``RichDocumentSurface`` paints with one ``QFont`` (a ``QTextDocument``
    default font), which does not re-resolve on its own, so this is the one
    place in the facade where a font object exists. It is built by
    ``ui_font`` — design size multiplied by the scale exactly once — and
    rebuilt whenever the UI face or the factor changes.
    """

    def __init__(
        self,
        handle: Text,
        *,
        size: TextSize | None,
        variant: str,
        family: str | None,
    ) -> None:
        super().__init__(handle)
        self._handle = handle
        self._size = size
        self._variant = str(variant or "body")
        self._family = family
        connect_ui_metrics(
            handle, self.refresh, axes=frozenset({AXIS_FONT, AXIS_SCALE})
        )

    def update(
        self,
        *,
        size: TextSize | None,
        variant: str | None,
        family: str | None,
    ) -> None:
        if size is not None:
            self._size = size
        if variant is not None:
            self._variant = str(variant or "body")
        if family is not None:
            self._family = family
        self.refresh()

    def refresh(self, *_args: object) -> None:
        self._handle.set_rich_font(self.font())

    def font(self) -> QFont:
        """The resolved body face (a point size goes through ``ui_font`` as-is)."""
        spec = get_text_variant(self._variant)
        if self._size is not None and self._size.unit == "pt":
            return ui_font(
                point_size=float(self._size.value),
                family=self._family,
                bold=spec.bold,
            )
        pixel_size = (
            _design_pixels(self._size)
            if self._size is not None
            else spec.pixel_size
        )
        return ui_font(pixel_size=pixel_size, family=self._family, bold=spec.bold)


def _plain_to_html(text: str) -> str:
    """Visible plain text as a rich body (the one declared plain→HTML step)."""
    from html import escape

    return escape(str(text)).replace("\n", "<br>")


class TextFacade:
    """Thin adapter that turns :class:`TextOptions` into ``Text`` calls.

    Stateless: every entry point takes the handle ``create`` returned, so a
    host keeps a plain ``QWidget`` and the facade adds no second object graph
    to keep alive (the helpers it installs are parented to the handle and die
    with it).
    """

    @staticmethod
    def create(
        parent: QWidget | None,
        options: TextOptions,
        *,
        surface: Surface = "text",
    ) -> QWidget:
        """Build the surface ``options`` asks for and return the handle.

        ``surface="text"`` is the painted ``Text`` (plain, markdown/html/blocks
        document, or a read-only code buffer); ``surface="rich"`` is the
        ``QTextDocument`` body a `QLabel`-derived rich pane needs — HTML, or
        plain text escaped into it. A format the chosen surface cannot render
        is rejected here rather than converted by guesswork.
        """
        if not isinstance(options, TextOptions):
            raise TypeError(
                f"TextFacade.create takes TextOptions, not {type(options).__name__}"
            )
        if surface not in _SURFACES:
            raise ValueError(
                f'TextFacade surface must be "text" or "rich", got {surface!r}'
            )
        fmt = options.format
        if surface == "rich" and fmt not in ("plain", "html"):
            raise ValueError(
                f'surface="rich" renders a QTextDocument body; format={fmt!r} '
                'needs a converter the facade will not guess — use '
                'surface="text" or format="html"/"plain"'
            )

        mode = (
            "document"
            if fmt in _DOCUMENT_FORMATS or surface == "rich"
            else str(fmt)
        )
        # Only plain / code / markdown can be handed to the constructor: the
        # document constructor parses its text as MARKDOWN, so an HTML or
        # pre-parsed-blocks body has to arrive through its own setter.
        initial = (
            options.content
            if surface == "text" and fmt in ("plain", "code", "markdown")
            else ""
        )
        handle = Text(
            initial,
            parent,
            mode=mode,
            variant=options.variant,
            family=options.family,
            selectable=options.selectable,
            text_key=options.text_key,
        )
        handle.setProperty(_FORMAT_PROPERTY, fmt)
        handle.setProperty(_SURFACE_PROPERTY, surface)

        if surface == "rich":
            # The body font must be in place before the document is built:
            # `set_rich_html` creates the QTextDocument with the stored face.
            typography = _RichTypography(
                handle,
                size=options.size,
                variant=options.variant,
                family=options.family,
            )
            typography.refresh()
            content = (
                _plain_to_html(options.content)
                if fmt == "plain"
                else str(options.content)
            )
            handle.set_html(content)
        else:
            if options.size is not None:
                handle.setPixelSize(_design_pixels(options.size))
            if fmt in ("html", "blocks"):
                # The constructor path parsed its text as markdown, so these
                # two arrive through their own setter — that is also what puts
                # the engine into the declared mode for later set_content calls.
                TextFacade._write_content(handle, options.content, fmt)

        if not options.context_menu:
            _NoContextMenu(handle)
        if options.fit == "content":
            _ContentFit(handle)
        return handle

    # -- content --------------------------------------------------------

    @staticmethod
    def set_content(
        handle: QWidget, content: object, *, fmt: str | None = None
    ) -> None:
        """Replace the content, in ``fmt`` or in the format the handle was built with.

        Document surfaces exchange ``markdown``/``html``/``blocks`` freely —
        they are one engine and one mode, and each spelling says exactly how
        the content is to be read. A plain or code surface only accepts
        verbatim text, and the rich surface only HTML/plain: anything else is
        a rejected conversion (``ValueError``), never a silent reinterpretation.
        """
        text = _as_text(handle)
        target = str(fmt or _created_format(handle))
        surface = str(handle.property(_SURFACE_PROPERTY) or "text")
        TextFacade._require_conversion(_created_format(handle), surface, target)
        if surface == "rich":
            body = _plain_to_html(str(content)) if target == "plain" else str(content)
            text.set_html(body)
        else:
            TextFacade._write_content(text, content, target)
        if target in _DOCUMENT_FORMATS:
            handle.setProperty(_FORMAT_PROPERTY, target)
        fit = _attached(handle, _ContentFit)
        if isinstance(fit, _ContentFit):
            fit.schedule()

    @staticmethod
    def _require_conversion(created: str, surface: str, target: str) -> None:
        if target not in _FORMATS:
            raise ValueError(
                f"unknown content format {target!r}; expected one of {sorted(_FORMATS)}"
            )
        if surface == "rich":
            if target not in ("plain", "html"):
                raise ValueError(
                    f'this surface renders a rich body; format={target!r} is not '
                    'a conversion it performs'
                )
            return
        if created in _DOCUMENT_FORMATS:
            if target not in _DOCUMENT_FORMATS:
                raise ValueError(
                    f'this surface renders a document; format={target!r} would '
                    "reinterpret parsed content as verbatim text"
                )
            return
        if target != created and not (created == "code" and target == "plain"):
            raise ValueError(
                f'this surface is mode="{created}" (fixed at construction); '
                f"format={target!r} is not a conversion it performs"
            )

    @staticmethod
    def _write_content(handle: Text, content: object, fmt: str) -> None:
        if fmt == "markdown":
            handle.set_markdown(str(content))
        elif fmt == "html":
            handle.set_html(str(content))
        elif fmt == "blocks":
            handle.set_blocks(content)
        else:  # plain / code: verbatim text on both surfaces
            handle.setText(str(content))

    # -- typography -----------------------------------------------------

    @staticmethod
    def set_typography(
        handle: QWidget,
        *,
        size: TextSize | None = None,
        variant: str | None = None,
        family: str | None = None,
    ) -> None:
        """Change size / variant / family after construction (``None`` = leave).

        A rich surface owns one resolved font, so the change re-resolves it
        there; every other surface writes the documented ``Text`` setter and
        lets ``Text._apply_style`` resolve through ``ui_font``.
        """
        text = _as_text(handle)
        rich = _attached(handle, _RichTypography)
        if isinstance(rich, _RichTypography):
            rich.update(size=size, variant=variant, family=family)
            return
        if size is not None:
            text.setPixelSize(_design_pixels(size))
        if variant is not None:
            text.setVariant(variant)
        if family is not None:
            text.setFamily(family)

    # -- selection / copy -----------------------------------------------

    @staticmethod
    def selected(handle: QWidget, *, as_source: bool = False) -> str:
        """The selected visible text — or its source markdown in document mode."""
        return _as_text(handle).selected(as_source=as_source)

    @staticmethod
    def copy(handle: QWidget) -> bool:
        """Copy the selection to the clipboard and end the selection gesture."""
        return _as_text(handle).copy()


__all__ = [
    "ContentFormat",
    "Fit",
    "Surface",
    "TextFacade",
    "TextOptions",
    "TextSize",
]
