"""Basic Inputs page — line edits, spinboxes, sliders, checkboxes, switches, radios."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHBoxLayout, QWidget

from sli_ui_toolkit.i18n import get_current_language, tr
from sli_ui_toolkit.widgets import (
    CheckBox,
    ComboBox,
    CustomLineEdit,
    DoubleSpinBox,
    Text,
    RadioButton,
    RadioButtonGroup,
    Slider,
    SpinBox,
    Stepper,
    Switch,
    TimeLineEdit,
)

from demo.components import GalleryPage
from demo.typography import BODY, CAPTION, DESCRIPTION

_UNDERLINE_GRAY = QColor("#808080")
_FOCUSED_UNDERLINE_ACCENT = QColor("#0078D4")


def _row(*widgets) -> QWidget:
    holder = QWidget()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(12)
    for w in widgets:
        layout.addWidget(w)
    layout.addStretch()
    return holder


class InputsPage(GalleryPage):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            title="Basic Inputs",
            subtitle="Line edits, spinboxes, sliders, checkboxes, switches and radio buttons.",
            title_key="page.inputs.title",
            subtitle_key="page.inputs.subtitle",
            source_file=__file__,
            parent=parent,
        )

        self.add_section("Text & time", title_key="inputs.section.text")
        le = CustomLineEdit(
            underline_color=_UNDERLINE_GRAY,
            focused_underline_color=_FOCUSED_UNDERLINE_ACCENT,
        )
        le.setPlaceholderText(tr("inputs.placeholder", get_current_language()))
        self.add_card("CustomLineEdit", le, title_key="inputs.customlineedit")

        left = CustomLineEdit(
            alignment="left",
            underline_color=_UNDERLINE_GRAY,
            focused_underline_color=_FOCUSED_UNDERLINE_ACCENT,
        )
        left.setText(tr("inputs.left", get_current_language()))
        center = CustomLineEdit(
            alignment="center",
            underline_color=_UNDERLINE_GRAY,
            focused_underline_color=_FOCUSED_UNDERLINE_ACCENT,
        )
        center.setText(tr("inputs.center", get_current_language()))
        right = CustomLineEdit(
            alignment="right",
            underline_color=_UNDERLINE_GRAY,
            focused_underline_color=_FOCUSED_UNDERLINE_ACCENT,
        )
        right.setText(tr("inputs.right", get_current_language()))
        self.add_card("CustomLineEdit alignment", _row(left, center, right), title_key="inputs.alignment")

        tle = TimeLineEdit(
            alignment="center",
            underline_color=_UNDERLINE_GRAY,
            focused_underline_color=_FOCUSED_UNDERLINE_ACCENT,
        )
        self.add_card("TimeLineEdit", tle, "A time input field.", title_key="inputs.timelineedit", description_key="inputs.time.desc")

        self.add_section("Numeric", title_key="inputs.section.numeric")
        s1 = SpinBox(
            default_value=42,
            underline_color=_UNDERLINE_GRAY,
            focused_underline_color=_FOCUSED_UNDERLINE_ACCENT,
        )
        s1.setRange(0, 100)
        self.add_card("SpinBox", s1, title_key="inputs.spinbox")

        sl = Slider(Qt.Orientation.Horizontal)
        sl.setRange(0, 100)
        sl.setValue(40)
        self.add_card("Slider", sl, title_key="inputs.slider")

        dbl = DoubleSpinBox(default_value=3.5, decimals=2, single_step=0.25)
        dbl.setRange(0.0, 10.0)
        self.add_card("DoubleSpinBox", dbl, title_key="inputs.doublespinbox")

        stepper = Stepper(default_value=4, step=2)
        self.add_card("Stepper", stepper, title_key="inputs.stepper")

        fitted = ComboBox(fit_width=True)
        fitted.addItems(["Short", "A much longer option that sizes the combo", "Mid"])
        self.add_card("ComboBox(fit_width=True)", fitted, "Width follows the longest item.", title_key="inputs.fitted", description_key="inputs.combo.desc")

        self.add_section("Booleans", title_key="inputs.section.booleans")
        self.add_card("CheckBox", CheckBox(tr("inputs.enabled", get_current_language())), title_key="inputs.checkbox")

        sw = Switch()
        sw.setChecked(True)
        self.add_card("Switch", _row(Text(text="On:", text_key="inputs.on", pixel_size=CAPTION, mode="plain"), sw), title_key="inputs.switch")

        radios = QWidget()
        radio_layout = QHBoxLayout(radios)
        radio_layout.setContentsMargins(0, 0, 0, 0)
        radio_layout.setSpacing(12)
        self._radio_group = RadioButtonGroup()
        for i, (name, key) in enumerate((
            ("Option A", "inputs.option_a"),
            ("Option B", "inputs.option_b"),
            ("Option C", "inputs.option_c"),
        )):
            rb = RadioButton(name)
            rb.setTextKey(key)
            if i == 0:
                rb.setChecked(True)
            self._radio_group.addButton(rb)
            radio_layout.addWidget(rb)
        self.add_card("RadioButton group", radios, title_key="inputs.radios")

        self.add_stretch()
