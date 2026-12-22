from __future__ import annotations
from sli_ui_toolkit.ui.inspector.spec import InspectSpec, SpecField  # noqa: E402

from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar

import shiboken6 as sip

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QFontMetrics,
    QGuiApplication,
    QKeyEvent,
    QKeySequence,
    QPainter,
)
from PySide6.QtWidgets import QLabel, QSizePolicy

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.i18n import get_current_language, translator_for
from sli_ui_toolkit.ui.managers.ui_font import apply_text_color, ui_font
from sli_ui_toolkit.ui.managers.ui_metrics import AXIS_FONT, AXIS_SCALE, connect_ui_metrics
from sli_ui_toolkit.ui.widgets.atomic.label_context_menu import (
    open_label_context_menu,
)
from sli_ui_toolkit.ui.widgets.helpers.marquee_text import (
    draw_marquee_text,
    ensure_marquee_driver,
    text_overflows,
)
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import (
    TokenOverrideMixin,
    resolve_optional_token,
)

from sli_ui_toolkit.ui.widgets.text.elide import elide_to_width

# The variant spec and its preset table live in ``text/variants.py`` now: the
# surviving widget must not depend on the class being retired. These names are
# back-compat aliases of that single definition/table, kept until ``Label`` and
# its public exports are deleted.
from sli_ui_toolkit.ui.widgets.text.variants import (
    TEXT_VARIANTS as LABEL_VARIANTS,
    TextVariantSpec as LabelVariantSpec,
    get_text_variant,
    register_text_variant,
)

if TYPE_CHECKING:
    from sli_ui_toolkit.ui.widget_descriptor import WidgetDescriptor


@dataclass
class LabelConfig:
    text: str = ""
    variant: str = "body"
    family: str | None = None
    pixel_size: int | None = None
    bold: bool | None = None
    italic: bool | None = None
    underline: bool | None = None
    strike_out: bool | None = None
    color: QColor | None = None
    color_token: str | None = None
    alignment: Qt.AlignmentFlag = (
        Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
    )
    elide: bool | None = None
    marquee: bool | None = None
    minimum_width: int | None = None
    expanding: bool | None = None
    word_wrap: bool | None = None
    selectable: bool = False
    text_key: str | None = None


def register_label_variant(spec: LabelVariantSpec) -> None:
    register_text_variant(spec)


def get_label_variant(name: str | None) -> LabelVariantSpec:
    return get_text_variant(name)


