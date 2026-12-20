"""Interactive Button playground — preview + library controls in a single card."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QVBoxLayout,
    QWidget,
)

from sli_ui_toolkit.widgets import (
    Button,
    entries_from_labeled_data,
    popup_context_menu_for_anchor,
    CheckBox,
    CustomGroupWidget,
    Text,
    RadioButton,
    RadioButtonGroup,
    Slider,
    SpinBox,
)

from sli_ui_toolkit.i18n import get_current_language, tr, translatable_callback

from demo.components.color_swatch import ColorSwatch
from demo.typography import CAPTION, DESCRIPTION


MENU_ITEMS = [
    ("playground.option_a", "a"),
    ("playground.option_b", "b"),
    ("playground.option_c", "c"),
]


def _radio_row(
    values: list[str], default: str
) -> tuple[QWidget, RadioButtonGroup, dict[str, RadioButton]]:
    host = QWidget()
    layout = QHBoxLayout(host)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(10)
    group = RadioButtonGroup()
    radios: dict[str, RadioButton] = {}
    radio_keys = {
        "default": "buttons.btn.default",
        "surface": "buttons.btn.surface",
        "ghost": "buttons.btn.ghost",
        "normal": "playground.mode.normal",
        "toggle": "playground.mode.toggle",
        "long press": "playground.mode.long_press",
        "menu": "playground.mode.menu",
        "Option A": "playground.option_a",
        "Option B": "playground.option_b",
        "Long Option C": "playground.option_c",
    }
    for v in values:
        rb = RadioButton(v)
        rb.setTextKey(radio_keys[v])
        if v == default:
            rb.setChecked(True)
        group.addButton(rb)
        layout.addWidget(rb)
        radios[v] = rb
    layout.addStretch()
    return host, group, radios


class ButtonPlaygroundCard(CustomGroupWidget):
    """All Button knobs in a single composable card."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(title_text="Live Button Playground", parent=parent)
        self._title_key = "playground.title"
        translatable_callback(self, self.retranslate)
        self._build()

    def set_translator(self, tr_func, *, defer_when_hidden: bool = False) -> None:
        from sli_ui_toolkit.i18n import translator_for

        self._sli_translator = tr_func
        self._sli_defer_when_hidden = defer_when_hidden

    def retranslate(self, lang: str = "", *args) -> None:
        from sli_ui_toolkit.i18n import get_current_language, translator_for

        if getattr(self, "_title_key", None):
            self.set_title(translator_for(self)(self._title_key, lang or get_current_language()))
        if getattr(self, "_event_key", None):
            self._event_label.setText(
                translator_for(self)(self._event_key, lang or get_current_language())
            )

    def minimumSizeHint(self) -> QSize:
        # The control grid's sizeHint() is its unwrapped width; the rows are
        # free to reflow, so the card must not pin the page to it.
        hint = super().minimumSizeHint()
        return QSize(0, hint.height())

    def _build(self) -> None:
        self._button: Button | None = None
        self._picked_color = QColor("#4CAF50")
        self._picked_color.setAlpha(255)
        self._underline_color = QColor("#808080")
        self._underline_color.setAlpha(255)
        self._control_labels: dict[str, Text] = {}

        preview_holder = QWidget()
        preview_holder.setMinimumHeight(80)
        self._preview_layout = QHBoxLayout(preview_holder)
        self._preview_layout.setContentsMargins(0, 8, 0, 8)
        self._preview_layout.addStretch()
        self._preview_layout.addStretch()
        self.add_widget(preview_holder)

        self._event_label = Text(text="No events yet", pixel_size=CAPTION, mode="plain")
        self.add_widget(self._event_label)

        variant_host, self._variant_group, self._variant_radios = _radio_row(
            ["default", "surface", "ghost"], "default"
        )
        mode_host, self._mode_group, self._mode_radios = _radio_row(
            ["normal", "toggle", "long press", "menu"], "normal"
        )

        self.width_spin = self._spin(1, 200, 132)
        self.height_spin = self._spin(1, 200, 40)
        self.radius_spin = self._spin(0, 24, 4)
        self.icon_size_spin = self._spin(8, 48, 22)
        self.badge_spin = self._spin(0, 999, 0)
        self.underline_thickness_spin = self._spin(1, 3, 1)
        self.enabled_check = self._check(True)
        self.checked_check = self._check(False)
        self.underline_check = self._check(False)
        self.footer_check = self._check(False)
        self.custom_color_check = self._check(False)

        self._color_swatch = ColorSwatch(color=self._picked_color, size=28, alpha=True)
        self._color_swatch.colorChanged.connect(self._on_color_swatch_changed)

        self._underline_color_swatch = ColorSwatch(
            color=self._underline_color, size=28, alpha=True
        )
        self._underline_color_swatch.colorChanged.connect(
            self._on_underline_swatch_changed
        )

        self.alpha_slider = Slider(Qt.Orientation.Horizontal)
        self.alpha_slider.setRange(0, 255)
        self.alpha_slider.setValue(255)

        color_row_host = QWidget()
        color_row = QHBoxLayout(color_row_host)
        color_row.setContentsMargins(0, 0, 0, 0)
        color_row.setSpacing(10)
        color_row.addWidget(Text(text="Fill", text_key="playground.fill", pixel_size=DESCRIPTION, mode="plain"))
        color_row.addWidget(self._color_swatch)
        color_row.addSpacing(16)
        color_row.addWidget(Text(text="Underline", text_key="playground.underline", pixel_size=DESCRIPTION, mode="plain"))
        color_row.addWidget(self._underline_color_swatch)
        color_row.addStretch()

        grid_host = QWidget()
        grid = QGridLayout(grid_host)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        row = 0
        row = self._add_row(grid, row, "Variant", variant_host, "playground.variant")
        row = self._add_row(grid, row, "Mode", mode_host, "playground.mode.label")
        row = self._add_row(
            grid,
            row,
            "Geometry",
            self._inline_controls(
                ("W", self.width_spin),
                ("H", self.height_spin),
                ("R", self.radius_spin),
                ("Icon", self.icon_size_spin),
                ("Badge", self.badge_spin),
                ("Line", self.underline_thickness_spin),
            ),
            "playground.geometry",
        )
        row = self._add_row(
            grid,
            row,
            "State",
            self._inline_controls(
                ("Enabled", self.enabled_check),
                ("Checked", self.checked_check),
                ("Underline", self.underline_check),
                ("Footer", self.footer_check),
                ("Custom bg", self.custom_color_check),
            ),
            "playground.state",
        )
        row = self._add_row(grid, row, "Color", color_row_host, "playground.color")
        row = self._add_row(grid, row, "Alpha", self.alpha_slider, "playground.alpha")
        self.add_widget(grid_host)

        self._sync_radius_limit()
        self._connect()
        self._rebuild()

    # ---------- helpers ----------

    def _spin(self, lo: int, hi: int, val: int) -> SpinBox:
        s = SpinBox(default_value=val, underline_color=QColor("#808080"))
        s.setRange(lo, hi)
        return s

    def _check(self, checked: bool) -> CheckBox:
        c = CheckBox()
        c.setChecked(checked)
        return c

    def _inline_controls(self, *items: tuple[str, QWidget]) -> QWidget:
        host = QWidget()
        layout = QHBoxLayout(host)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        for label, widget in items:
            if isinstance(widget, CheckBox):
                widget.setText(label)
            else:
                label_key = f"playground.{label.lower()}" if label.lower() in {
                    "w", "h", "r", "icon", "badge", "line", "enabled", "checked",
                    "underline", "footer", "custom bg",
                } else None
                label_widget = Text(text=label, text_key=label_key, pixel_size=CAPTION, mode="plain")
                self._control_labels[label] = label_widget
                layout.addWidget(label_widget)
            layout.addWidget(widget)
            layout.addSpacing(4)
        layout.addStretch()
        return host

    def _add_row(self, grid: QGridLayout, row: int, label: str, editor, label_key: str | None = None) -> int:
        grid.addWidget(Text(text=label, text_key=label_key, pixel_size=DESCRIPTION, mode="plain"), row, 0)
        if isinstance(editor, (QHBoxLayout, QVBoxLayout)):
            grid.addLayout(editor, row, 1)
        else:
            grid.addWidget(editor, row, 1)
        return row + 1

    def _selected(self, radios: dict[str, RadioButton]) -> str:
        for name, rb in radios.items():
            if rb.isChecked():
                return name
        return next(iter(radios))

    def _variant(self) -> str:
        return self._selected(self._variant_radios)

    def _mode(self) -> str:
        return self._selected(self._mode_radios)

    def _max_radius(self) -> int:
        return max(0, min(self.width_spin.value(), self.height_spin.value()) // 2)

    def _sync_radius_limit(self) -> None:
        self.radius_spin.setRange(0, self._max_radius())

    def _corner_radius(self) -> int:
        self._sync_radius_limit()
        return self.radius_spin.value()

    def _refresh_swatch(self) -> None:
        self._color_swatch.set_color(QColor(self._picked_color))

    def _refresh_underline_swatch(self) -> None:
        self._underline_color_swatch.set_color(QColor(self._underline_color))

    def _on_color_swatch_changed(self, color: QColor) -> None:
        self._picked_color = QColor(color)
        self.alpha_slider.setValue(color.alpha())
        if not self.custom_color_check.isChecked():
            self.custom_color_check.setChecked(True)
        self._apply()

    def _on_underline_swatch_changed(self, color: QColor) -> None:
        self._underline_color = QColor(color)
        if not self.underline_check.isChecked():
            self.underline_check.setChecked(True)
        self._apply()

    def _connect(self) -> None:
        for radios in (self._variant_radios, self._mode_radios):
            for radio in radios.values():
                radio.toggled.connect(lambda *_: self._rebuild())
        for spin in (self.width_spin, self.height_spin):
            spin.valueChanged.connect(self._on_size_changed)
        for spin in (self.radius_spin, self.icon_size_spin, self.badge_spin,
                     self.underline_thickness_spin):
            spin.valueChanged.connect(self._apply)
        for chk in (self.enabled_check, self.checked_check, self.underline_check,
                    self.footer_check, self.custom_color_check):
            chk.toggled.connect(self._apply)
        self.alpha_slider.valueChanged.connect(self._on_alpha)

    def _on_alpha(self, val: int) -> None:
        self._picked_color.setAlpha(int(val))
        self._refresh_swatch()
        self._apply()

    def _on_size_changed(self, *args) -> None:
        self._sync_radius_limit()
        self._apply()

    def _bg_color(self) -> QColor | None:
        if not self.custom_color_check.isChecked():
            return None
        c = QColor(self._picked_color)
        c.setAlpha(self.alpha_slider.value())
        return c

    def _text(self) -> str:
        return tr("playground.menu" if self._mode() == "menu" else "playground.preview", get_current_language())

    def _rebuild(self, *args) -> None:
        if self._button is not None:
            self._preview_layout.removeWidget(self._button)
            self._button.deleteLater()
            self._button = None

        mode = self._mode()
        kwargs = {
            "icon": "settings",
            "text": self._text(),
            "variant": self._variant(),
            "size": (self.width_spin.value(), self.height_spin.value()),
            "corner_radius": self._corner_radius(),
            "icon_size": self.icon_size_spin.value(),
            "show_underline": self.underline_check.isChecked(),
            "background_color": self._bg_color(),
        }
        if mode == "toggle":
            kwargs["toggle"] = True
        elif mode == "long press":
            kwargs["long_press"] = True
        elif mode == "menu":
            pass

        self._button = Button(**kwargs)
        if mode == "menu":
            self._button.clicked.connect(self._show_playground_menu)
        else:
            self._button.clicked.connect(lambda: self._set_event("clicked"))
        self._button.toggled.connect(lambda checked: self._set_event(f"toggled: {checked}"))
        self._button.longPressed.connect(lambda: self._set_event("long pressed"))
        self._preview_layout.insertWidget(1, self._button, 0, Qt.AlignmentFlag.AlignCenter)
        self._apply()

    def _show_playground_menu(self) -> None:
        button = self._button
        if button is None:
            return
        parent = button.window()
        if parent is None:
            return
        entries = entries_from_labeled_data(
            [(tr(k, get_current_language()), v) for k, v in MENU_ITEMS], checkable=False
        )

        def on_triggered(_action_id: str, data: object) -> None:
            self._set_event(f"menu: {data}")

        popup_context_menu_for_anchor(
            parent,
            button,
            entries,
            on_triggered=on_triggered,
        )

    def _apply(self, *args) -> None:
        if self._button is None:
            return
        self._button.setVariant(self._variant())
        self._button.setFixedSize(self.width_spin.value(), self.height_spin.value())
        self._button.setCornerRadiusPx(self._corner_radius())
        self._button.setIconSizePx(self.icon_size_spin.value())
        badge = self.badge_spin.value()
        self._button.setBadge(badge if badge > 0 else None)
        self._button.setEnabled(self.enabled_check.isChecked())
        self.underline_check.setEnabled(True)
        self._button.setShowUnderline(self.underline_check.isChecked())
        self._button.setUnderlineColor(
            QColor(self._underline_color) if self.underline_check.isChecked() else None
        )
        self._button.setUnderlineThickness(self.underline_thickness_spin.value())
        self._button.set_footer_mode(self.footer_check.isChecked())
        self._button.set_background_color(self._bg_color())

        line_visible = self.underline_check.isChecked()
        self.underline_thickness_spin.setVisible(line_visible)
        line_label = self._control_labels.get("Line")
        if line_label is not None:
            line_label.setVisible(line_visible)

        if self._mode() == "toggle":
            self._button.setChecked(self.checked_check.isChecked(), emit=False)
            self.checked_check.setVisible(True)
        else:
            self.checked_check.setVisible(False)

        self._button.updateGeometry()
        self._button.update()

    def _set_event(self, text: str) -> None:
        self._event_key = {
            "clicked": "playground.clicked",
            "toggled: True": "playground.toggled",
            "toggled: False": "playground.toggled",
            "long pressed": "playground.long_pressed",
        }.get(text)
        if self._event_key:
            self.retranslate()
        else:
            self._event_label.setText(text)
