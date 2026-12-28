from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QEvent, QSize, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFontMetrics, QPainter, QPixmap
from PySide6.QtWidgets import QDialog

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_metrics import (
    AXIS_FONT,
    AXIS_SCALE,
    connect_ui_metrics,
)
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.atomic.minimalist_scrollbar import (
    SurfaceScrollArea,
)
from sli_ui_toolkit.ui.widgets.composite.dialog_shell import SidebarDialogShell
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import (
    TokenOverrideMixin,
    resolve_token,
)
from sli_ui_toolkit.ui.widgets.text import Text
from sli_ui_toolkit.ui.widgets.text.engine.markdown import (
    HeadingBlock,
    HelpBlock,
)
from sli_ui_toolkit.ui.widgets.text.engine.mdit_blocks import parse_markdown_blocks

AssetResolver = Callable[[str], str | Path | QPixmap | None]

#: Design-px chrome for the help dialog: the default window size and the nav
#: row pitch. Both are resolved through ``scaled_px`` at USE time and the nav
#: rows re-derive on the appearance bus (see ``_on_ui_metrics_changed``).
_DESIGN_WINDOW_SIZE = (800, 600)
_NAV_ROW_DESIGN_HEIGHT = 35

@dataclass(frozen=True)
class MarkdownHelpSection:
    order: int
    slug: str
    title: str
    body_md: str

_TITLE_ATTR_SUFFIX_RE = re.compile(r"\s*\{#[-a-zA-Z0-9_:.]+\}\s*$")
_MD_HEADING_RE = re.compile(r"^(?P<hashes>#{1,6})\s+(?P<title>.+?)\s*$")
_MD_LINK_LABEL_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_MD_INLINE_MARKUP_RE = re.compile(r"[*`]")

def strip_heading_attr_suffix(text: str) -> str:
    return _TITLE_ATTR_SUFFIX_RE.sub("", text).strip()

