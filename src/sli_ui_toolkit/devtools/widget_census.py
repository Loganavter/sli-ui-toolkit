"""Widget-tree census helpers for the toolkit widget-count refactor.

The splitter/row work cares about how many child QWidgets a control creates and
which classes own them. These helpers are pure read-only walks: no Qt event
loop, no painting, no host assumptions. They are imported by tests and audit
scripts; ``sli_ui_toolkit.widgets`` never imports this module.
"""

from __future__ import annotations

from collections import Counter
from typing import Iterable

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QLayout, QWidget

__all__ = [
    "assert_no_child_types",
    "child_widgets",
    "class_counts",
    "census",
    "walk_widgets",
]


def walk_widgets(root: QWidget) -> Iterable[QWidget]:
    """Yield ``root`` and every descendant QWidget in stable child order."""
    yield root
    for child in root.children():
        if isinstance(child, QWidget):
            yield from walk_widgets(child)


def child_widgets(root: QWidget, *, recursive: bool = True) -> list[QWidget]:
    """Descendant widgets under *root* (excluding root itself)."""
    children = [
        child
        for child in root.children()
        if isinstance(child, QWidget)
    ]
    if not recursive:
        return children
    out: list[QWidget] = []
    for child in children:
        out.extend(walk_widgets(child))
    return out


def class_counts(root: QWidget, *, include_root: bool = False) -> dict[str, int]:
    """Count widgets by class name; root is excluded unless *include_root*."""
    widgets = walk_widgets(root)
    if not include_root:
        widgets = (w for w in widgets if w is not root)
    return dict(Counter(type(w).__name__ for w in widgets))


def census(root: QWidget) -> dict:
    """Return the widget/layout census of a widget tree.

    ``total_widgets`` excludes *root* (the audit counts a widget's children);
    ``visible`` counts descendants for which ``isVisible()`` is true;
    ``layouts`` counts descendant QLayout objects only.
    """
    widgets = child_widgets(root)
    layouts = [obj for obj in root.findChildren(QObject) if isinstance(obj, QLayout)]
    return {
        "total_widgets": len(widgets),
        "visible": sum(1 for widget in widgets if widget.isVisible()),
        "layouts": len(layouts),
        "by_class": class_counts(root),
    }


def assert_no_child_types(root: QWidget, *types: type, recursive: bool = True) -> None:
    """Fail with the matching child names if any child has one of *types*.

    The structural assertion shared by the widget-count wave tests. It names
    the offending objectName/class so a regression shows which control grew
    back the wrapper rather than only reporting a count.
    """
    if not types:
        return
    found = [
        f"{type(child).__name__}#{child.objectName()}"
        for child in child_widgets(root, recursive=recursive)
        if isinstance(child, types)
    ]
    if found:
        raise AssertionError(
            f"{type(root).__name__}#{root.objectName()} owns unexpected child "
            f"widget(s): {', '.join(sorted(found))}"
        )
