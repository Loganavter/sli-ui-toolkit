"""Rounded paint / AA / crisp-line contract (docs/dev/ROUNDED_AA_CONTRACT.md).

The behavioural probes cover the helpers and representative widgets; the AST
gates calibrate banned shapes on synthetic fragments and stay green on the
package tree.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager
from sli_ui_toolkit.managers import UiScale
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.atomic.focus_ring import paint_focus_ring
from sli_ui_toolkit.ui.widgets.helpers.paint_contract import (
    crisp_stroke_rect,
    ensure_antialiasing,
    hairline_rect,
    rounded_rect_path,
    scaled_corner_radii,
    scaled_radius,
    set_rounded_clip,
)
from sli_ui_toolkit.widgets import (
    SurfacePanel,
    hairline_rect as public_hairline_rect,
    scaled_corner_radii as public_scaled_corner_radii,
    scaled_radius as public_scaled_radius,
)

_REPO_ROOT = Path(__file__).resolve().parent.parent
_PACKAGE_ROOT = _REPO_ROOT / "src" / "sli_ui_toolkit"


@pytest.fixture(autouse=True)
def _reset_ui_scale():
    saved = UiScale.get_instance().factor()
    yield
    UiScale.get_instance().set_factor(saved)


@pytest.fixture
def _theme(qapp):
    manager = ThemeManager.get_instance()
    manager.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    manager.set_theme("light", qapp, await_ripples=False)
    qapp.processEvents()
    return manager


class _RingHost(QWidget):
    _keyboard_focus = True

    def hasFocus(self) -> bool:  # noqa: N802 - Qt API
        return True


# -- helpers: AA + scaled radii + crisp geometry ----------------------------


def test_set_rounded_clip_enables_antialiasing_and_renders_partial_corner_pixels():
    image = QImage(40, 40, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        path = rounded_rect_path(QRectF(0, 0, 40, 40), (12, 12, 12, 12))
        set_rounded_clip(painter, path)
        assert painter.renderHints() & QPainter.RenderHint.Antialiasing
        painter.fillRect(0, 0, 40, 40, QColor(255, 0, 0))
    finally:
        painter.end()

    assert image.pixelColor(0, 0).alpha() == 0
    assert image.pixelColor(20, 20).alpha() == 255
    alphas = {image.pixelColor(x, y).alpha() for x in range(12) for y in range(12)}
    assert any(0 < alpha < 255 for alpha in alphas), "rounded clip corner has no AA coverage"


def test_ensure_antialiasing_sets_the_hint():
    image = QImage(4, 4, QImage.Format.Format_ARGB32)
    painter = QPainter(image)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        ensure_antialiasing(painter)
        assert painter.renderHints() & QPainter.RenderHint.Antialiasing
    finally:
        painter.end()


def test_representative_widget_focus_ring_paints_aa_corner_pixels(_theme):
    widget = _RingHost()
    widget.resize(80, 60)
    image = QImage(80, 60, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        assert paint_focus_ring(widget, painter, corner_radius=12)
    finally:
        painter.end()
    partial = any(
        0 < image.pixelColor(x, y).alpha() < 255
        for y in range(12)
        for x in range(12)
    )
    assert partial, "focus ring arc must be antialiased"


def test_representative_surface_panel_paints_aa_corners(_theme):
    panel = SurfacePanel(background_token="surface.list", radius=8)
    panel.resize(40, 30)
    image = QImage(40, 30, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    panel.render(image)
    assert image.pixelColor(0, 0).alpha() == 0
    assert image.pixelColor(20, 15).alpha() == 255
    partial = any(
        0 < image.pixelColor(x, y).alpha() < 255
        for y in range(8)
        for x in range(8)
    )
    assert partial, "SurfacePanel rounded corner must be antialiased"


def test_scaled_radius_and_corner_radii_follow_uiscale_and_keep_zero():
    assert public_scaled_radius is scaled_radius
    assert public_scaled_corner_radii is scaled_corner_radii
    assert public_hairline_rect is hairline_rect
    scale = UiScale.get_instance()
    for factor in (1.0, 1.25, 1.5, 2.0):
        scale.set_factor(factor)
        assert scaled_radius(8) == scaled_px(8)
        assert scaled_radius(0) == 0
        assert scaled_radius(-4) == 0
        assert scaled_corner_radii((0, 8, 0, 12)) == (
            0,
            scaled_px(8),
            0,
            scaled_px(12),
        )
    assert scaled_radius(8, factor=1.25) == 10
    assert scaled_corner_radii((0, 8, 0, 6), factor=2.0) == (0, 16, 0, 12)
    assert scaled_radius(0, factor=2.0) == 0


def test_surface_panel_radius_scales_at_paint_time(_theme, qapp):
    scale = UiScale.get_instance()

    def corner_pixel_alpha() -> int:
        panel = SurfacePanel(background_token="surface.list", radius=8)
        panel.resize(40, 30)
        image = QImage(40, 30, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        panel.render(image)
        return image.pixelColor(3, 3).alpha()

    scale.set_factor(1.0)
    alpha_at_1x = corner_pixel_alpha()
    scale.set_factor(2.0)
    alpha_at_2x = corner_pixel_alpha()
    assert alpha_at_1x > 200
    assert alpha_at_2x < 50


@pytest.mark.parametrize("dpr", [1.0, 1.25, 1.5, 2.0])
@pytest.mark.parametrize("vertical", [True, False], ids=["vertical", "horizontal"])
def test_hairline_rect_paints_exactly_one_crisp_device_pixel(dpr, vertical):
    width, height = (8.0, 20.0) if vertical else (20.0, 8.0)
    image = QImage(
        int(round(width * dpr)),
        int(round(height * dpr)),
        QImage.Format.Format_ARGB32,
    )
    image.fill(Qt.GlobalColor.transparent)
    image.setDevicePixelRatio(dpr)
    painter = QPainter(image)
    try:
        rect = hairline_rect(
            extents=width if vertical else height,
            length=height if vertical else width,
            dpr=dpr,
            vertical=vertical,
        )
        painter.fillRect(rect, QColor(255, 255, 255, 255))
    finally:
        painter.end()

    if vertical:
        cells = [
            x
            for x in range(image.width())
            if any(image.pixelColor(x, y).alpha() > 0 for y in range(image.height()))
        ]
        assert len(cells) == 1, f"expected one device column at DPR {dpr}: {cells}"
        assert {
            image.pixelColor(cells[0], y).alpha()
            for y in range(image.height())
        } == {255}
    else:
        cells = [
            y
            for y in range(image.height())
            if any(image.pixelColor(x, y).alpha() > 0 for x in range(image.width()))
        ]
        assert len(cells) == 1, f"expected one device row at DPR {dpr}: {cells}"
        assert {
            image.pixelColor(x, cells[0]).alpha()
            for x in range(image.width())
        } == {255}


def test_crisp_stroke_rect_insets_by_half_the_pen_width():
    rect = QRectF(0, 0, 40, 30)
    assert crisp_stroke_rect(rect, 1.0) == QRectF(0.5, 0.5, 39.0, 29.0)
    assert crisp_stroke_rect(rect, 2.0) == QRectF(1.0, 1.0, 38.0, 28.0)
    assert crisp_stroke_rect(rect, 0.0) == rect


# -- static AST gates -------------------------------------------------------


def _call_name(node: ast.Call) -> str:
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    if isinstance(node.func, ast.Name):
        return node.func.id
    return ""


def _aa_lines(node: ast.AST) -> list[int]:
    lines: list[int] = []
    for child in ast.walk(node):
        if not isinstance(child, ast.Call):
            continue
        name = _call_name(child)
        if name == "ensure_antialiasing":
            lines.append(child.lineno)
        elif name == "setRenderHint" and "Antialiasing" in ast.unparse(child):
            lines.append(child.lineno)
    return lines


def _detect_rounded_clip_without_aa(tree: ast.AST) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        aa = _aa_lines(node)
        for child in ast.walk(node):
            if isinstance(child, ast.Call) and _call_name(child) == "setClipPath":
                if not any(line <= child.lineno for line in aa):
                    findings.append(
                        (
                            child.lineno,
                            node.name,
                            "setClipPath without Antialiasing before the clip",
                        )
                    )
    return findings


def _detect_rounded_draw_without_aa(tree: ast.AST) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        draws = [
            child
            for child in ast.walk(node)
            if isinstance(child, ast.Call)
            and _call_name(child) in ("drawRoundedRect", "drawPath")
        ]
        if draws and not _aa_lines(node):
            findings.append(
                (
                    draws[0].lineno,
                    node.name,
                    "rounded drawPath/drawRoundedRect without Antialiasing",
                )
            )
    return findings


def _detect_raw_radius_in_rounded_draw(tree: ast.AST) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if _call_name(node) not in ("drawRoundedRect", "addRoundedRect"):
            continue
        if len(node.args) < 2:
            continue
        radius = node.args[1]
        if (
            isinstance(radius, ast.Constant)
            and isinstance(radius.value, (int, float))
            and not isinstance(radius.value, bool)
            and radius.value > 2
        ):
            findings.append(
                (node.lineno, "rounded-draw", f"raw design-radius literal {radius.value!r}")
            )
        elif (
            isinstance(radius, ast.Attribute)
            and radius.attr.isupper()
            and "RADIUS" in radius.attr
        ):
            findings.append(
                (
                    node.lineno,
                    "rounded-draw",
                    f"raw design-radius constant {ast.unparse(radius)}",
                )
            )
        elif (
            isinstance(radius, ast.Name)
            and radius.id.isupper()
            and "RADIUS" in radius.id
        ):
            findings.append(
                (node.lineno, "rounded-draw", f"raw design-radius constant {radius.id}")
            )
    return findings


def _detect_multiple_effects_in_class(tree: ast.AST) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        attachments: list[int] = []
        for child in ast.walk(node):
            if not (
                isinstance(child, ast.Call)
                and isinstance(child.func, ast.Attribute)
                and child.func.attr == "setGraphicsEffect"
            ):
                continue
            arg = child.args[0] if child.args else None
            if isinstance(arg, ast.Constant) and arg.value is None:
                continue
            attachments.append(child.lineno)
        if len(attachments) > 1:
            findings.append(
                (
                    attachments[1],
                    node.name,
                    f"class attaches {len(attachments)} graphics effects",
                )
            )
    return findings


def _detect_set_mask(tree: ast.AST) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for child in ast.walk(node):
            if isinstance(child, ast.Call) and _call_name(child) == "setMask":
                findings.append(
                    (child.lineno, node.name, "setMask on a widget")
                )
    return findings


_MASK_ALLOWLIST: dict[tuple[str, str], str] = {
    (
        "ui/windows/rounded_body.py",
        "mask_widget_to_rounded_path",
    ): "opaque-child CSD corner contract (rule D): masks only children behind an AA-painted shell",
    (
        "ui/widgets/composite/deck/deck.py",
        "_clip_picture",
    ): "host-owned child preview; opts out when the child paints its own AA corners",
    (
        "ui/widgets/composite/deck/deck.py",
        "_show_panel_snapshot",
    ): "deck transient frame workaround: masks the live scroller while the snapshot paints",
    (
        "ui/widgets/composite/deck/deck.py",
        "_apply_blend_mask",
    ): "deck transient frame workaround: masks the live frame/snapshot during morph",
}


def _scan_tree(detector):
    out = []
    for path in sorted(_PACKAGE_ROOT.rglob("*.py")):
        rel = path.relative_to(_PACKAGE_ROOT).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for lineno, function, reason in detector(tree):
            out.append((rel, lineno, function, reason))
    return out


def _scan_source(source: str):
    return ast.parse(source)


def test_rounded_clip_without_aa_detector_red_on_fixture_green_on_tree():
    bad = """
