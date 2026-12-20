"""Buttons gallery page — full Button feature showcase."""

from __future__ import annotations

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QHBoxLayout, QWidget

from sli_ui_toolkit.i18n import get_current_language, tr, translatable_callback

# ButtonCapability is intentionally internal — no public export exists.
from sli_ui_toolkit.ui.widgets.buttons.capabilities import ButtonCapability
from sli_ui_toolkit.widgets import (
    Button,
    ButtonFamily,
    ButtonGroup,
    ButtonRow,
    InstancesCounterButton,
    Layer,
    default_layers,
    entries_from_labeled_data,
    popup_context_menu_for_anchor,
    read_widget_style,
)

from demo.components import ButtonPlaygroundCard, GalleryPage
from demo.typography import BODY, CAPTION, DESCRIPTION, SECTION


class WheelCounterCapability(ButtonCapability):
    """Recipe: a wheel-driven value counter, built purely on the public
    ButtonCapability API. The toolkit no longer ships this as a built-in
    Button feature (no more ``scrollable=``/``valueChanged``) — apps that
    want it define their own capability like this one and attach it with
    ``button.attach_capability(...)``.
    """

    def __init__(self, min_value: int, max_value: int, start: int = 0, on_change=None):
        super().__init__()
        self.min_value = min_value
        self.max_value = max_value
        self.value = max(min_value, start)
        self._on_change = on_change
        self._button = None

    def attach(self, button, region_id=None):
        super().attach(button, region_id=region_id)
        self._button = button

    def detach(self, button):
        self._button = None

    def handle_wheel_event(self, event) -> bool:
        delta = event.angleDelta().y()
        if delta == 0:
            return False
        step = 1 if delta > 0 else -1
        new_value = max(self.min_value, min(self.max_value, self.value + step))
        if new_value != self.value:
            self.value = new_value
            if self._on_change is not None:
                self._on_change(new_value)
            if self._button is not None:
                self._button.update()
        event.accept()
        return True


class ValueBelowIconLayer(Layer):
    """Recipe: draws ``capability.value`` under the icon. Value-under-icon
    rendering used to be a built-in Button feature; now it's just a custom
    Layer passed via ``Button(layers=[...])``.
    """

    def __init__(self, capability: WheelCounterCapability):
        self._capability = capability

    def draw(self, ctx, tm) -> None:
        rect = ctx.effective_rect.toAlignedRect()
        style = read_widget_style(ctx.widget)
        font = QFont()
        font.setPixelSize(9)
        font.setBold(True)
        ctx.painter.setFont(font)
        ctx.painter.setPen(style.foreground_color or QColor(tm.get_color("dialog.text")))
        value_h = 12
        value_y = rect.y() + rect.height() - value_h - 1
        ctx.painter.drawText(
            QRect(rect.x(), value_y, rect.width(), value_h),
            Qt.AlignmentFlag.AlignCenter,
            str(self._capability.value),
        )


MENU_LONG = [
    ("buttons.menu.save", "save"),
    ("buttons.menu.export", "export"),
    ("buttons.menu.long", "long"),
]


def _row(*widgets) -> QWidget:
    holder = QWidget()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(10)
    for w in widgets:
        layout.addWidget(w)
    layout.addStretch()
    return holder


