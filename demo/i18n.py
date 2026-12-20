"""Demo translation bootstrap and helpers.

The demo ships its own EN/RU JSON packs under ``demo/translations``. All
visible gallery copy is resolved through the toolkit i18n API so a language
switch retransmits the whole existing window, not only future widgets.
"""

from __future__ import annotations

from pathlib import Path

from sli_ui_toolkit.i18n import (
    configure_i18n,
    emit_language_changed,
    get_current_language,
    tr,
)

I18N_ROOT = Path(__file__).resolve().parent / "translations"

DEFAULT_LANGUAGE = "en"


def configure_demo_i18n(language: str = DEFAULT_LANGUAGE) -> None:
    """Point the toolkit at the demo packs and load *language*.

    ``set_i18n_root`` clears the cached packs, so always emit the language
    afterwards: that both rebuilds the live pack and applies it to widgets
    already created by an earlier window in the same process (tests).
    """
    configure_i18n(i18n_root=I18N_ROOT)
    emit_language_changed(language)


def set_language(language: str) -> None:
    """Public entry point used by the header language toggle."""
    emit_language_changed(language)


def current_language() -> str:
    return get_current_language()


__all__ = [
    "I18N_ROOT",
    "DEFAULT_LANGUAGE",
    "configure_demo_i18n",
    "set_language",
    "current_language",
    "tr",
]