def paint(painter, path):
    painter.setClipPath(path)
"""
    fixed = """
def paint(painter, path):
    ensure_antialiasing(painter)
    painter.setClipPath(path)

def paint2(painter, path):
    set_rounded_clip(painter, path)
"""
    assert _detect_rounded_clip_without_aa(_scan_source(bad))
    assert not _detect_rounded_clip_without_aa(_scan_source(fixed))
    assert _scan_tree(_detect_rounded_clip_without_aa) == []


def test_rounded_draw_without_aa_detector_red_on_fixture_green_on_tree():
    bad = """
def paint(painter, path):
    painter.drawPath(path)
"""
    fixed = """
def paint(painter, path):
    ensure_antialiasing(painter)
    painter.drawPath(path)
"""
    assert _detect_rounded_draw_without_aa(_scan_source(bad))
    assert not _detect_rounded_draw_without_aa(_scan_source(fixed))
    assert _scan_tree(_detect_rounded_draw_without_aa) == []


def test_raw_design_radius_detector_red_on_fixture_green_on_tree():
    bad_literal = """
def paint(painter, rect):
    painter.drawRoundedRect(rect, 10, 10)
"""
    bad_constant = """
def paint(painter, rect):
    painter.drawRoundedRect(rect, PANEL_RADIUS, PANEL_RADIUS)
