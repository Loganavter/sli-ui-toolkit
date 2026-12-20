"""ExampleCard — wraps a widget sample with title + 'View source' footer.

Built only on sli_ui_toolkit primitives: CustomGroupWidget (border + title),
Text (texts), no raw QFrame/QLabel. Text uses declarative translation keys, and
the card itself implements the translator protocol so its painted caption
follows a live EN/RU switch as well.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QMouseEvent
from PySide6.QtWidgets import QSizePolicy, QWidget

from sli_ui_toolkit.i18n import get_current_language, translator_for
from sli_ui_toolkit.widgets import CustomGroupWidget, Text

from demo.typography import DESCRIPTION


class _SourceLink(Text):
    def __init__(self, source_path: str | None, parent: QWidget | None = None) -> None:
        super().__init__(
            text="",
            text_key="card.view_source",
            mode="plain",
            pixel_size=11,
            color_token="accent",
            parent=parent,
        )
        self._source_path = source_path
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._source_path and event.button() == Qt.MouseButton.LeftButton:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self._source_path))
        super().mousePressEvent(event)


class ExampleCard(CustomGroupWidget):
    """Bordered card: title via CustomGroupWidget, widget body, source-link footer."""

    def __init__(
        self,
        title: str,
        widget: QWidget,
        source_file: str | None = None,
        description: str | None = None,
        parent: QWidget | None = None,
        *,
        title_key: str | None = None,
        description_key: str | None = None,
    ) -> None:
        super().__init__(title_text=title, parent=parent)
        self._title_key = title_key
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        if description:
            desc = Text(
                text=description,
                text_key=description_key,
                pixel_size=DESCRIPTION,
                mode="plain",
                word_wrap=True,
            )
            # A word-wrapped description must never pin the card to its
            # one-line sizeHint; only the height is a real constraint.
            desc.setMinimumWidth(0)
            desc.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            self.add_widget(desc)

        # The sample is added straight to the card's column: an HBox with a
        # trailing stretch made intrinsically wide widgets (consoles/charts)
        # push the page wider than the viewport.
        self.add_widget(widget)

        if source_file:
            resolved = str(Path(source_file).resolve())
            self.add_widget(_SourceLink(resolved, self))

    def set_translator(self, tr_func, *, defer_when_hidden: bool = False) -> None:
        """Duck-typed protocol hook used by ``install_translator``."""
        self._sli_translator = tr_func
        self._sli_defer_when_hidden = defer_when_hidden

    def retranslate(self, lang: str) -> None:
        """Re-resolve the painted group caption through the subtree translator."""
        if self._title_key is None:
            return
        tr_func = translator_for(self)
        self.set_title(tr_func(self._title_key, lang or get_current_language()))

    def minimumSizeHint(self) -> QSize:
        # CustomGroupWidget mirrors sizeHint() into minimumSizeHint(). For a
        # word-wrapped description sizeHint() is the full one-line width, so
        # every card wedged the page open at its longest sentence. Text wraps
        # at any width; only the height is a real constraint.
        hint = super().minimumSizeHint()
        return QSize(0, hint.height())
