

def test_a_muted_chevron_is_drawn_paler_than_a_live_one(qapp):
    """The field's affordance can say \"not driving this value any more\" without disabling the combo.

    The app dims it when the user hand-edits a command the combos used to build (2026-12-10); the ink is the same
    colour at a lower alpha, so the chevron stays readable and the field stays usable.
    """
    from sli_ui_toolkit.palettes import FLUENT_DARK, FLUENT_LIGHT
    from sli_ui_toolkit.theme import ThemeManager

    from sli_ui_toolkit.widgets import ComboBox

    # The chevron's ink is a theme token; without palettes the probe paints a fallback that equals the field and the
    # comparison would be blind (measured: zero differing pixels with no palettes registered).
    manager = ThemeManager.get_instance()
    manager.register_palettes(light_palette=FLUENT_LIGHT, dark_palette=FLUENT_DARK)
    manager.set_theme("dark", qapp, await_ripples=False)

    combo = ComboBox()
    combo.addItems(["one", "two"])
    combo.resize(180, 34)
    combo.show()
    qapp.processEvents()

    live_image = combo.grab().toImage()
    combo.set_chevron_muted(True)
    qapp.processEvents()
    assert combo.chevron_muted() is True, "the flag did not stick"
    muted_image = combo.grab().toImage()

    changed = [
        (x, y)
        for x in range(live_image.width())
        for y in range(live_image.height())
        if live_image.pixelColor(x, y) != muted_image.pixelColor(x, y)
    ]
    assert changed, "muting the chevron changed no pixel - the flag is not read by the painter"
    background = live_image.pixelColor(3, 3).lightness()

    def contrast(image) -> int:
        return max(abs(image.pixelColor(x, y).lightness() - background) for x, y in changed)

    assert contrast(muted_image) < contrast(live_image), (
        f"a muted chevron ({contrast(muted_image)}) is not paler than a live one ({contrast(live_image)})")

    combo.set_chevron_muted(False)
    qapp.processEvents()
    assert combo.chevron_muted() is False
    combo.deleteLater()