"""
    fixed = """
def paint(painter, rect):
    radius = scaled_radius(8)
    painter.drawRoundedRect(rect, radius, radius)
    painter.addRoundedRect(rect, scaled_px(PANEL_RADIUS), scaled_px(PANEL_RADIUS))
"""
    assert _detect_raw_radius_in_rounded_draw(_scan_source(bad_literal))
    assert _detect_raw_radius_in_rounded_draw(_scan_source(bad_constant))
    assert not _detect_raw_radius_in_rounded_draw(_scan_source(fixed))
    assert _scan_tree(_detect_raw_radius_in_rounded_draw) == []


def test_multiple_graphics_effects_detector_red_on_fixture_green_on_tree():
    bad = """
class Shell(QWidget):
    def __init__(self):
        self.container.setGraphicsEffect(RoundedClipEffect(8, self))
        self.setGraphicsEffect(QGraphicsOpacityEffect(self))
"""
    fixed = """
class Shell(QWidget):
    def __init__(self):
        self.container.setGraphicsEffect(RoundedClipEffect(8, self))
    def release(self):
        self.setGraphicsEffect(None)
"""
    assert _detect_multiple_effects_in_class(_scan_source(bad))
    assert not _detect_multiple_effects_in_class(_scan_source(fixed))
    assert _scan_tree(_detect_multiple_effects_in_class) == []


def test_set_mask_detector_is_red_on_fixture_and_allowlist_is_shrink_only():
    bad = """
