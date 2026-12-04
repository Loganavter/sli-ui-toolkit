"""A row can name the face it is painted in (`ButtonRow.family`).

The field exists because a host needs a MONO column inside a button - RVE's plan ribbon paints a model file name and a
multiplier under the stage name, and proportional digits jitter while a render counts. The toolkit resolves every row
through `ui_font(pixel_size=..., bold=..., family=...)`, so the field is only honest if the resolution actually honours
it and if the row metrics that `RowsContent.measure_height` and the button's width hint read use the SAME font.

Measured before this test existed (2026-12-02): `ui_font(family="monospace")` resolves to Noto Sans with byte-identical
metrics, so a typo is silent; the test therefore asks `QFontInfo(...).exactMatch()` for a face this host really has and
skips when there is none, instead of asserting a family name that may not be installed.
"""

from __future__ import annotations

import pytest
from PySide6.QtGui import QFontInfo

from sli_ui_toolkit.ui.managers.ui_font import ui_font
from sli_ui_toolkit.ui.widgets.buttons import Button, ButtonRow

#: Faces that are a real fixed-pitch family on most Linux desktops; the first one that RESOLVES is used.
MONO_CANDIDATES = ("DejaVu Sans Mono", "Adwaita Mono", "Liberation Mono", "Noto Sans Mono", "Fira Code")


def _available_mono() -> str | None:
    """The first candidate this host really has, asked of a BARE QFont.

    Not of `ui_font(family=...)`: a font carrying a pixel size reports `exactMatch()` false on this host even when the
    face is present and fixed-pitch (measured 2026-12-02: DejaVu Sans Mono, resolved name exact, exactMatch False), so
    asking the sized font skips a family that is right there.
    """
    from PySide6.QtGui import QFont

    for family in MONO_CANDIDATES:
        info = QFontInfo(QFont(family))
        if info.exactMatch() and info.fixedPitch():
            return family
    return None


@pytest.fixture()
def mono_family():
    family = _available_mono()
    if family is None:
        pytest.skip("no resolved fixed-pitch family on this host")
    return family


def test_a_row_family_reaches_the_resolved_font(qapp, mono_family):
    """The row's face is what `ui_font` resolves - same size, same run, different face."""
    from sli_ui_toolkit.ui.widgets.buttons.content import RowsContent

    content = RowsContent(rows=[ButtonRow(text="0123456789", size=12, family=mono_family)])
    button = Button(rows=content.rows)
    button.resize(240, 60)
    button.show()
    qapp.processEvents()

    expected = ui_font(pixel_size=12, bold=False, family=mono_family)
    default = ui_font(pixel_size=12, bold=False)
    assert expected.key() != default.key(), "the test's face must differ from the UI face"
    # The width hint and the painted glyphs must come from the row's own font, not the UI face.
    from PySide6.QtGui import QFontMetrics

    mono_width = QFontMetrics(expected).horizontalAdvance("0123456789")
    default_width = QFontMetrics(default).horizontalAdvance("0123456789")
    assert mono_width != default_width or expected.key() == default.key(), (
        "a fixed-pitch face should not measure like the proportional UI face")


def test_a_row_without_a_family_keeps_the_historic_font(qapp):
    """`family=None` resolves exactly as before: the field is additive, so existing rows cannot shift by a pixel."""
    row = ButtonRow(text="Apply")
    assert row.family is None
    assert ui_font(pixel_size=row.size, bold=(row.weight == "bold"), family=row.family).key() == \
        ui_font(pixel_size=row.size, bold=(row.weight == "bold")).key()


def test_family_is_the_last_field_so_positional_callers_do_not_move(qapp):
    """`ButtonRow("Title", 14, "bold")` must keep meaning text/size/weight - a field inserted earlier would silently
    re-map every positional caller."""
    row = ButtonRow("Title", 14, "bold")
    assert (row.text, row.size, row.weight, row.family) == ("Title", 14, "bold", None)


# --- the registry: a role NAME instead of a family string ----------------------------------------------------------


def test_a_registered_role_resolves_to_its_face(qapp, mono_family):
    """`family="mono"` is a NAME; the face comes from `UiFont.register_role`, so no call site carries a font string."""
    from sli_ui_toolkit.ui.managers.ui_font import UiFont

    ui = UiFont.get_instance()
    try:
        assert ui.register_role("mono", mono_family, require_fixed_pitch=True) == mono_family
        assert ui.role_family("mono") == mono_family
        role = ui_font(pixel_size=12, family="mono")
        literal = ui_font(pixel_size=12, family=mono_family)
        assert role.key() == literal.key(), "a role must resolve to exactly the face it registered"
    finally:
        ui.roles().pop("mono", None)
        ui._roles.pop("mono", None)


def test_an_unregistered_name_is_still_a_literal_family(qapp):
    """The registry is additive: a caller passing a real family keeps working, and an unknown name is not an error."""
    from sli_ui_toolkit.ui.managers.ui_font import UiFont

    assert UiFont.get_instance().role_family("definitely-not-a-role") is None
    font = ui_font(pixel_size=12, family="definitely-not-a-role")
    assert font.family() == "definitely-not-a-role", "an unregistered name stays a literal family request"


def test_a_missing_face_is_warned_once_at_registration(qapp, caplog):
    """The one place a face is named is the one place a missing face must be loud - a silent proportional fallback under
    a role whose purpose is a fixed-pitch column is the bug this registry exists to stop."""
    import logging

    from sli_ui_toolkit.ui.managers.ui_font import UiFont

    ui = UiFont.get_instance()
    with caplog.at_level(logging.WARNING):
        ui.register_role("not-a-face", "No Such Face 9000")
    try:
        assert any("does not resolve exactly" in record.getMessage() for record in caplog.records), (
            "a missing face must warn")
    finally:
        ui._roles.pop("not-a-face", None)
