"""F3/F4 rounded-path, clip and crisp-stroke helper contract.

Two halves:

* pixel/geometry parity against the pre-refactor Qt and hand-written recipes
  at UiScale 1.0 / 1.25 / 1.5, including real production paint paths;
* AST ratchet for raw ``addRoundedRect``, direct ``setClipPath`` and hand-written
  half-pen stroke insets, with a shrink-only ``(path, function, reason)``
  exception registry.

See ``docs/dev/ROUNDED_AA_CONTRACT.md`` for the documented exceptions.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import NamedTuple

import pytest
from PySide6.QtCore import QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QRegion
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.managers import UiScale
from sli_ui_toolkit.ui.widgets.helpers.paint_contract import (
    crisp_stroke_rect,
    rounded_rect_path,
    set_rounded_clip,
)
from sli_ui_toolkit.ui.widgets.helpers.underline_painter import (
    UnderlineConfig,
    _build_band_path,
    _resolve_metrics,
)
from sli_ui_toolkit.ui.windows.rounded_body import rounded_window_path

_REPO_ROOT = Path(__file__).resolve().parent.parent
_PACKAGE_ROOT = _REPO_ROOT / "src" / "sli_ui_toolkit"


@pytest.fixture(autouse=True)
def _reset_ui_scale():
    saved = UiScale.get_instance().factor()
    yield
    UiScale.get_instance().set_factor(saved)


# -- pixel / geometry parity ------------------------------------------------


def _render_path(path: QPainterPath, size: tuple[int, int]) -> QImage:
    image = QImage(size[0], size[1], QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.fillPath(path, QColor("#cc3a2b"))
    finally:
        painter.end()
    return image


def _path_elements(path: QPainterPath) -> list[tuple[str, float, float]]:
    return [
        (element.type.name, round(element.x, 4), round(element.y, 4))
        for element in (path.elementAt(i) for i in range(path.elementCount()))
    ]


@pytest.mark.parametrize("factor", [1.0, 1.25, 1.5])
def test_rounded_rect_path_is_pixel_identical_to_qt_uniform_rounded_rect(factor):
    UiScale.get_instance().set_factor(factor)
    radius = float(round(8 * factor))
    rects = [
        QRectF(0, 0, 60, 40),
        crisp_stroke_rect(QRectF(0, 0, 60, 40), 1.0),
        QRectF(1.5, 2.25, 37.5, 25.25),
        QRectF(0, 0, 40, 40),
    ]
    for rect in rects:
        canonical = rounded_rect_path(rect, (radius,) * 4)
        qt = QPainterPath()
        qt.addRoundedRect(rect, radius, radius)
        assert canonical.boundingRect() == qt.boundingRect()
        assert bytes(_render_path(canonical, (64, 44)).constBits()) == bytes(
            _render_path(qt, (64, 44)).constBits()
        )


def test_rounded_rect_path_preserves_per_corner_and_square_contracts():
    rect = QRectF(0, 0, 40, 30)
    mixed = rounded_rect_path(rect, (6, 0, 4, 0))
    assert _path_elements(mixed)[0] == (mixed.elementAt(0).type.name, 6.0, 0.0)
    assert _path_elements(mixed)[1] == (mixed.elementAt(1).type.name, 40.0, 0.0)
    square = rounded_rect_path(rect, (0, 0, 0, 0))
    qt_rect = QPainterPath()
    qt_rect.addRect(rect)
    assert bytes(_render_path(square, (40, 30)).constBits()) == bytes(
        _render_path(qt_rect, (40, 30)).constBits()
    )
    oversized = rounded_rect_path(QRectF(0, 0, 20, 10), (9, 9, 9, 9))
    assert bytes(_render_path(oversized, (20, 10)).constBits()) == bytes(
        _render_path(
            rounded_rect_path(QRectF(0, 0, 20, 10), (5, 5, 5, 5)), (20, 10)
        ).constBits()
    )


def test_oversized_radius_clamp_differs_from_qt_and_production_geometry_stays_safe():
    """Pin the documented clamp caveat and the two production-safe bounds (§I)."""
    from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
    from sli_ui_toolkit.ui.widgets.composite.deck import (
        MINI_HEIGHT,
        MINI_SIZE,
        STAGE_MIN_HEIGHT,
        STAGE_MIN_WIDTH,
        TILE_HEIGHT,
        TILE_RADIUS,
        TILE_WIDTH,
    )

    oversized = QRectF(0, 0, 20, 10)
    qt_elliptical = QPainterPath()
    qt_elliptical.addRoundedRect(oversized, 9.0, 9.0)
    assert bytes(_render_path(rounded_rect_path(oversized, (9.0,) * 4), (20, 10)).constBits()) != bytes(
        _render_path(qt_elliptical, (20, 10)).constBits()
    )

    for factor in (1.0, 1.25, 1.5):
        UiScale.get_instance().set_factor(factor)
        radius = float(scaled_px(TILE_RADIUS))
        boxes = [
            (scaled_px(TILE_WIDTH), scaled_px(TILE_HEIGHT)),
            (scaled_px(MINI_SIZE), scaled_px(MINI_HEIGHT)),
            (scaled_px(STAGE_MIN_WIDTH), scaled_px(STAGE_MIN_HEIGHT)),
        ]
        for width, height in boxes:
            outer = QRectF(0.0, 0.0, width, height)
            inner = outer.adjusted(1.0, 1.0, -1.0, -1.0)
            inner_radius = max(0.0, radius - 1.0)
            assert radius <= min(outer.width(), outer.height()) / 2.0
            assert inner_radius <= min(inner.width(), inner.height()) / 2.0
            for rect, r in ((outer, radius), (inner, inner_radius)):
                qt = QPainterPath()
                qt.addRoundedRect(rect, r, r)
                size = (int(width) + 2, int(height) + 2)
                assert bytes(_render_path(rounded_rect_path(rect, (r,) * 4), size).constBits()) == bytes(
                    _render_path(qt, size).constBits()
                )

        # Default underline geometry (inset_x == 0) stays inside both bounds.
        cfg = UnderlineConfig()
        band = QRectF(0.0, 0.0, 160.0, 34.0)
        arc, thickness, offset, _reach, _fade = _resolve_metrics(band, cfg, factor)
        band = QRectF(band.left(), band.top(), band.width(), band.height() - offset)
        inner = QRectF(
            band.left() + thickness,
            band.top(),
            band.width() - 2 * thickness,
            band.height() - thickness,
        )
        assert cfg.inset_x == 0.0
        assert arc <= min(band.width(), band.height()) / 2.0
        assert arc - thickness <= min(inner.width(), inner.height()) / 2.0

    # A large inset_x can push the band outside the equal-radius regime; documented
    # as a caveat, not a supported production configuration.
    UiScale.get_instance().set_factor(1.0)
    assert _resolve_metrics(QRectF(0, 0, 100, 24), UnderlineConfig(arc_radius=12.0, thickness=1.0,
                                                                  vertical_offset=0.0, inset_x=40.0), 1.0)[0] > 10.0


def test_set_rounded_clip_matches_aa_direct_clip_for_both_operations():
    for operation in (Qt.ClipOperation.ReplaceClip, Qt.ClipOperation.IntersectClip):
        images: list[bytes] = []
        for use_helper in (False, True):
            image = QImage(40, 40, QImage.Format.Format_ARGB32)
            image.fill(Qt.GlobalColor.transparent)
            painter = QPainter(image)
            try:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
                if operation == Qt.ClipOperation.IntersectClip:
                    painter.setClipRect(QRectF(4, 4, 32, 32))
                path = rounded_rect_path(QRectF(2, 2, 36, 36), (10, 10, 10, 10))
                if use_helper:
                    set_rounded_clip(painter, path, operation=operation)
                    assert painter.renderHints() & QPainter.RenderHint.Antialiasing
                else:
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    painter.setClipPath(path, operation)
                painter.fillRect(0, 0, 40, 40, QColor("#00aaff"))
            finally:
                painter.end()
            images.append(bytes(image.constBits()))
        assert images[0] == images[1]

    corner = _render_path(rounded_rect_path(QRectF(2, 2, 36, 36), (10,) * 4), (40, 40))
    assert any(
        0 < corner.pixelColor(x, y).alpha() < 255
        for x in range(12)
        for y in range(12)
    )


@pytest.mark.parametrize("factor", [1.0, 1.25, 1.5])
def test_crisp_stroke_rect_matches_manual_half_pen_inset_in_real_strokes(factor):
    UiScale.get_instance().set_factor(factor)
    rect = QRectF(0, 0, 40, 30)
    for pen_width in (1.0, 2.0):
        inset = pen_width * 0.5
        manual = rect.adjusted(inset, inset, -inset, -inset)
        canonical = crisp_stroke_rect(rect, pen_width)
        assert canonical == manual
        rendered = []
        for target in (canonical, manual):
            image = QImage(42, 32, QImage.Format.Format_ARGB32)
            image.fill(Qt.GlobalColor.transparent)
            painter = QPainter(image)
            try:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                pen = QPen(QColor("#112233"))
                pen.setWidthF(pen_width)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(target, 6, 6)
            finally:
                painter.end()
            rendered.append(bytes(image.constBits()))
        assert rendered[0] == rendered[1]
    assert crisp_stroke_rect(QRectF(0.0, 0.0, 40, 30), 1.0) == QRectF(
        0.5, 0.5, 39.0, 29.0
    )


@pytest.mark.parametrize("factor", [1.0, 1.25, 1.5])
def test_underline_band_path_preserves_pre_refactor_boolean_geometry(factor):
    """Compare against the base-commit local ``_rounded_rect_path`` recipe."""
    UiScale.get_instance().set_factor(factor)
    rect = QRectF(0, 0, 80, 24)
    radius = 1.33 * factor
    thickness = 0.15 * factor
    reach = radius
    for ring in (False, True):
        current = _build_band_path(rect, radius, thickness, reach, ring)

        def _old_path(target: QRectF, r: float) -> QPainterPath:
            path = QPainterPath()
            if target.width() > 0 and target.height() > 0:
                path.addRoundedRect(target, r, r)
            return path

        left, top, right, bottom = rect.left(), rect.top(), rect.right(), rect.bottom()
        outer = _old_path(rect, radius)
        if ring:
            reference = outer
        else:
            strip = QPainterPath()
            strip.addRect(QRectF(left, bottom - reach, right - left, reach))
            reference = outer.intersected(strip)
        inner_rect = QRectF(
            left + thickness,
            top,
            max(0.0, (right - left) - 2 * thickness),
            max(0.0, (bottom - top) - thickness),
        )
        inner = _old_path(inner_rect, max(0.0, radius - thickness))
        if not inner.isEmpty():
            reference = reference.subtracted(inner)
        assert bytes(_render_path(current, (80, 24)).constBits()) == bytes(
            _render_path(reference, (80, 24)).constBits()
        )


@pytest.mark.parametrize("factor", [1.0, 1.25, 1.5])
def test_production_rounded_paint_paths_keep_aa_corners_and_opaque_centre(qapp, factor):
    """Real widgets routed by F3/F4 paint without corner leaks or blank centres."""
    UiScale.get_instance().set_factor(factor)
    from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager
    from sli_ui_toolkit.ui.widgets.atomic.custom_line_edit import CustomLineEdit
    from sli_ui_toolkit.ui.widgets.atomic.surface_panel import SurfacePanel
    from sli_ui_toolkit.ui.widgets.composite.console_view import ConsoleView

    tm = ThemeManager.get_instance()
    tm.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    tm.set_theme("light", qapp, await_ripples=False)
    qapp.processEvents()

    widgets: list[QWidget] = [
        SurfacePanel(background_token="surface.list", radius=8),
        CustomLineEdit(),
        ConsoleView(),
    ]
    try:
        for widget in widgets:
            widget.resize(120, 64)
            widget.show()
            qapp.processEvents()
            image = QImage(widget.size(), QImage.Format.Format_ARGB32)
            image.fill(Qt.GlobalColor.transparent)
            widget.render(
                image, QPoint(0, 0), QRegion(), QWidget.RenderFlag.DrawChildren
            )
            centre = image.pixelColor(widget.width() // 2, widget.height() // 2).alpha()
            assert centre == 255
            assert image.pixelColor(0, 0).alpha() < centre
    finally:
        for widget in widgets:
            widget.deleteLater()


@pytest.mark.parametrize("factor", [1.0, 1.25, 1.5])
def test_inspector_preview_well_matches_pre_refactor_qt_rounded_rect(factor):
    from sli_ui_toolkit.ui.inspector.code.preview import _PANEL_RADIUS, _PanelWell
    from sli_ui_toolkit.ui.managers.ui_scale import scaled_px

    UiScale.get_instance().set_factor(factor)
    well = _PanelWell()
    try:
        well.resize(40, 30)
        well.set_fill_color(QColor("#336699"))
        current = QImage(well.size(), QImage.Format.Format_ARGB32)
        current.fill(Qt.GlobalColor.transparent)
        well.render(current)

        radius = float(scaled_px(_PANEL_RADIUS))
        reference = QImage(40, 30, QImage.Format.Format_ARGB32)
        reference.fill(Qt.GlobalColor.transparent)
        qt = QPainterPath()
        qt.addRoundedRect(QRectF(0, 0, 40, 30), radius, radius)
        painter = QPainter(reference)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#336699"))
            painter.drawPath(qt)
        finally:
            painter.end()
        assert bytes(current.constBits()) == bytes(reference.constBits())
    finally:
        well.deleteLater()


def test_rounded_window_path_matches_pre_refactor_csd_path():
    for rect, radius, squared in [
        (QRectF(0, 0, 200, 80), 12.0, False),
        (QRectF(0, 0, 200, 80), 12.0, True),
        (QRectF(0, 0, 40, 30), 60.0, False),
    ]:
        current = rounded_window_path(rect, radius=radius, squared=squared)
        r = (
            0.0
            if squared
            else max(0.0, min(radius, rect.width() * 0.5, rect.height() * 0.5))
        )
        reference = QPainterPath()
        if r <= 0.0:
            reference.addRect(rect)
        else:
            reference.addRoundedRect(rect, r, r)
        assert current.boundingRect() == reference.boundingRect()
        assert bytes(_render_path(current, (210, 90)).constBits()) == bytes(
            _render_path(reference, (210, 90)).constBits()
        )


# -- AST ratchet ------------------------------------------------------------


class Finding(NamedTuple):
    path: str
    lineno: int
    function: str
    rule: str
    reason: str


#: Every exempt site in the package: ``(relative path, function) -> reason``.
#: Shrink-only: removing a site from the code without deleting its entry fails.
ROUNDED_CLEANUP_ALLOWLIST: dict[tuple[str, str], str] = {
    (
        "ui/widgets/helpers/paint_contract.py",
        "set_rounded_clip",
    ): "canonical helper is the sole setClipPath owner",
    (
        "ui/widgets/atomic/progress_bar.py",
        "_track_rect",
    ): "fill-clip half-pixel inset (no pen), not a centred stroke",
    (
        "ui/widgets/atomic/switch.py",
        "paintEvent",
    ): "fill-clip half-pixel inset on the switch track (no pen), not a centred stroke",
    (
        "ui/widgets/composite/toast/progress_bar.py",
        "paintEvent",
    ): "fill-clip half-pixel inset (no pen), not a centred stroke",
    (
        "ui/widgets/composite/top_tab_bar/bar.py",
        "_paint_painted_tab",
    ): "scalar focus-ring corner-radius inset derived from ring thickness; no QRectF stroke inset",
}

_RULES = ("raw-add-rounded-rect", "direct-set-clip-path", "manual-crisp-inset")


def _call_name(node: ast.Call) -> str:
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    if isinstance(node.func, ast.Name):
        return node.func.id
    return ""


def _number(node: ast.AST, constants: dict[str, float] | None = None) -> float | None:
    if (
        isinstance(node, ast.Constant)
        and isinstance(node.value, (int, float))
        and not isinstance(node.value, bool)
    ):
        return float(node.value)
    if isinstance(node, ast.Name) and constants is not None:
        return constants.get(node.id)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        value = _number(node.operand, constants)
        return -value if value is not None else None
    return None


def _numeric_constants(tree: ast.AST) -> dict[str, float]:
    """Resolve names bound once to a plain numeric literal (module/class/local).

    Deliberately conservative: computed values, reassigned or shadowed names,
    parameters, loop/with/except targets and imports are excluded, so a name
    that changes value at runtime is never mistaken for a fixed half-pen factor.
    """
    numeric: dict[str, float] = {}
    ambiguous: set[str] = set()

    def _drop(name: str) -> None:
        numeric.pop(name, None)
        ambiguous.add(name)

    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            value = None if isinstance(node, ast.AugAssign) else _number(node.value)
            for target in targets:
                for sub in ast.walk(target):
                    if not isinstance(sub, ast.Name):
                        continue
                    if value is not None and sub.id not in numeric and sub.id not in ambiguous:
                        numeric[sub.id] = value
                    else:
                        _drop(sub.id)
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            for sub in ast.walk(node.target):
                if isinstance(sub, ast.Name):
                    _drop(sub.id)
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                if item.optional_vars is not None:
                    for sub in ast.walk(item.optional_vars):
                        if isinstance(sub, ast.Name):
                            _drop(sub.id)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            _drop(node.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            _drop(node.name)
            args = node.args if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else None
            if args is not None:
                for arg in [
                    *args.posonlyargs,
                    *args.args,
                    *args.kwonlyargs,
                    *([args.vararg] if args.vararg else []),
                    *([args.kwarg] if args.kwarg else []),
                ]:
                    _drop(arg.arg)
        elif isinstance(node, ast.arg):
            _drop(node.arg)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                _drop(alias.asname or alias.name.split(".")[0])
    return numeric


def _is_half_pen_adjusted(node: ast.Call, constants: dict[str, float]) -> bool:
    return _call_name(node) == "adjusted" and len(node.args) == 4 and [
        _number(arg, constants) for arg in node.args
    ] == [0.5, 0.5, -0.5, -0.5]


def _is_half_pen_qrectf(node: ast.Call, constants: dict[str, float]) -> bool:
    if _call_name(node) != "QRectF" or len(node.args) != 4:
        return False
    if _number(node.args[0], constants) != 0.5 or _number(node.args[1], constants) != 0.5:
        return False
    for arg in (node.args[2], node.args[3]):
        if not (
            isinstance(arg, ast.BinOp)
            and isinstance(arg.op, ast.Sub)
            and _number(arg.right, constants) == 1.0
        ):
            return False
    return True


def _is_manual_inset_assignment(node: ast.Assign, constants: dict[str, float]) -> bool:
    if len(node.targets) != 1 or not isinstance(node.targets[0], ast.Name):
        return False
    if "inset" not in node.targets[0].id.lower():
        return False
    value = node.value
    if not (
        isinstance(value, ast.BinOp)
        and isinstance(value.op, ast.Mult)
        and (_number(value.left, constants) == 0.5 or _number(value.right, constants) == 0.5)
    ):
        return False
    other = value.right if _number(value.left, constants) == 0.5 else value.left
    return _number(other, constants) is None and not isinstance(other, ast.Constant)


def _detect(
    tree: ast.AST, rule: str, constants: dict[str, float] | None = None
) -> list[tuple[int, str, str]]:
    if constants is None:
        constants = _numeric_constants(tree)
    findings: list[tuple[int, str, str]] = []
    for function in ast.walk(tree):
        if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for node in ast.walk(function):
            if rule == "manual-crisp-inset" and isinstance(node, ast.Assign):
                if _is_manual_inset_assignment(node, constants):
                    findings.append(
                        (node.lineno, function.name, "manual half-pen inset formula")
                    )
                continue
            if not isinstance(node, ast.Call):
                continue
            if rule == "raw-add-rounded-rect" and _call_name(node) == "addRoundedRect":
                findings.append(
                    (node.lineno, function.name, "raw QPainterPath.addRoundedRect")
                )
            elif rule == "direct-set-clip-path" and _call_name(node) == "setClipPath":
                findings.append((node.lineno, function.name, "direct setClipPath"))
            elif rule == "manual-crisp-inset" and (
                _is_half_pen_adjusted(node, constants)
                or _is_half_pen_qrectf(node, constants)
            ):
                findings.append(
                    (node.lineno, function.name, "manual half-pen stroke inset")
                )
    return findings


def _scan_tree(rule: str) -> list[Finding]:
    out: list[Finding] = []
    for path in sorted(_PACKAGE_ROOT.rglob("*.py")):
        rel = path.relative_to(_PACKAGE_ROOT).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for lineno, function, reason in _detect(tree, rule):
            out.append(Finding(rel, lineno, function, rule, reason))
    return out


def _raw_tree_findings() -> list[Finding]:
    return [finding for rule in _RULES for finding in _scan_tree(rule)]


def _gate_findings(
    allowlist: dict[tuple[str, str], str] = ROUNDED_CLEANUP_ALLOWLIST,
) -> list[Finding]:
    return [
        finding
        for finding in _raw_tree_findings()
        if (finding.path, finding.function) not in allowlist
    ]


def _stale_entries(
    allowlist: dict[tuple[str, str], str] = ROUNDED_CLEANUP_ALLOWLIST,
) -> list[tuple[str, str]]:
    live = {(item.path, item.function) for item in _raw_tree_findings()}
    return sorted(set(allowlist) - live)


_BASE_SNIPPETS = {
    "raw-add-rounded-rect": """
