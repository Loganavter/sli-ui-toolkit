"""Mixin that makes theme-change repaint non-optional for a widget class.

See ``docs/dev/THEME_REPAINT_UNIFICATION.md`` in the ``Improve-ImgSLI`` app
repo for the design rationale: this folds the "connect theme_changed to
update() in every subclass's __init__" pattern already used by ~20 toolkit
widgets into a base class, so new widgets get it for free instead of
opt-in per file.
"""

from __future__ import annotations
from sli_ui_toolkit.ui.managers.ui_metrics import connect_weak_slot

from typing import TYPE_CHECKING

from sli_ui_toolkit.ui.managers.theme_manager import ThemeManager

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget

    _Base = QWidget
else:
    _Base = object


class ThemedWidget(_Base):
    """Auto-subscribes to ``ThemeManager.theme_changed`` and repaints.

    Subclasses override :meth:`on_theme_changed` for anything beyond a
    plain ``update()`` (palette/background writes, cached-color recompute,
    etc.) and must call ``super().on_theme_changed()`` to still get the
    repaint. Do not override ``__init__``'s subscription logic — that is
    the part this mixin exists to make non-optional.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._theme_manager = ThemeManager.get_instance()
        connect_weak_slot(self._theme_manager.theme_changed, self, "on_theme_changed")
        self.on_theme_changed()

    def on_theme_changed(self) -> None:
        self.update()


class ThemedContainer(ThemedWidget):
    """Themed widget with an explicit chrome-first refresh contract.

    Splits :meth:`on_theme_changed` into three ordered steps:
    1. :meth:`on_theme_derived` — recompute cached colours/assets (chrome first).
    2. :meth:`on_theme_children` — re-drive child state after chrome is fresh.
    3. ``super().on_theme_changed()`` — schedule a repaint (``update()``).
    """

    def on_theme_changed(self) -> None:
        self.on_theme_derived()
        self.on_theme_children()
        super().on_theme_changed()

    def on_theme_derived(self) -> None:
        pass

    def on_theme_children(self) -> None:
        pass


class MetricsContainer(_Base):
    """Owned refresh of derived geometry on a UI metrics (font/scale) change.

    The metrics analogue of :class:`ThemedContainer`: a widget wires
    ``connect_ui_metrics(self, self.on_ui_metrics_changed)`` once and splits
    the refresh into two ordered steps:

    1. :meth:`on_metrics_derived` — recompute cached geometry/pixmaps.
    2. :meth:`on_metrics_children` — push/re-drive child state after the
       parent's derived values are fresh.

    then ``updateGeometry()`` + ``update()`` so the layout re-reads the fresh
    hints and the widget repaints in the same call. Default steps are no-ops.
    """

    def on_ui_metrics_changed(self) -> None:
        self.on_metrics_derived()
        self.on_metrics_children()
        self.updateGeometry()
        self.update()

    def on_metrics_derived(self) -> None:
        pass

    def on_metrics_children(self) -> None:
        pass


__all__ = ["MetricsContainer", "ThemedContainer", "ThemedWidget"]
