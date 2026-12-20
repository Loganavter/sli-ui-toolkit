"""Feedback & Indicators page."""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from sli_ui_toolkit.widgets import (
    Button,
    Text,
    LoadingSpinner,
    OverlayScrollArea,
    ProgressBar,
    ToastManager,
    ToastAction,
)

from sli_ui_toolkit.i18n import get_current_language, tr

from demo.components import GalleryPage
from demo.typography import BODY, CAPTION


class FeedbackPage(GalleryPage):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            title="Feedback & Indicators",
            subtitle="Spinners, toasts and slim scrollbars.",
            title_key="page.feedback.title",
            subtitle_key="page.feedback.subtitle",
            source_file=__file__,
            parent=parent,
        )

        spinner = LoadingSpinner()
        spinner.setMinimumHeight(48)

        controls_holder = QWidget()
        controls = QHBoxLayout(controls_holder)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(8)
        controls.addWidget(spinner)
        lang = get_current_language()
        start = Button(text=tr("feedback.start", lang), text_key="feedback.start", variant="surface")
        stop = Button(text=tr("feedback.stop", lang), text_key="feedback.stop", variant="surface")
        start.clicked.connect(spinner.start)
        stop.clicked.connect(spinner.stop)
        controls.addWidget(start)
        controls.addWidget(stop)
        controls.addStretch()
        self.add_card("LoadingSpinner", controls_holder)

        progress_holder = QWidget()
        pl = QVBoxLayout(progress_holder)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(8)
        self._progress = ProgressBar(value=35, text="35%")
        indeterminate = ProgressBar(indeterminate=True)
        pl.addWidget(self._progress)
        pl.addWidget(indeterminate)
        progress_controls = QWidget()
        pcl = QHBoxLayout(progress_controls)
        pcl.setContentsMargins(0, 0, 0, 0)
        pcl.setSpacing(8)
        advance = Button(text="Advance", text_key="feedback.advance", variant="surface")
        advance.clicked.connect(self._advance_progress)
        success = Button(text="Success", text_key="feedback.success", variant="surface")
        success.clicked.connect(self._progress_succeeded)
        error = Button(text="Error", text_key="feedback.error", variant="surface")
        error.clicked.connect(self._progress_failed)
        for btn in (advance, success, error):
            pcl.addWidget(btn)
        pcl.addStretch()
        pl.addWidget(progress_controls)
        self.add_card("ProgressBar", progress_holder, "Determinate and indeterminate states plus success/error states.", title_key="feedback.progress.title", description_key="feedback.progress.desc")

        scroll_demo_host = QWidget()
        scroll_demo_host.setFixedHeight(160)
        scroll_demo_layout = QVBoxLayout(scroll_demo_host)
        scroll_demo_layout.setContentsMargins(0, 0, 0, 0)

        scroll_area = OverlayScrollArea()
        scroll_area.setWidgetResizable(True)
        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setContentsMargins(12, 12, 18, 12)
        il.setSpacing(12)
        lang = get_current_language()
        for title_key, body_key in (
            ("feedback.build.title", "feedback.build.body"),
            ("feedback.theme.title", "feedback.theme.body"),
            ("feedback.dense.title", "feedback.dense.body"),
            ("feedback.pointer.title", "feedback.pointer.body"),
            ("feedback.resize.title", "feedback.resize.body"),
            ("feedback.usage.title", "feedback.usage.body"),
        ):
            il.addWidget(Text(text=tr(title_key, lang), pixel_size=BODY, bold=True, mode="plain"))
            il.addWidget(Text(text=tr(body_key, lang), pixel_size=CAPTION, word_wrap=True, mode="plain"))
        il.addStretch()
        scroll_area.setWidget(inner)
        scroll_demo_layout.addWidget(scroll_area)
        self.add_card(
            "OverlayScrollArea",
            scroll_demo_host,
            "An overlay thumb over a normal QScrollArea: hover works anywhere in the viewport, not only over the bar.",
            description_key="feedback.scroll.desc",
        )

        tip_btn = Button(text="Hover me", text_key="feedback.hover", variant="surface")
        tip_btn.setToolTip(tr("feedback.tooltip.label", get_current_language()))
        self.add_card("Tooltips", tip_btn)

        toast_holder = QWidget()
        tl = QHBoxLayout(toast_holder)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(8)
        self._toast_manager: ToastManager | None = None
        self._toast_progress_id: int | None = None
        self._toast_progress_value = 0
        info_btn = Button(text="Show toast", text_key="feedback.show_toast", variant="surface")
        info_btn.clicked.connect(self._show_info_toast)
        action_btn = Button(text="Toast with action", text_key="feedback.action_toast", variant="surface")
        action_btn.clicked.connect(self._show_action_toast)
        progress_btn = Button(text="Progress toast", text_key="feedback.progress_toast", variant="surface")
        progress_btn.clicked.connect(self._show_progress_toast)
        tl.addWidget(info_btn)
        tl.addWidget(action_btn)
        tl.addWidget(progress_btn)
        tl.addStretch()
        self.add_card(
            "ToastManager",
            toast_holder,
            "Toasts appear in the top-left corner of the window.",
            description_key="feedback.toast.desc",
        )

        self.add_stretch()

    def _advance_progress(self) -> None:
        value = min(self._progress.maximum(), self._progress.value() + 10)
        self._progress.setValue(value)
        self._progress.setText(f"{value}%")
        self._progress.setState("normal")

    def _progress_succeeded(self) -> None:
        self._progress.setState("success")
        self._progress.setText(tr("feedback.done", get_current_language()))

    def _progress_failed(self) -> None:
        self._progress.setState("error")
        self._progress.setText(tr("feedback.failed", get_current_language()))

    def _ensure_toast_manager(self) -> ToastManager:
        if self._toast_manager is None:
            self._toast_manager = ToastManager(self.window())
        return self._toast_manager

    def _show_info_toast(self) -> None:
        self._ensure_toast_manager().show_toast(tr("feedback.saved", get_current_language()), duration=2500)

    def _show_action_toast(self) -> None:
        mgr = self._ensure_toast_manager()
        mgr.show_toast(
            tr("feedback.removed", get_current_language()),
            duration=5000,
            actions=[ToastAction(tr("feedback.undo", get_current_language()), self._show_info_toast)],
        )

    def _show_progress_toast(self) -> None:
        from PySide6.QtCore import QTimer
        mgr = self._ensure_toast_manager()
        self._toast_progress_value = 0
        self._toast_progress_id = mgr.show_toast(
            tr("feedback.uploading", get_current_language()),
            duration=0,
            progress=0,
        )
        timer = QTimer(self)
        timer.setInterval(150)

        def tick():
            self._toast_progress_value += 7
            if self._toast_progress_id is None:
                timer.stop()
                return
            if self._toast_progress_value >= 100:
                mgr.update_toast(
                    self._toast_progress_id,
                    tr("feedback.done", get_current_language()),
                    success=True,
                    duration=2000,
                    progress=None,
                )
                self._toast_progress_id = None
                timer.stop()
                return
            mgr.update_toast(
                self._toast_progress_id,
                f"{tr('feedback.uploading', get_current_language())} {self._toast_progress_value}%",
                success=False,
                duration=0,
                progress=self._toast_progress_value,
            )
        timer.timeout.connect(tick)
        timer.start()