class ButtonsPage(GalleryPage):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            title="Buttons",
            subtitle="Composable Button widget: variants, modes, badges, menus and customization.",
            title_key="page.buttons.title",
            subtitle_key="page.buttons.subtitle",
            source_file=__file__,
            parent=parent,
        )

        self.add_card(
            title="Interactive Playground",
            widget=ButtonPlaygroundCard(),
            description="Change properties live and watch the button update.",
            source_file=__file__,
            title_key="buttons.playground.card",
            description_key="buttons.playground.desc",
        )

        self.add_section("Variants", title_key="buttons.section.variants")
        default_variant_btn = Button(text="Default", text_key="buttons.btn.default", variant="default")
        default_variant_btn.setForegroundColor(QColor("#7f7f7f"))
        self.add_card(
            "Default / Surface / Ghost",
            _row(
                default_variant_btn,
                Button(text="Surface", text_key="buttons.btn.surface", variant="surface"),
                Button(text="Ghost", text_key="buttons.btn.ghost", variant="ghost"),
            ),
            title_key="buttons.variants.title",
            description="Three variant tokens. Use ghost/surface for secondary actions.",
            description_key="buttons.variants.desc",
        )

        self.add_section("Modes", title_key="buttons.section.modes")
        toggle_btn = Button(text="Toggle Off", toggle=True)

        def _toggle_label(lang: str) -> None:
            key = "buttons.toggle.on" if toggle_btn.isChecked() else "buttons.toggle.off"
            toggle_btn.setText(tr(key, lang))

        toggle_btn.toggled.connect(lambda *_: _toggle_label(get_current_language()))
        translatable_callback(toggle_btn, _toggle_label)
        self.add_card(
            "Toggle", toggle_btn, "A two-state toggle button.",
            title_key="buttons.toggle.title", description_key="buttons.toggle.desc",
        )

        wheel_counter = WheelCounterCapability(min_value=0, max_value=10, start=3)
        scroll_btn = Button(
            icon="line_weight",
            variant="default",
            layers=[*default_layers(), ValueBelowIconLayer(wheel_counter)],
        )
        scroll_btn.attach_capability(wheel_counter)
        self.add_card(
            "Wheel counter (app-level recipe)",
            scroll_btn,
            "The toolkit no longer ships a built-in scroll counter. This "
            "recipe layers WheelCounterCapability and ValueBelowIconLayer on "
            "top of the public capability/layer API (see this page's source).",
            title_key="buttons.wheel.title",
            description_key="buttons.wheel.desc",
        )

        lp_btn = Button(
            text="Hold me…", text_key="buttons.longpress.hold", long_press=True, long_press_ms=600,
            background_color=QColor("#D93025"),
        )
        lp_btn.longPressed.connect(lambda: lp_btn.setText(tr("buttons.longpress.done", get_current_language())))
        self.add_card(
            "Long Press", lp_btn, "Hold the button for 600 ms.",
            title_key="buttons.longpress.title", description_key="buttons.longpress.desc",
        )

        wide_menu = Button(text="Actions", text_key="buttons.menu.actions", variant="surface")
        wide_menu.clicked.connect(
            lambda *, _button=wide_menu: popup_context_menu_for_anchor(
                _button.window(),
                _button,
                entries_from_labeled_data(
                    [(tr(k, get_current_language()), v) for k, v in MENU_LONG],
                    checkable=False,
                ),
            )
        )
        self.add_card(
            "Button menu",
            wide_menu,
            "Click opens a ContextMenu; width follows the longest item.",
            title_key="buttons.menu.title", description_key="buttons.menu.desc",
        )

        self.add_section("Badges", title_key="buttons.section.badges")
        b2 = Button(text="Updates", text_key="buttons.badge.bordered.label", variant="surface")
        b2.setBadge(12)
        b2.setBadgeStyle(filled=False, bordered=True)
        self.add_card("Badge: bordered, transparent", b2, title_key="buttons.badge.bordered.title")

        b3 = Button(text="Custom fill", text_key="buttons.badge.custom.label", variant="surface")
        b3.setBadge(99)
        b3.setBadgeStyle(
            filled=True, bordered=True,
            background_color=QColor("#D93025"),
            border_color=QColor("#8C1D18"),
            text_color=QColor("#ffffff"),
        )
        self.add_card("Badge: custom fill + border + text", b3, title_key="buttons.badge.custom.title")

        self.add_section("Layout & decoration", title_key="buttons.section.layout")
        footer_btn = Button(text="Footer", text_key="buttons.footer.label", variant="surface")
        footer_btn.set_footer_mode(True)
        self.add_card(
            "Footer mode",
            footer_btn,
            "Renders a footer band inside the button.",
            title_key="buttons.footer.title", description_key="buttons.footer.desc",
        )

        custom_bg_btn = Button(text="Custom", text_key="buttons.custom.label", variant="default",
                               background_color=QColor(76, 175, 80, 160))
        custom_bg_btn.setForegroundColor(QColor("#7f7f7f"))
        self.add_card(
            "Custom background + alpha",
            custom_bg_btn,
            "Custom background via background_color; alpha is preserved.",
            title_key="buttons.custom.title", description_key="buttons.custom.desc",
        )

        group_btns = [
            Button(text=x, text_key=k)
            for x, k in (
                ("Compact", "buttons.group.compact"),
                ("Cozy", "buttons.group.cozy"),
                ("Spacious", "buttons.group.spacious"),
            )
        ]
        bg = ButtonGroup(group_btns, label="View Mode")
        self.add_card("ButtonGroup (radio-style)", bg, title_key="buttons.group.title")

        rows_btn = Button(
            rows=[
                ButtonRow(text="Title", text_key="buttons.rows.row1", size=BODY, weight="bold"),
                ButtonRow(text="subtitle", text_key="buttons.rows.row2", size=CAPTION),
            ],
            size=(160, 44),
            variant="surface",
        )
        self.add_card(
            "Multi-row text via `rows=`",
            rows_btn,
            "ButtonRow supports rows with different sizes, weights and alignment.",
            title_key="buttons.rows.title", description_key="buttons.rows.desc",
        )

        html_btn = Button(
            rows=[ButtonRow(text="Title", text_key="buttons.rows.row1", html=tr("buttons.html.markup", get_current_language()))],
            size=(200, 44),
            variant="surface",
        )
        self.add_card(
            "ButtonRow(html=...)",
            html_btn,
            "Inline markup via html= (the fallback text is kept).",
            title_key="buttons.html.title", description_key="buttons.html.desc",
        )

        self._family = ButtonFamily()
        family = self._family
        family.setSharedHover(True)
        family_buttons = [
            Button(text="One", text_key="buttons.family.one", variant="surface", size=(72, 36)),
            Button(text="Two", text_key="buttons.family.two", variant="surface", size=(72, 36)),
            Button(text="Three", text_key="buttons.family.three", variant="surface", size=(72, 36)),
        ]
        for member in family_buttons:
            family.addButton(member)
        self.add_card(
            "ButtonFamily (shared hover)",
            _row(*family_buttons),
            "One shared hover effect across a group of buttons via ButtonFamily.",
            title_key="buttons.family.title", description_key="buttons.family.desc",
        )

        counter = InstancesCounterButton()
        counter.set_count(3)
        counter.set_can_remove(True)
        self.add_card(
            "Button regions: add/remove split",
            counter,
            "One Button capsule with two regions, a divider and a shared painter/ripple.",
            title_key="buttons.regions.title", description_key="buttons.regions.desc",
        )

        self.add_stretch()