def _rounded_rect_path(rect, radius):
    path = QPainterPath()
    if rect.width() > 0 and rect.height() > 0:
        path.addRoundedRect(rect, radius, radius)
    return path
""",
    "direct-set-clip-path": """
def draw(self, ctx, tm):
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    clip = rounded_rect_path(QRectF(dest), radii)
    p.setClipPath(clip, Qt.ClipOperation.IntersectClip)
""",
    "manual-crisp-inset": """
def paintEvent(self, event):
    rounded = QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5)
    rect = QRectF(0.5, 0.5, widget.width() - 1.0, widget.height() - 1.0)
    inset = thickness * 0.5
""",
}

_FIXED_SNIPPETS = {
    "raw-add-rounded-rect": """
def paint(painter, rect, radius):
    path = rounded_rect_path(rect, (radius,) * 4)
    painter.drawPath(path)
""",
    "direct-set-clip-path": """
def paint(painter, path):
    set_rounded_clip(painter, path, operation=Qt.ClipOperation.IntersectClip)
""",
    "manual-crisp-inset": """
def paint(painter, rect):
    stroke_rect = crisp_stroke_rect(rect, 1.0)
    ring = crisp_stroke_rect(QRectF(0, 0, 40, 30), 1.0)
""",
}


@pytest.mark.parametrize(
    "rule",
    _RULES,
    ids=[
        "underline_painter._rounded_rect_path",
        "buttons.content.draw",
        "custom_line_edit_and_tab_button",
    ],
)
def test_detectors_are_red_on_base_commit_patterns_and_green_on_canonical_code(rule):
    assert _detect(ast.parse(_BASE_SNIPPETS[rule]), rule), (
        f"{rule} is blind to the base-commit site"
    )
    assert not _detect(ast.parse(_FIXED_SNIPPETS[rule]), rule)


def test_no_unallowlisted_raw_rounded_paths_clips_or_manual_insets():
    live = {(item.path, item.function) for item in _raw_tree_findings()}
    assert live == set(ROUNDED_CLEANUP_ALLOWLIST), (
        "unallowlisted primitive duplication or stale exception entry:\n"
        f"unallowlisted={sorted(live - set(ROUNDED_CLEANUP_ALLOWLIST))}\n"
        f"stale={sorted(set(ROUNDED_CLEANUP_ALLOWLIST) - live)}"
    )
    assert all(reason.strip() for reason in ROUNDED_CLEANUP_ALLOWLIST.values())
    assert sum(1 for _ in _PACKAGE_ROOT.rglob("*.py")) > 50
    assert _gate_findings() == []
    assert _stale_entries() == []


def test_allowlist_is_shrink_only():
    one_entry = next(iter(ROUNDED_CLEANUP_ALLOWLIST))
    shrunk = dict(ROUNDED_CLEANUP_ALLOWLIST)
    del shrunk[one_entry]
    assert one_entry in {
        (item.path, item.function) for item in _gate_findings(shrunk)
    }
    assert _gate_findings() == []

    stale = dict(ROUNDED_CLEANUP_ALLOWLIST)
    stale[("ui/widgets/atomic/surface_panel.py", "paintEvent")] = "removed site"
    assert ("ui/widgets/atomic/surface_panel.py", "paintEvent") in _stale_entries(stale)
    assert _stale_entries() == []


_NAMED_CONSTANT_SNIPPETS = {
    "module": """