def slugify_anchor(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", ascii_text).strip("-").lower()
    return slug

def _heading_plain_text(title: str) -> str:
    """Heading title with ``{#anchor}``, link labels and emphasis stripped —
    the text ``slugify_anchor`` turns into an auto-generated anchor."""
    text = strip_heading_attr_suffix(title)
    text = _MD_LINK_LABEL_RE.sub(r"\1", text)
    text = _MD_INLINE_MARKUP_RE.sub("", text)
    return text.strip()

def inject_heading_anchors(md_text: str, *, fallback_prefix: str) -> str:
    """Give every markdown heading an explicit ``{#anchor}`` so links and the
    page TOC can target it.

    Mirrors the old HTML pipeline's ``ensure_heading_ids``: headings that
    already carry ``{#…}`` are left untouched; the rest get a slug derived
    from their plain text (de-duplicated with ``-2``, ``-3`` …), with a
    ``<fallback_prefix>-section-N`` fallback for slug-less titles.
    """
    counters: dict[str, int] = {}
    generated_index = 0
    out: list[str] = []
    for line in md_text.splitlines():
        stripped = line.strip()
        match = _MD_HEADING_RE.match(stripped)
        if not match:
            out.append(line)
            continue
        title = match.group("title").strip()
        if _TITLE_ATTR_SUFFIX_RE.search(title):
            out.append(line)
            continue
        base = slugify_anchor(_heading_plain_text(title))
        if not base:
            base = f"{fallback_prefix}-section-{generated_index}"
            generated_index += 1
        count = counters.get(base, 0)
        counters[base] = count + 1
        anchor = base if count == 0 else f"{base}-{count + 1}"
        out.append(f"{match.group('hashes')} {title} {{#{anchor}}}")
    return "\n".join(out)

def _level3_anchors(blocks: tuple[HelpBlock, ...]) -> list[tuple[str, str]]:
    items: list[tuple[str, str]] = []
    for block in blocks:
        if isinstance(block, HeadingBlock) and block.level == 3 and block.anchor:
            items.append((block.anchor, block.text))
    return items

def build_toc_markdown(md_text: str, *, title: str) -> str:
    """Markdown table of contents for a page with ≥2 ``###`` headings.

    Returns ``""`` when the page has fewer than two anchored level-3
    headings (matching the old ``build_page_toc`` threshold).
    """
    blocks = parse_markdown_blocks(md_text, with_sources=False)
    items = _level3_anchors(blocks)
    if len(items) < 2:
        return ""
    lines = [f"**{title}**", ""]
    lines.extend(f"- [{text}](#{anchor})" for anchor, text in items)
    lines.append("")
    return "\n".join(lines)

class MarkdownHelpPageView(Text):
    """Painted help page in rich mode.

    The page is the unified ``Text(mode="rich")`` (painted engine, no
    stock text widget). It reports its parsed content height through
    ``sizeHint``/``minimumSizeHint`` so the dialog's outer
    ``SurfaceScrollArea`` scrolls the whole page — ``Text`` never scrolls
    itself.
    """

    def __init__(self) -> None:
        super().__init__("", mode="rich")
        self._appearance_deferred = False
        self._pending_scale = False
        self._pending_theme = False
        self._base_on_scale_changed = Text._on_scale_changed.__get__(self)
        self._base_on_theme_changed = Text._on_theme_changed.__get__(self)
        canvas = self.canvas()
        if canvas is not None:
            self._base_canvas_on_scale_changed = canvas._on_scale_changed
            self._base_canvas_on_theme_changed = canvas._on_theme_changed
            # connect_weak_slot looks the slot up with getattr on each emit.
            canvas._on_scale_changed = self._on_canvas_scale_changed  # type: ignore[method-assign]
            canvas._on_theme_changed = self._on_canvas_theme_changed  # type: ignore[method-assign]

    def set_appearance_deferred(self, deferred: bool) -> None:
        """Pause appearance-bus relayout on a hidden page; flush it on resume.

        A help dialog holds one ``Text`` per section, but only the current page
        is mounted in the scroll area. Re-laying out every inactive page on a
        scale/font/theme change multiplies the document-layout cost by the
        number of sections (measured 2026-12-27: 4 ``layout_document`` calls
        per scale change for 2 sections). Deferring inactive pages keeps their
        cached layout until they become visible, then refreshes once at the
        settled appearance.
        """
        deferred = bool(deferred)
        if self._appearance_deferred == deferred:
            return
        self._appearance_deferred = deferred
        if not deferred and (self._pending_scale or self._pending_theme):
            pending_theme, pending_scale = self._pending_theme, self._pending_scale
            self._pending_theme = False
            self._pending_scale = False
            if pending_theme:
                self._base_canvas_on_theme_changed()
            if pending_scale:
                self._base_canvas_on_scale_changed()
            self._base_on_scale_changed()

    def _on_scale_changed(self, *_args: object) -> None:
        if self._appearance_deferred:
            self._pending_scale = True
            return
        self._base_on_scale_changed(*_args)

    def _on_theme_changed(self, *_args: object) -> None:
        if self._appearance_deferred:
            self._pending_theme = True
            return
        self._base_on_theme_changed(*_args)

    def _on_canvas_scale_changed(self, *_args: object) -> None:
        # The Text slot on the same emission already laid out the document at
        # the settled scale; running the canvas slot too bumps the layout
        # generation and forces a second identical layout (measured 2026-12-27).
        return

    def _on_canvas_theme_changed(self, *_args: object) -> None:
        if self._appearance_deferred:
            return
        self._base_canvas_on_theme_changed(*_args)

    def sizeHint(self) -> QSize:  # noqa: N802
        canvas = self.canvas()
        content_height = canvas.minimumHeight() if canvas is not None else 0
        return QSize(
            scaled_px(400),
            max(scaled_px(200), content_height + scaled_px(8)),
        )

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()

    def anchor_vertical_offset(self, anchor: str) -> int | None:
        """Back-compat shim for the old browser-based accessor — the
        widget-space y of ``anchor`` (``None`` when absent)."""
        return self.anchor_y(anchor)

class MarkdownHelpDialog(QDialog, TokenOverrideMixin):
    def __init__(
        self,
        *,
        title: str = "Help",
        toc_title: str = "On this page",
        sections: tuple[MarkdownHelpSection, ...] | list[MarkdownHelpSection] = (),
        resolve_asset: AssetResolver | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("MarkdownHelpDialog")
        self.theme_manager = ThemeManager.get_instance()
        self._dialog_surface_color = QColor("#000000")
        self._read_dialog_surface_color()
        self._pages: list[MarkdownHelpPageView] = []
        self._sections: tuple[MarkdownHelpSection, ...] = ()
        self._toc_title_text = str(toc_title)
        self._resolve_asset: AssetResolver | None = resolve_asset
        self._rendered_markdown_cache: dict[tuple[MarkdownHelpSection, str], str] = {}

        self.setWindowTitle(title)
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.WindowTitleHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.setSizeGripEnabled(True)
        self.resize(scaled_px(_DESIGN_WINDOW_SIZE[0]), scaled_px(_DESIGN_WINDOW_SIZE[1]))

        self._setup_ui()
        self.set_sections(sections)
        self._apply_styles()
        self.theme_manager.theme_changed.connect(self._apply_styles)
        # The cached dialog can outlive a live scale/font change: re-derive the
        # nav width (its text metrics move with the bus) instead of leaving it
        # at the construction-time measurement.
        connect_ui_metrics(
            self,
            self._on_ui_metrics_changed,
            axes=frozenset({AXIS_FONT, AXIS_SCALE}),
        )

    def _on_ui_metrics_changed(self, *_args: object) -> None:
        self._update_nav_width()
        self.updateGeometry()
        self.update()

    def _setup_ui(self) -> None:
        from PySide6.QtWidgets import QHBoxLayout

        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.shell = SidebarDialogShell(content_margins=(0, 0, 0, 0), content_spacing=0)
        self.nav_widget = self.shell.sidebar
        self.nav_widget.enable_minimal_scrollbar()
        self.nav_widget.currentRowChanged.connect(self.change_page)

        self.scroll_area = SurfaceScrollArea()
        self.scroll_area.viewport().installEventFilter(self)

        self.shell.pages_stack.hide()
        self.shell.content_layout.addWidget(self.scroll_area, 1)
        main_layout.addWidget(self.shell)

    def set_toc_title(self, title: str) -> None:
        self._toc_title_text = str(title)
        self._render_pages()

    def set_asset_resolver(self, resolver: AssetResolver | None) -> None:
        """Set the inline-image resolver used by every page."""
        self._resolve_asset = resolver
        self._render_pages()

    def set_sections_from_directory(
        self,
        directory,
        language: str | None = None,
    ) -> None:
        from sli_ui_toolkit.ui.widgets.composite.help_sections import (
            read_markdown_help_sections,
            toc_title_for_language,
        )

        base = Path(directory)
        self.set_asset_resolver(
            lambda path: path if Path(path).is_absolute() else str(base / path)
        )
        self.set_sections(read_markdown_help_sections(directory))
        if language is not None:
            self.set_toc_title(toc_title_for_language(language))

    def set_sections(
        self,
        sections: tuple[MarkdownHelpSection, ...] | list[MarkdownHelpSection],
    ) -> None:
        self._sections = tuple(sorted(sections, key=lambda item: (item.order, item.slug)))
        self._rendered_markdown_cache.clear()
        self.nav_widget.clear()

        old = self.scroll_area.takeWidget()
        if old is not None:
            old.deleteLater()

        for page in self._pages:
            page.deleteLater()
        self._pages.clear()

        for section in self._sections:
            # The nav row's design-px pitch is handed to the row Button, which
            # scales it once and re-derives it on every live UiScale change
            # (a raw ``setSizeHint`` would freeze the row at 44-design px).
            self.nav_widget.add_item(
                section.title, row_height=_NAV_ROW_DESIGN_HEIGHT
            )
            content_page = MarkdownHelpPageView()
            content_page.linkActivated.connect(self._on_link_activated)
            self._pages.append(content_page)

        if self.nav_widget.count() > 0:
            self.nav_widget.setCurrentRow(0)

        self._render_pages()
        self._set_inactive_pages_deferred()
        self._update_nav_width()
        self._apply_styles()

    def _set_inactive_pages_deferred(self) -> None:
        current = self.nav_widget.currentRow()
        for index, page in enumerate(self._pages):
            page.set_appearance_deferred(index != current)

    def _render_section_markdown(self, section: MarkdownHelpSection) -> str:
        key = (section, self._toc_title_text)
        cached = self._rendered_markdown_cache.get(key)
        if cached is not None:
            return cached
        md_text = inject_heading_anchors(
            section.body_md, fallback_prefix=section.slug
        )
        toc_md = build_toc_markdown(md_text, title=self._toc_title_text)
        rendered = f"{toc_md}{md_text}" if toc_md else md_text
        self._rendered_markdown_cache[key] = rendered
        return rendered

    def _render_pages(self) -> None:
        for page, section in zip(self._pages, self._sections):
            page.set_markdown(
                self._render_section_markdown(section),
                resolve_asset=self._resolve_asset,
            )

    def _update_nav_width(self) -> None:
        max_text_width = 0
        metrics = QFontMetrics(self.nav_widget.font())
        for i in range(self.nav_widget.count()):
            item = self.nav_widget.item(i)
            if item is None:
                continue
            max_text_width = max(max_text_width, metrics.horizontalAdvance(item.text()))
        self.nav_widget.setMinimumWidth(max_text_width + scaled_px(32))

    def change_page(self, index: int) -> None:
        if index < 0 or index >= len(self._pages):
            return

        old_widget = self.scroll_area.takeWidget()
        if old_widget is not None:
            old_widget.hide()
            old_widget.setParent(None)
            if isinstance(old_widget, MarkdownHelpPageView):
                old_widget.set_appearance_deferred(True)

        page = self._pages[index]
        page.set_appearance_deferred(False)
        self.scroll_area.setWidget(page)
        self._sync_page_width(page)
        page.show()
        self.scroll_area.verticalScrollBar().setValue(0)

    def _sync_page_width(self, page: MarkdownHelpPageView | None) -> None:
        if page is None:
            return
        viewport_width = max(1, self.scroll_area.viewport().width())
        page.resize(viewport_width, page.height())
        page.updateGeometry()

    def eventFilter(self, watched, event):
        if watched is self.scroll_area.viewport() and event.type() == QEvent.Type.Resize:
            current = self.scroll_area.widget()
            if isinstance(current, MarkdownHelpPageView):
                self._sync_page_width(current)
        return super().eventFilter(watched, event)

    def _find_section_index(self, slug: str) -> int:
        for index, section in enumerate(self._sections):
            if section.slug == slug:
                return index
        return -1

    def navigate_to(self, slug: str, anchor: str | None = None) -> None:
        """Open a help section by slug and optionally scroll to an in-page anchor."""
        self._navigate_to_help_target(slug, anchor)

    def _navigate_to_help_target(self, slug: str, anchor: str | None = None) -> None:
        index = self._find_section_index(slug)
        if index < 0:
            return
        self.nav_widget.setCurrentRow(index)
        if anchor:
            self._scroll_current_page_to_anchor(anchor)

    def _scroll_current_page_to_anchor(self, anchor: str) -> None:
        current = self.nav_widget.currentRow()
        if not (0 <= current < len(self._pages)):
            return
        page = self._pages[current]
        y = page.anchor_y(anchor)
        if y is None:
            return
        bar = self.scroll_area.verticalScrollBar()
        bar.setValue(min(max(0, y), bar.maximum()))

    def _on_link_activated(self, href: str) -> None:
        href = (href or "").strip()
        if not href:
            return
        if href.startswith("#"):
            anchor = href[1:].strip()
            if anchor:
                self._scroll_current_page_to_anchor(anchor)
            return

        url = QUrl(href)
        scheme = (url.scheme() or "").lower()
        if scheme in {"http", "https"}:
            QDesktopServices.openUrl(url)
            return

        if scheme == "help":
            slug = url.host().strip() or url.path().strip("/")
            if slug:
                self._navigate_to_help_target(slug, url.fragment().strip() or None)

    def _read_dialog_surface_color(self) -> None:
        """Re-read the ``dialog.background`` token into ``_dialog_surface_color``.

        Re-read on every ``theme_changed`` (via ``_apply_styles``, never
        cached forever): hosts may override the token via
        ``ThemeManager.set_color``. ThemeManager may be uninitialized in
        some test contexts — fall back to the palette Window role as a last
        resort.
        """
        try:
            color = QColor(resolve_token(self, "surface.background"))
        except Exception:
            color = QColor(self.palette().window().color())
        self._dialog_surface_color = color

    def _on_token_overrides_changed(self) -> None:
        self._read_dialog_surface_color()
        override = self._token_override("surface.background")
        shell = getattr(self, "shell", None)
        if shell is not None:
            for target in (shell.content_area, shell.sidebar):
                if override is not None:
                    target.set_token_overrides({"surface.background": override})
                elif "surface.background" in target.token_overrides():
                    target.clear_token_overrides("surface.background")
        self.update()

    def painted_surface_colour(self) -> QColor:
        """The exact colour ``paintEvent`` fills the dialog surface with."""
        return QColor(self._dialog_surface_color)

    def paintEvent(self, event) -> None:  # noqa: N802
        """Fill the dialog surface with the ``dialog.background`` token.

        Top-level QDialog QSS surface paint dies with host QSS: with no
        stylesheet the dialog paints the QPalette Window role, which hosts
        keep darker than the dialog surface token — the explicit paint keeps
        the surface consistent with the shell's ``_SurfaceWidget`` /
        ``IconListWidget`` fills.
        """
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._dialog_surface_color)
        painter.end()

    def _apply_styles(self) -> None:
        self._read_dialog_surface_color()
        self.theme_manager.apply_theme_to_dialog(self)
