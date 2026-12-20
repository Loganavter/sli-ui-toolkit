"""Console & Logs page."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QVBoxLayout, QWidget

from sli_ui_toolkit.i18n import get_current_language, tr
from sli_ui_toolkit.widgets import Button, LogConsoleWidget, ProcessConsoleWidget

from demo.components import GalleryPage

# A finite, non-interactive script: a few stdout lines, one stderr line, exit.
# Passing -u keeps the lines ordered in the console as they are produced.
_DEMO_SCRIPT = (
    "import sys\n"
    "print('demo: starting bounded process')\n"
    "print('demo: stdout line 2')\n"
    "print('demo: stdout line 3')\n"
    "print('demo: sample stderr line', file=sys.stderr)\n"
    "print('demo: process finished')\n"
)


class ConsolePage(GalleryPage):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            title="Console & Logs",
            subtitle="Log and process console widgets.",
            source_file=__file__,
            parent=parent,
            title_key="page.console.title",
            subtitle_key="page.console.subtitle",
        )

        log = LogConsoleWidget()
        log.setMinimumHeight(180)
        lang = get_current_language()
        for level, key in (
            ("info", "console.log.started"),
            ("status", "console.log.memory"),
            ("error", "console.log.failed_resource"),
            ("info", "console.log.frame"),
        ):
            log.append_message(tr(key, lang), level=level)

        log_host = QWidget()
        log_layout = QVBoxLayout(log_host)
        log_layout.setContentsMargins(0, 0, 0, 0)
        log_layout.setSpacing(8)
        log_layout.addWidget(log)
        clear = Button(text="Clear", text_key="console.clear", variant="surface")
        clear.clicked.connect(lambda: getattr(log, "clear", lambda: None)())
        log_layout.addWidget(clear)
        self.add_card(
            "LogConsoleWidget",
            log_host,
            title_key="console.log.title",
        )

        self._proc = ProcessConsoleWidget()
        self._proc.setMinimumHeight(180)
        self._proc_host = QWidget()
        proc_layout = QVBoxLayout(self._proc_host)
        proc_layout.setContentsMargins(0, 0, 0, 0)
        proc_layout.setSpacing(8)
        proc_layout.addWidget(self._proc)
        again = Button(text="Run again", text_key="console.proc.run_again", variant="surface")
        again.clicked.connect(self._start_process)
        proc_layout.addWidget(again)

        self.add_card(
            "ProcessConsoleWidget",
            self._proc_host,
            "Runs a short Python process and shows its stdout/stderr output; it exits on its own.",
            title_key="console.proc.title",
            description_key="console.proc.desc",
        )

        self._started = False
        self.add_stretch()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._started:
            self._started = True
            self._start_process()

    def _start_process(self) -> None:
        """Start a short Python process — never an interactive shell."""
        self._proc.start_process(sys.executable, ["-u", "-c", _DEMO_SCRIPT])

    def _stop_process(self) -> None:
        self._proc.stop_process(force=True)
        process = self._proc.process
        if process.state() != process.ProcessState.NotRunning:
            process.waitForFinished(1000)

    def shutdown(self) -> None:
        self._stop_process()

    def hideEvent(self, event) -> None:  # noqa: N802
        # Closing the window must not leave the bounded demo process running.
        self._stop_process()
        super().hideEvent(event)
