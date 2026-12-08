"""Host-run audit tooling: the UI diff and the keyboard-graph probe.

Nothing under this package is imported by ``sli_ui_toolkit.widgets`` or
``sli_ui_toolkit.ui``: these modules drive a *running* host window
(``nav_probe``) or compare two captured builds of one (``ui_compare`` and its
CLI, ``ui_diff``), so the runtime UI pays nothing for them.

- ``ui_compare`` / ``ui_diff`` compare two builds of the same interface: a
  page-level pixel summary and a per-widget verdict (geometry, text, state,
  visibility, icon presence, font size, painted colours, ink share).
  Requires ``numpy`` and, when comparing images, either ``cv2`` or ``Pillow``
  (``pip install sli-ui-toolkit[devtools]``).
- ``nav_probe`` presses real keys on a host window and classifies every
  landing against the navigation contract in ``docs/dev/NAVIGATION.md``.

Both tools are host-agnostic: page names, per-page tolerances, the navigation
map and the scenarios stay in the host application and arrive as data.
"""
