"""Variant registry — единственный источник истины о вариантах кнопок.

Добавление нового варианта:
    register_variant(VariantSpec(name="warning", token_prefix="button.warning"))

Кастомная background-логика (как у ghost) — через resolve_bg-колбэк.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from PySide6.QtGui import QColor

from sli_ui_toolkit.theme import ThemeManager

from .state import ButtonState, StateSet


BackgroundResolver = Callable[[StateSet, ThemeManager], QColor]


@dataclass(frozen=True)
class VariantSpec:
    name: str
    token_prefix: str
    resolve_bg: BackgroundResolver | None = None


def default_resolve_bg(prefix: str) -> BackgroundResolver:
    """Стандартная resolve-логика: DISABLED → PRESSED → CHECKED(±hover) → HOVERED → normal."""

    def _resolve(states: StateSet, tm: ThemeManager) -> QColor:
        if ButtonState.DISABLED in states:
            disabled = tm.try_get_color(f"{prefix}.background.disabled")
            if disabled is not None:
                return QColor(disabled)
            return QColor(tm.get_color("surface.list"))

        if ButtonState.PRESSED in states:
            return QColor(tm.get_color(f"{prefix}.background.pressed"))

        if ButtonState.CHECKED in states:
            checked_key = f"{prefix}.background.checked"
            if tm.try_get_color(checked_key) is not None:
                if ButtonState.HOVERED in states:
                    hover_key = f"{checked_key}.hover"
                    if tm.try_get_color(hover_key) is not None:
                        return QColor(tm.get_color(hover_key))
                return QColor(tm.get_color(checked_key))
            return QColor(tm.get_color(f"{prefix}.background.pressed"))

        if ButtonState.HOVERED in states:
            return QColor(tm.get_color(f"{prefix}.background.hover"))

        # Same rule as ``resolve_background_layers``: the toggle family's own idle key first, the shared surface
        # only as its fallback (a palette that predates the key still resolves it through the layered defaults).
        if prefix == "button.toggle":
            family_idle = tm.try_get_color(f"{prefix}.background.normal")
            normal_key = (
                f"{prefix}.background.normal" if family_idle is not None else "surface.list"
            )
        else:
            normal_key = f"{prefix}.background"
        return QColor(tm.get_color(normal_key))

    return _resolve


def _ghost_resolve(states: StateSet, tm: ThemeManager) -> QColor:
    is_dark = tm.is_dark()
    overlay = QColor(255, 255, 255) if is_dark else QColor(0, 0, 0)
    if ButtonState.PRESSED in states:
        overlay.setAlpha(31 if not is_dark else 41)
        return overlay
    if ButtonState.HOVERED in states:
        overlay.setAlpha(18 if not is_dark else 28)
        return overlay
    return QColor(0, 0, 0, 0)


_DEFAULT_VARIANTS: list[VariantSpec] = [
    VariantSpec("default", "button.toggle"),
    VariantSpec("surface", "button.dialog.default"),
    VariantSpec("ghost",   "button.toggle", resolve_bg=_ghost_resolve),
]

VARIANTS: dict[str, VariantSpec] = {v.name: v for v in _DEFAULT_VARIANTS}


def register_variant(spec: VariantSpec) -> None:
    """Зарегистрировать новый variant (или переопределить существующий)."""
    VARIANTS[spec.name] = spec


def get_variant(name: str | None) -> VariantSpec:
    """Получить VariantSpec по имени; fallback на "default" если не найдено."""
    return VARIANTS.get((name or "default").lower(), VARIANTS["default"])


def resolve_background(spec: VariantSpec, states: StateSet, tm: ThemeManager) -> QColor:
    """Главная точка входа: VariantSpec + StateSet → QColor."""
    resolver = spec.resolve_bg or default_resolve_bg(spec.token_prefix)
    return resolver(states, tm)


def resolve_background_layers(spec: VariantSpec, states: StateSet, tm: ThemeManager) -> list[QColor]:
    """Resolve background as ordered paint layers.

    The final visual state is intentionally composed, not replaced: a base
    layer is painted first and hover/pressed/check overlays are painted over
    it. Opaque theme colors keep the old visual result, translucent state
    colors correctly layer over whatever was painted underneath the button.
    """
    if spec.resolve_bg is not None:
        bg = spec.resolve_bg(states, tm)
        return [bg] if bg.alpha() > 0 else []

    prefix = spec.token_prefix
    if ButtonState.DISABLED in states:
        disabled = tm.try_get_color(f"{prefix}.background.disabled")
        if disabled is not None:
            return [QColor(disabled)]
        # A family that names no disabled plate keeps its own idle one before the shared surface.
        family_idle = tm.try_get_color(f"{prefix}.background.normal")
        return [QColor(family_idle) if family_idle is not None else QColor(tm.get_color("surface.list"))]

    if prefix == "button.toggle":
        # The FAMILY's own idle key first: a host that styles its buttons must keep its plate. `surface.list` is
        # only the fallback for a palette that predates the key, and the shipped Fluent palettes make the two
        # equal, so a host that names neither sees exactly what it saw before.
        #
        # The alias removal on 2026-09-06 moved this painter from `button.toggle.background.normal` to
        # `surface.list` outright. That silently turned the host's own button plate into a dead key: the app's
        # palette says #e1e1e1 for a button and #f0f0f0 for a list surface, so every idle toolbar button started
        # painting the LIST colour — a ghost plate on a white page (measured 2026-12-08: 240/255 against 255).
        family_idle = tm.try_get_color(f"{prefix}.background.normal")
        normal_key = (
            f"{prefix}.background.normal" if family_idle is not None else "surface.list"
        )
    else:
        normal_key = f"{prefix}.background"
    layers = [QColor(tm.get_color(normal_key))]

    if ButtonState.PRESSED in states:
        layers.append(QColor(tm.get_color(f"{prefix}.background.pressed")))
    elif ButtonState.CHECKED in states:
        checked_key = f"{prefix}.background.checked"
        if tm.try_get_color(checked_key) is not None:
            layers.append(QColor(tm.get_color(checked_key)))
            if ButtonState.HOVERED in states:
                hover_key = f"{checked_key}.hover"
                if tm.try_get_color(hover_key) is not None:
                    layers.append(QColor(tm.get_color(hover_key)))
        else:
            layers.append(QColor(tm.get_color(f"{prefix}.background.pressed")))
    elif ButtonState.HOVERED in states:
        layers.append(QColor(tm.get_color(f"{prefix}.background.hover")))

    return [color for color in layers if color.alpha() > 0]


def get_contrasting_text_color(bg: QColor) -> QColor:
    """WCAG-luminance выбор чёрного/белого для текста на произвольном фоне."""
    r, g, b = bg.red(), bg.green(), bg.blue()
    luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
    return QColor("#000000") if luminance > 0.5 else QColor("#FFFFFF")


def _with_scaled_alpha(color: QColor, factor: float) -> QColor:
    result = QColor(color)
    result.setAlpha(max(0, min(255, int(color.alpha() * factor))))
    return result


@dataclass(frozen=True)
class CustomPalette:
    normal: QColor
    hover: QColor
    pressed: QColor
    border: QColor | None
    disabled: QColor


def _derive_tint(base: QColor) -> CustomPalette:
    """Tint-стиль без рамки. Custom background для "default" — это раскраска
    самой плашки; собственная рамка только зашумляла бы форму."""
    return CustomPalette(
        normal=_with_scaled_alpha(base, 0.18),
        hover=_with_scaled_alpha(base, 0.30),
        pressed=_with_scaled_alpha(base, 0.30),
        border=None,
        disabled=_with_scaled_alpha(base, 0.08),
    )


def _derive_tint_bordered(base: QColor) -> CustomPalette:
    """То же tint-заполнение, что у "default", но с цветной рамкой. Surface —
    это вариант "плашка-карточка": рамка отделяет её от окружения, особенно
    когда заливка совсем светлая (низкая alpha поверх Window)."""
    return CustomPalette(
        normal=_with_scaled_alpha(base, 0.18),
        hover=_with_scaled_alpha(base, 0.30),
        pressed=_with_scaled_alpha(base, 0.30),
        border=_with_scaled_alpha(base, 0.40),
        disabled=_with_scaled_alpha(base, 0.08),
    )


def _derive_ghost(base: QColor) -> CustomPalette:
    """Ghost-стиль: невидимый normal, лёгкий tint на hover/pressed, без border."""
    transparent = QColor(base)
    transparent.setAlpha(0)
    return CustomPalette(
        normal=transparent,
        hover=_with_scaled_alpha(base, 0.20),
        pressed=_with_scaled_alpha(base, 0.30),
        border=None,
        disabled=transparent,
    )


_CUSTOM_DERIVERS: dict[str, Callable[[QColor], CustomPalette]] = {
    "surface": _derive_tint_bordered,
    "ghost": _derive_ghost,
}


def derive_custom_palette(base: QColor, variant_name: str | None = None) -> CustomPalette:
    """Из произвольного цвета вывести палет состояний под конкретный variant.

    - ``default`` (и любой неизвестный) → tint-заливка без рамки.
    - ``surface`` → та же tint-заливка + tint-рамка для отделения карточки.
    - ``ghost`` → прозрачный normal, tint на hover/pressed.

    Fill у default и surface сознательно одинаковый, отличается только
    наличие собственной рамки. Если рамка нужна для default — передайте
    ``border_color=`` в конструктор Button: она идёт через
    ``override_border_color`` и применяется поверх.
    """
    deriver = _CUSTOM_DERIVERS.get((variant_name or "default").lower(), _derive_tint)
    return deriver(base)