class Label(QLabel, TokenOverrideMixin):
    """Unified themed text label.

    Use direct keyword arguments for one-off typography and behavior, or
    ``variant`` when a registered shared preset is useful.
    """

    inspect_spec: ClassVar[InspectSpec]
    widget_descriptor: ClassVar["WidgetDescriptor"]

    def __init__(
        self,
        text: str = "",
        parent=None,
        *,
        variant: str = "body",
        family: str | None = None,
        pixel_size: int | None = None,
        bold: bool | None = None,
        italic: bool | None = None,
        underline: bool | None = None,
        strike_out: bool | None = None,
        color: QColor | None = None,
        color_token: str | None = None,
        alignment: Qt.AlignmentFlag = (
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        ),
        elide: bool | None = None,
        marquee: bool | None = None,
        minimum_width: int | None = None,
        expanding: bool | None = None,
        word_wrap: bool | None = None,
        selectable: bool = False,
        config: LabelConfig | None = None,
        # Appended AFTER ``config`` so an existing positional ``config=`` call
        # site keeps its slot (new params are append-only).
        text_key: str | None = None,
    ):
        if config is not None:
            text = config.text
            variant = config.variant
            family = config.family
            pixel_size = config.pixel_size
            bold = config.bold
            italic = config.italic
            underline = config.underline
            strike_out = config.strike_out
            color = config.color
            color_token = config.color_token
            alignment = config.alignment
            elide = config.elide
            marquee = config.marquee
            minimum_width = config.minimum_width
            expanding = config.expanding
            word_wrap = config.word_wrap
            selectable = config.selectable
            text_key = config.text_key

        super().__init__(parent)
        self.theme_manager = ThemeManager.get_instance()
        self._variant_name = variant
        self._family_override = family
        self._pixel_size_override = pixel_size
        self._bold_override = bold
        self._italic_override = italic
        self._underline_override = underline
        self._strike_out_override = strike_out
        self._color_override = QColor(color) if color is not None else None
        self._color_token_override = color_token
        self._elide_override = elide
        self._marquee_enabled = bool(marquee) if marquee is not None else False
        self._minimum_width_override = minimum_width
        self._expanding_override = expanding
        self._word_wrap_override = word_wrap
        self._original_text = text
        self._preferred_width_cache: int | None = None
        self._text_key: str | None = None

        self.setAlignment(alignment)
        self.setWordWrap(bool(word_wrap) if word_wrap is not None else False)
        if selectable:
            self.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
                | Qt.TextInteractionFlag.TextSelectableByKeyboard
            )
        QLabel.setText(self, text)
        self._applying_style = False
        # The manager outlives every Label; a bound-method connection keeps this
        # Python wrapper alive after Qt deletes the C++ widget, so a later theme
        # flip called _on_theme_changed on a dead object and raised
        # "Internal C++ object (Label) already deleted" inside the Qt event loop
        # (pytest-qt turns that into a setup/call error for the NEXT test).
        self._theme_signal = self.theme_manager.theme_changed
        self._theme_signal.connect(self._on_theme_changed)
        self.destroyed.connect(self._disconnect_theme)
        # One subscription for both metrics sources. A live UI-scale change
        # does NOT fire ApplicationFontChange (the app font itself never
        # changes — only the UiScale factor does), and a font landing after
        # construction must re-resolve the label's own font too; the bus
        # wires both and clears the width cache on either.
        connect_ui_metrics(
            self, self._on_scale_changed, axes=frozenset({AXIS_FONT, AXIS_SCALE})
        )
        self._apply_style()
        if text_key is not None:
            self.setTextKey(text_key)

    def _on_scale_changed(self, *_args: object) -> None:
        self._preferred_width_cache = None
        self._apply_style()

    def variant(self) -> str:
        return self._variant_name

    def setVariant(self, variant: str) -> None:
        self._variant_name = str(variant or "body")
        self._preferred_width_cache = None
        self._apply_style()

    def setTextColor(self, color: QColor | None) -> None:
        self._color_override = QColor(color) if color is not None else None
        self._apply_style()

    def setColorToken(self, token: str | None) -> None:
        self._color_token_override = token
        self._apply_style()

    def setPixelSize(self, size: int | None) -> None:
        self._pixel_size_override = max(1, int(size)) if size is not None else None
        self._preferred_width_cache = None
        self._apply_style()

    def setFamily(self, family: str | None) -> None:
        self._family_override = family
        self._preferred_width_cache = None
        self._apply_style()

    def setBold(self, enabled: bool | None) -> None:
        self._bold_override = enabled
        self._preferred_width_cache = None
        self._apply_style()

    def setItalic(self, enabled: bool | None) -> None:
        self._italic_override = enabled
        self._preferred_width_cache = None
        self._apply_style()

    def setUnderline(self, enabled: bool | None) -> None:
        self._underline_override = enabled
        self._preferred_width_cache = None
        self._apply_style()

    def setStrikeOut(self, enabled: bool | None) -> None:
        self._strike_out_override = enabled
        self._preferred_width_cache = None
        self._apply_style()

    def setSelectable(self, enabled: bool) -> None:
        flags = Qt.TextInteractionFlag.NoTextInteraction
        if enabled:
            flags = (
                Qt.TextInteractionFlag.TextSelectableByMouse
                | Qt.TextInteractionFlag.TextSelectableByKeyboard
            )
        self.setTextInteractionFlags(flags)

    def setMinimumWidth(self, width: int) -> None:
        self._minimum_width_override = max(0, int(width))
        super().setMinimumWidth(width)
        self._preferred_width_cache = None
        self.updateGeometry()

    def setMarquee(self, enabled: bool) -> None:
        self._marquee_enabled = bool(enabled)
        if self._marquee_enabled:
            ensure_marquee_driver(self)
        else:
            driver = getattr(self, "_marquee_driver", None)
            if driver is not None:
                driver.set_active(False)
        self._update_elided_text()
        self.update()

    def marquee(self) -> bool:
        return bool(getattr(self, "_marquee_enabled", False))

    def setText(self, text: str) -> None:
        self._original_text = text
        self._preferred_width_cache = None
        super().setText(text)
        self._update_elided_text()
        self.updateGeometry()

    def get_original_text(self) -> str:
        return self._original_text

    # -------- public API: declarative translation key --------

    def setTextKey(self, key: str | None) -> None:
        """Attach (or clear) a translation key; the key wins over the literal."""
        self._text_key = key
        if key is not None:
            self.retranslate(get_current_language())

    def set_translator(self, tr_func, *, defer_when_hidden: bool = False) -> None:
        """Duck-typed protocol hook used by ``bind_translator``/``install_translator``."""
        self._sli_translator = tr_func
        self._sli_defer_when_hidden = defer_when_hidden

    def retranslate(self, lang: str) -> None:
        """Re-resolve ``text_key`` through ``translator_for(self)`` at *lang*."""
        if self._text_key is None:
            return
        self.setText(translator_for(self)(self._text_key, lang))

    def invalidate_size_cache(self) -> None:
        self._preferred_width_cache = None
        self.updateGeometry()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_elided_text()

    def hideEvent(self, event) -> None:  # noqa: N802
        driver = getattr(self, "_marquee_driver", None)
        if driver is not None:
            driver.set_active(False)
        super().hideEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self._marquee_enabled:
            super().paintEvent(event)
            return
        text = self._original_text or ""
        rect = self.contentsRect()
        fm = QFontMetrics(self.font())
        if not text_overflows(fm, text, rect.width()):
            driver = getattr(self, "_marquee_driver", None)
            if driver is not None:
                driver.set_active(False)
            super().paintEvent(event)
            return

        driver = ensure_marquee_driver(self)
        driver.set_active(True)
        # Keep full text in the QLabel buffer so style metrics stay honest,
        # but paint the marquee ourselves.
        if self.text() != text:
            QLabel.setText(self, text)
        painter = QPainter(self)
        # Let the style draw the chrome/background first.
        from PySide6.QtWidgets import QStyle, QStyleOption

        opt = QStyleOption()
        opt.initFrom(self)
        self.style().drawPrimitive(
            QStyle.PrimitiveElement.PE_Widget, opt, painter, self
        )
        painter.setFont(self.font())
        painter.setPen(self.palette().color(self.foregroundRole()))
        draw_marquee_text(painter, rect, text, driver.phase)
        painter.end()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        et = event.type()
        if et == QEvent.Type.ApplicationFontChange:
            self._preferred_width_cache = None
            self._apply_style()
            return
        # Reparent / style polish can wipe WA_SetPalette text colors.
        if et in (QEvent.Type.ParentChange, QEvent.Type.StyleChange):
            self._apply_style()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        # The standard copy rule (see Text.copy_selection): copy ends the
        # selection gesture, so the highlight does not linger on the label.
        if (
            event.matches(QKeySequence.StandardKey.Copy)
            and self.hasSelectedText()
        ):
            QGuiApplication.clipboard().setText(self.selectedText())
            self.setSelection(0, 0)
            event.accept()
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802
        flags = self.textInteractionFlags()
        interactive = flags & (
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
            | Qt.TextInteractionFlag.TextEditable
        )
        if interactive and self.text():
            open_label_context_menu(self, event.globalPos())
            event.accept()
            return
        # Non-selectable labels keep Qt's behavior (no menu).
        super().contextMenuEvent(event)

    def sizeHint(self):
        hint = super().sizeHint()
        if self._uses_elide():
            minimum_width = self._minimum_width()
            if self._preferred_width_cache is None:
                metrics = QFontMetrics(self.font())
                self._preferred_width_cache = (
                    metrics.horizontalAdvance(self._original_text) + 10
                )
            hint.setWidth(max(self._preferred_width_cache, minimum_width))
        return hint

    def minimumSizeHint(self):
        hint = super().minimumSizeHint()
        minimum_width = self._minimum_width()
        if minimum_width > 0:
            hint.setWidth(minimum_width)
        return hint

    def _disconnect_theme(self, *_args: object) -> None:
        try:
            self._theme_signal.disconnect(self._on_theme_changed)
        except (RuntimeError, TypeError):
            pass

    def _on_theme_changed(self) -> None:
        """Theme flip: recolor only — skip font/geometry rebuild.

        Full ``_apply_style`` on every Label was a major theme-switch cost
        (hundreds of setFont/updateGeometry calls). Font tokens do not change
        with light/dark; colors do.
        """
        if not sip.isValid(self):  # type: ignore[attr-defined]  # stubs gap: shiboken6.isValid
            self._disconnect_theme()
            return
        if self._applying_style:
            return
        self._applying_style = True
        try:
            spec = get_label_variant(self._variant_name)
            apply_text_color(self, self._resolve_color(spec))
            self.update()
        finally:
            self._applying_style = False

    def _apply_style(self) -> None:
        if self._applying_style:
            return
        self._applying_style = True
        try:
            spec = get_label_variant(self._variant_name)
            font = ui_font(
                family=self._family_override,
                pixel_size=(
                    self._pixel_size_override
                    if self._pixel_size_override is not None
                    else spec.pixel_size
                ),
                bold=(
                    spec.bold
                    if self._bold_override is None
                    else bool(self._bold_override)
                ),
                italic=bool(self._italic_override),
                underline=bool(self._underline_override),
                strike_out=bool(self._strike_out_override),
            )
            # Color via palette — never setStyleSheet("color:…") (Qt then ignores setFont).
            apply_text_color(self, self._resolve_color(spec))
            self.setFont(font)

            if self._expanding():
                policy = QSizePolicy(
                    QSizePolicy.Policy.Expanding, self._vertical_policy()
                )
            else:
                policy = QSizePolicy(
                    QSizePolicy.Policy.Preferred, self._vertical_policy()
                )
            # setSizePolicy replaces the whole policy: re-raise the
            # heightForWidth flag setWordWrap() maintains, or layouts never
            # query heightForWidth and wrapped labels keep a stale tall hint.
            policy.setHeightForWidth(self.wordWrap())
            self.setSizePolicy(policy)

            minimum_width = self._minimum_width()
            if minimum_width > 0:
                QLabel.setMinimumWidth(self, minimum_width)

            self._update_elided_text()
            self.updateGeometry()
            self.update()
        finally:
            self._applying_style = False

    def _on_token_overrides_changed(self) -> None:
        self._apply_style()

    def _resolve_color(self, spec: LabelVariantSpec) -> QColor | None:
        if self._color_override is not None:
            return QColor(self._color_override)

        token = self._color_token_override or spec.color_token
        color = resolve_optional_token(self, token)
        if color is not None:
            return color

        return resolve_optional_token(self, "WindowText")

    def setWordWrap(self, on: bool) -> None:
        super().setWordWrap(bool(on))
        # Keep the vertical policy in sync: a wrapped label must let the
        # layout use heightForWidth (Preferred), a single-line one keeps
        # the exact sizeHint height (Fixed).
        policy = self.sizePolicy()
        policy.setVerticalPolicy(self._vertical_policy())
        self.setSizePolicy(policy)
        self.updateGeometry()

    def _vertical_policy(self) -> QSizePolicy.Policy:
        if self.wordWrap():
            return QSizePolicy.Policy.Preferred
        return QSizePolicy.Policy.Fixed

    def _minimum_width(self) -> int:
        if self._minimum_width_override is not None:
            return max(0, int(self._minimum_width_override))
        return max(0, get_label_variant(self._variant_name).minimum_width)

    def _expanding(self) -> bool:
        if self._expanding_override is not None:
            return bool(self._expanding_override)
        return get_label_variant(self._variant_name).expanding

    def _uses_elide(self) -> bool:
        if self._elide_override is not None:
            return bool(self._elide_override)
        return get_label_variant(self._variant_name).elide

    def _update_elided_text(self) -> None:
        # Marquee owns overflow presentation — never elide while it is on.
        if self._marquee_enabled:
            if self.text() != self._original_text:
                super().setText(self._original_text)
            return

        if not self._uses_elide() or not self._original_text:
            if self.text() != self._original_text:
                super().setText(self._original_text)
            return

        available_width = self.width() - 10
        if available_width <= 0:
            return

        # Same helper as Text and the combobox painters: the painted string and
        # the "was it cut" verdict cannot come from different measurements.
        display_text, _elided = elide_to_width(
            self._original_text,
            self.font(),
            available_width,
            Qt.TextElideMode.ElideRight,
        )
        if self.text() != display_text:
            super().setText(display_text)

Label.inspect_spec = InspectSpec(
    family="Label",
    state=(
        SpecField("text", "get_original_text"),
        SpecField("variant", "variant"),
        SpecField("marquee", "marquee"),
    ),
    token_family=("dialog.text",),
    docs='docs/user/LABELS_API.md',
)

from sli_ui_toolkit.ui.widget_descriptor import InspectSection, WidgetDescriptor
Label.widget_descriptor = WidgetDescriptor(
    family=Label.inspect_spec.family,
    inspect=InspectSection(
        config=getattr(Label.inspect_spec, 'config', ()),
        state=Label.inspect_spec.state,
        token_family=getattr(Label.inspect_spec, 'token_family', ()),
        regions=getattr(Label.inspect_spec, 'regions', False),
        layers=getattr(Label.inspect_spec, 'layers', False),
        docs=getattr(Label.inspect_spec, 'docs', ''),
    ),
)