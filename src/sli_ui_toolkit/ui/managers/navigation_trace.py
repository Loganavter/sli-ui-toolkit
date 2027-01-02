"""Structured navigation diagnostics helpers.

Every helper returns plain JSON-serializable values (no Qt objects) so traces
can be logged, copied to listeners and exposed to hosts without sharing live
widgets.  The frozen shape of key/click/focus traces is documented in
``docs/dev/NAVIGATION.md`` (Diagnostics).
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

import shiboken6
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QWidget

TRACE_PREFIX = "[nav-trace]"
MAX_CANDIDATES = 12
TRACE_VERSION = 1
_MAX_LINE = 1000


def _valid_widget(widget: object) -> bool:
    if not isinstance(widget, QWidget):
        return False
    try:
        return bool(shiboken6.isValid(widget))  # type: ignore[attr-defined]
    except Exception:
        return False


def _widget_label(widget: QWidget) -> str:
    label = getattr(widget, "label", None)
    if isinstance(label, str) and label:
        return label
    text = getattr(widget, "_text", None)
    if isinstance(text, str) and text:
        return text
    try:
        text_fn = getattr(widget, "text", None)
        if callable(text_fn):
            value = text_fn()
            if isinstance(value, str) and value:
                return value
    except Exception:
        # A wrapper whose text() raises simply has no text label.
        pass
    try:
        name = widget.objectName()
        if name:
            return str(name)
    except Exception:
        # Torn-down wrapper: diagnostics keep the remaining fields only.
        pass
    try:
        tip = widget.toolTip()
        if tip:
            return str(tip)
    except Exception:
        # Torn-down wrapper: diagnostics keep the remaining fields only.
        pass
    return ""


def widget_ref(widget: object) -> dict[str, Any] | None:
    """Plain identifying snapshot of *widget* (or None when not a live QWidget)."""
    if not _valid_widget(widget):
        return None
    assert isinstance(widget, QWidget)
    try:
        object_name = str(widget.objectName() or "")
    except Exception:
        object_name = ""
    window_rect: list[int] | None = None
    try:
        window = widget.window()
        if _valid_widget(window):
            local = widget.mapTo(window, QPoint(0, 0))
            window_rect = [
                int(local.x()),
                int(local.y()),
                int(widget.width()),
                int(widget.height()),
            ]
    except Exception:
        window_rect = None
    return {
        "type": type(widget).__name__,
        "object_name": object_name,
        "label": _widget_label(widget),
        "window_rect": window_rect,
    }


def _focus_policy_name(widget: QWidget) -> str | None:
    try:
        policy = widget.focusPolicy()
    except Exception:
        return None
    name = getattr(policy, "name", None)
    if isinstance(name, str) and name:
        return name
    return str(policy)


def _control_name(control: object) -> str:
    name = getattr(control, "name", None)
    if isinstance(name, str) and name:
        return name
    widget = getattr(control, "widget", None)
    ref = widget_ref(widget)
    if ref is not None:
        for key in ("label", "object_name", "type"):
            value = ref.get(key)
            if isinstance(value, str) and value:
                return value
    return "control"


def claim_snapshot(widget: object, manager: object | None = None) -> dict[str, Any] | None:
    """Canonical claim of *widget* as a plain dict, or None when unclaimed.

    ``owned`` is True only for an exact declared-control match; a layer that
    merely contains the widget (ancestor/region claim) yields ``owned=False``
    with ``control_name=None``.
    """
    if not _valid_widget(widget):
        return None
    try:
        from .nav_surface import claim_widget
    except Exception:
        return None
    try:
        claim = claim_widget(widget, manager)  # type: ignore[arg-type]
    except Exception:
        return None
    if claim is None:
        return None
    node = claim.node
    control = claim.control
    owned = bool(claim.exact and control is not None)
    return {
        "layer_id": getattr(node, "layer_id", None),
        "layer_kind": getattr(node, "kind", None),
        "region_id": claim.region_id,
        "control_name": _control_name(control) if owned and control is not None else None,
        "owned": owned,
    }


def focus_snapshot(widget: object, manager: object | None = None) -> dict[str, Any] | None:
    """Focus-state snapshot for *widget*, or None when there is no live widget."""
    if not _valid_widget(widget):
        return None
    assert isinstance(widget, QWidget)
    ring = getattr(widget, "_keyboard_focus", None)
    return {
        "widget": widget_ref(widget),
        "claim": claim_snapshot(widget, manager),
        "keyboard_ring": None if ring is None else bool(ring),
        "focus_policy": _focus_policy_name(widget),
    }


def new_trace(kind: str, seq: int, **fields: Any) -> dict[str, Any]:
    """Create a trace dict carrying the common top-level envelope."""
    trace: dict[str, Any] = {
        "v": TRACE_VERSION,
        "seq": int(seq),
        "kind": str(kind),
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
    }
    trace.update(fields)
    return trace


def add_step(trace: dict[str, Any], stage: str, outcome: str, **detail: Any) -> None:
    """Append one ordered decision step to *trace* in place."""
    steps = trace.get("steps")
    if not isinstance(steps, list):
        steps = []
        trace["steps"] = steps
    step: dict[str, Any] = {"stage": str(stage), "outcome": str(outcome)}
    step.update(detail)
    steps.append(step)


def _one_line(value: object) -> str:
    return " ".join(str(value).replace("\r", " ").replace("\n", " ").split())


def _rect_text(rect: object) -> str:
    if not isinstance(rect, (list, tuple)) or len(rect) != 4:
        return ""
    parts: list[str] = []
    for value in rect:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return ""
        number = float(value)
        if number != number or number in (float("inf"), float("-inf")):
            return ""
        text = str(int(number)) if number.is_integer() else f"{number:g}"
        parts.append(text)
    return "[" + ",".join(parts) + "]"


def _ref_name(ref: object) -> str:
    if not isinstance(ref, dict):
        return "-"
    widget = ref.get("widget")
    if isinstance(widget, dict):
        ref = widget
    kind = ref.get("type") or "Widget"
    label = ref.get("label") or ref.get("object_name") or ""
    if label:
        text = f"{kind}({_one_line(label)})"
    else:
        text = str(kind)
    rect = _rect_text(ref.get("window_rect"))
    if rect:
        text += rect
    return text


def _step(trace: dict[str, Any], stage: str) -> dict[str, Any] | None:
    steps = trace.get("steps")
    if not isinstance(steps, list):
        return None
    for step in steps:
        if isinstance(step, dict) and step.get("stage") == stage:
            return step
    return None


def _point_text(point: object) -> str:
    if isinstance(point, (list, tuple)) and len(point) >= 2:
        return f"({point[0]},{point[1]})"
    return "(-)"


def _claim_text(claim: object) -> str:
    if not isinstance(claim, dict):
        return "unowned"
    text = f"{claim.get('layer_id')}/{claim.get('region_id')}/{claim.get('control_name')}"
    if not claim.get("owned"):
        text += "(unowned)"
    return text


def _format_key(trace: dict[str, Any]) -> list[str]:
    key = trace.get("key")
    key = key if isinstance(key, dict) else {}
    key_name = key.get("name") or key.get("code") or "?"
    parts = [
        TRACE_PREFIX,
        "key",
        f"seq={trace.get('seq')}",
        _one_line(key_name),
        _one_line(trace.get("result") or "?"),
        f"focus={_ref_name(trace.get('focus_before'))}->{_ref_name(trace.get('focus_after'))}",
    ]
    layer = trace.get("layer")
    if isinstance(layer, dict):
        parts.append(f"layer={layer.get('layer_id')}({layer.get('kind')})")
    locate = _step(trace, "locate")
    if locate is not None:
        region = locate.get("region_id") or "-"
        control = locate.get("control_name") or locate.get("control") or "-"
        parts.append(f"locate={region}/{control}")
    route = _step(trace, "route")
    if route is not None:
        route_text = f"route={route.get('outcome')}"
        if route.get("direction"):
            route_text += f":{route.get('direction')}"
        if route.get("explicit_edge") is not None:
            route_text += f" edge={route.get('explicit_edge')}"
        target = route.get("target")
        if target:
            route_text += f" target={_ref_name(target)}"
        parts.append(route_text)
    policy = _step(trace, "policy")
    if policy is not None and policy.get("outcome"):
        parts.append(f"policy={policy.get('outcome')}")
    if trace.get("miss_reason"):
        parts.append(f"miss={_one_line(trace.get('miss_reason'))}")
    selection = trace.get("selection")
    if isinstance(selection, dict):
        source_rect = _rect_text(selection.get("source_rect"))
        if source_rect:
            parts.append(f"src={source_rect}")
        details: list[str] = []
        candidates = selection.get("candidates")
        if isinstance(candidates, list) and candidates:
            counts: dict[str, int] = {}
            for item in candidates:
                if not isinstance(item, dict):
                    continue
                verdict = str(item.get("verdict") or "?")
                counts[verdict] = counts.get(verdict, 0) + 1
                if verdict in ("winner", "off_band", "behind"):
                    rect = _rect_text(item.get("rect"))
                    if rect and len(details) < 6:
                        widget = item.get("widget")
                        name = ""
                        if isinstance(widget, dict):
                            for key_name in ("label", "object_name", "type"):
                                value = widget.get(key_name)
                                if isinstance(value, str) and value:
                                    name = _one_line(value)[:24]
                                    break
                        if not name:
                            name = _one_line(item.get("key") or "?")[:24]
                        detail = f"cand={name}@{rect}={verdict}"
                        for metric in ("gap", "perp"):
                            value = item.get(metric)
                            if (
                                isinstance(value, (int, float))
                                and not isinstance(value, bool)
                                and math.isfinite(float(value))
                            ):
                                detail += f" {metric}={float(value):.2f}"
                        details.append(detail)
            summary = ",".join(f"{name}:{counts[name]}" for name in sorted(counts))
            parts.append(f"cands={summary}")
        if selection.get("reason"):
            parts.append(f"sel={_one_line(selection.get('reason'))}")
        parts.extend(details)
    return parts


def _format_click(trace: dict[str, Any]) -> list[str]:
    position = trace.get("position")
    position = position if isinstance(position, dict) else {}
    parts = [
        TRACE_PREFIX,
        "click",
        f"seq={trace.get('seq')}",
        f"g={_point_text(position.get('global'))}",
        f"win={_point_text(position.get('window'))}",
        f"hit={_ref_name(trace.get('hit'))}",
        f"claim={_claim_text(trace.get('hit_claim'))}",
        f"focus={_ref_name(trace.get('focus_before'))}->{_ref_name(trace.get('focus_after'))}",
        f"focusable={trace.get('focusable')}",
    ]
    if trace.get("focus_policy"):
        parts.append(f"policy={_one_line(trace.get('focus_policy'))}")
    if trace.get("why"):
        parts.append(f"why={_one_line(trace.get('why'))}")
    if trace.get("miss_reason"):
        parts.append(f"miss={_one_line(trace.get('miss_reason'))}")
    return parts


def _format_focus(trace: dict[str, Any]) -> list[str]:
    parts = [
        TRACE_PREFIX,
        "focus",
        f"seq={trace.get('seq')}",
        f"{_ref_name(trace.get('from'))}->{_ref_name(trace.get('to'))}",
        f"reason={_one_line(trace.get('reason') or '?')}",
        f"cause={_one_line(trace.get('cause') or '?')}",
    ]
    if trace.get("claim_from") is not None:
        parts.append(f"claim_from={_claim_text(trace.get('claim_from'))}")
    if trace.get("claim_to") is not None:
        parts.append(f"claim_to={_claim_text(trace.get('claim_to'))}")
    return parts


def format_trace(trace: dict[str, Any]) -> str:
    """Compact single-line human form of *trace*, prefixed ``[nav-trace]``."""
    kind = trace.get("kind")
    if kind == "click":
        parts = _format_click(trace)
    elif kind == "focus":
        parts = _format_focus(trace)
    else:
        parts = _format_key(trace)
    line = " ".join(_one_line(part) for part in parts)
    if len(line) > _MAX_LINE:
        line = line[:_MAX_LINE]
    return line


__all__ = [
    "MAX_CANDIDATES",
    "TRACE_PREFIX",
    "TRACE_VERSION",
    "add_step",
    "claim_snapshot",
    "focus_snapshot",
    "format_trace",
    "new_trace",
    "widget_ref",
]