def apply_mask(widget, region):
    widget.setMask(region)
"""
    fixed = """
def apply_mask(widget, path):
    mask_widget_to_rounded_path(widget, path)
"""
    assert _detect_set_mask(_scan_source(bad))
    assert not _detect_set_mask(_scan_source(fixed))

    findings = _scan_tree(_detect_set_mask)
    live = {(rel, function) for rel, _line, function, _reason in findings}
    assert live == set(_MASK_ALLOWLIST), (
        "unallowlisted setMask sites or stale allowlist entries:\n"
        f"unallowlisted={sorted(live - set(_MASK_ALLOWLIST))}\n"
        f"stale={sorted(set(_MASK_ALLOWLIST) - live)}"
    )
    assert all(reason.strip() for reason in _MASK_ALLOWLIST.values())


def test_toolkit_preview_well_has_no_binary_mask_and_paints_aa_corners(_theme):
    from sli_ui_toolkit.ui.inspector.code.preview import _PanelWell

    well = _PanelWell()
    well.resize(40, 30)
    well.set_fill_color(QColor("#336699"))
    image = QImage(40, 30, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    well.render(image)
    assert well.mask().isEmpty()
    partial = any(
        0 < image.pixelColor(x, y).alpha() < 255
        for y in range(8)
        for x in range(8)
    )
    assert partial, "preview shelf well must keep AA corners"
    well.deleteLater()


def test_toolkit_flyout_has_one_sanctioned_rounded_clip_effect(_theme):
    from sli_ui_toolkit.ui.widgets.composite.base_flyout import BaseFlyout
    from sli_ui_toolkit.ui.widgets.helpers import RoundedClipEffect

    host = QWidget()
    host.resize(240, 180)
    flyout = BaseFlyout(host, attach_overlay=False)
    try:
        assert isinstance(flyout.container.graphicsEffect(), RoundedClipEffect)
        assert flyout.graphicsEffect() is None
        assert flyout.container.graphicsEffect().radius() == scaled_radius(
            BaseFlyout.CONTENT_RADIUS
        )
    finally:
        host.deleteLater()