HALF = 0.5
INSET = 0.5
ONE = 1.0

def paintEvent(self, event):
    rounded = QRectF(rect).adjusted(INSET, INSET, -INSET, -INSET)
    rect = QRectF(HALF, HALF, widget.width() - ONE, widget.height() - ONE)
""",
    "class": """
class Widget:
    HALF = 0.5
    INSET = 0.5

    def paintEvent(self, event):
        ring = QRectF(rect).adjusted(HALF, HALF, -HALF, -HALF)
        inset = thickness * INSET
""",
    "local": """
def paintEvent(self, event):
    HALF = 0.5
    rect = QRectF(HALF, HALF, width - 1.0, height - 1.0)
    inset = thickness * HALF
""",
}

_NAMED_CONSTANT_BOUNDARY_SNIPPETS = {
    "parameter": """
HALF = 0.5

def paintEvent(self, HALF):
    return QRectF(rect).adjusted(HALF, HALF, -HALF, -HALF)
""",
    "computed": """
HALF = 1.0 / 2.0

def paintEvent(self, event):
    return QRectF(rect).adjusted(HALF, HALF, -HALF, -HALF)
""",
    "reassigned": """
HALF = 0.5

def paintEvent(self, event):
    HALF = scaled_px(1)
    return QRectF(rect).adjusted(HALF, HALF, -HALF, -HALF)
""",
}


def test_manual_inset_detector_resolves_named_numeric_constants():
    """Named half-pen factors are caught; computed/shadowed names stay out of scope.

    Boundary: only names with one plain numeric literal assignment (optionally
    unary minus) in the module, class or function body are resolved. Values
    computed at runtime, reassigned, or bound as parameters, loop/with/except
    targets or imports are deliberately left unresolved to avoid false positives.
    """
    for scope, source in _NAMED_CONSTANT_SNIPPETS.items():
        assert _detect(ast.parse(source), "manual-crisp-inset"), (
            f"named-constant manual inset missed in {scope} scope"
        )
    fixed = """
HALF = 0.5

def paint(painter, rect):
    stroke_rect = crisp_stroke_rect(rect, 1.0)
    margin = HALF * spacing
"""
    assert not _detect(ast.parse(fixed), "manual-crisp-inset")
    for boundary, source in _NAMED_CONSTANT_BOUNDARY_SNIPPETS.items():
        assert not _detect(ast.parse(source), "manual-crisp-inset"), boundary
