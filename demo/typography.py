"""Explicit demo type scale.

Every gallery page pulls its text sizes from here so a page title, section
heading, body copy and caption keep the same relationship across all 14 pages
and both themes. Card captions are painted by ``CustomGroupWidget`` and take
their size from the toolkit's own card typography.
"""

from __future__ import annotations

PAGE_TITLE = 22
PAGE_SUBTITLE = 12
SECTION = 15
BODY = 12
DESCRIPTION = 11
CAPTION = 11
NAV = 12
CHART_LABEL = 14
CHART_CENTER_SCALE = 2.0

__all__ = [
    "PAGE_TITLE",
    "PAGE_SUBTITLE",
    "SECTION",
    "BODY",
    "DESCRIPTION",
    "CAPTION",
    "NAV",
    "CHART_LABEL",
    "CHART_CENTER_SCALE",
]
