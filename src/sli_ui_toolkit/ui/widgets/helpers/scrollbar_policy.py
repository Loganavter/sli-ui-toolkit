"""Project-wide widget substitution policy (proxy-style enforcement).

Opt-in construction (``OverlayScrollArea(...)`` at each call site) does not
scale: every new stock ``QScrollArea`` silently reintroduces the native
look. This module is the enforcement half — a ``QProxyStyle`` that sees
every widget at polish time and runs the registered substitution handlers,
plus ``install_scrollbar_policy()`` wiring it into the application.

Built-in policies (scrollbars): every ``QAbstractScrollArea`` that is not an
``OverlayScrollArea`` and whose bars are not already ``MinimalistScrollBar``
gets its native bars replaced via ``setVerticalScrollBar`` /
``setHorizontalScrollBar``. Overlay areas keep their hidden mirrored native
bars (swapping them would break the mirror wiring) and get their native
policies re-asserted to ``AlwaysOff`` — any other policy shows a second,
native-looking scrollbar next to the custom one.

Extension point for future widgets: ``register_widget_policy(cls, handler)``
— ``handler(widget)`` runs once per matching widget. Handlers must be
idempotent and never raise (every call is guarded).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable
from weakref import WeakSet

from PySide6.QtCore import QObject, Qt
from PySide6.QtWidgets import QProxyStyle, QWidget


class ScrollbarTrigger(str, Enum):
    """An event or state that can reveal a scrollbar."""

    SCROLL = "scroll"
    HOVER_WIDGET = "hover_widget"
    HOVER_BAR = "hover_bar"
    DRAG = "drag"
    ALWAYS = "always"


class _FadeDefault:
    __slots__ = ()

    def __repr__(self) -> str:
        return "FADE_DEFAULT"


FADE_DEFAULT: Any = _FadeDefault()


@dataclass(frozen=True)
class ScrollbarPolicyContext:
    """Snapshot passed to :attr:`ScrollbarPolicy.visible_when`.

    Built only on state changes (never in ``paintEvent``).
    """

    bar: Any
    orientation: Qt.Orientation
    overflowing: bool
    hovering_widget: bool
    hovering_bar: bool
    dragging: bool
    scroll_activity: bool
    suppressed: bool
    active_triggers: frozenset[ScrollbarTrigger]


@dataclass(frozen=True)
class ScrollbarPolicy:
    """Composable scrollbar visibility policy.

    Resolution precedence: ``hidden`` / host-suppressed axis, then
    ``visible_when`` (``False`` hides, ``True`` forces visible and holds),
    then overflow, then ``triggers`` / ``holds`` / fade timeout. Named
    presets are classmethods; tweak one field with ``dataclasses.replace``.
    """

    triggers: frozenset[ScrollbarTrigger] = frozenset()
    holds: frozenset[ScrollbarTrigger] = frozenset()
    fade_seconds: float | None | _FadeDefault = FADE_DEFAULT
    hide_on_leave: bool = False
    hidden: bool = False
    visible_when: Callable[[ScrollbarPolicyContext], bool | None] | None = None
    on_visibility_changed: Callable[[bool], None] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.triggers, frozenset):
            object.__setattr__(self, "triggers", frozenset(self.triggers))
        if not isinstance(self.holds, frozenset):
            object.__setattr__(self, "holds", frozenset(self.holds))

    @classmethod
    def browser(cls) -> "ScrollbarPolicy":
        rolling = frozenset(
            {
                ScrollbarTrigger.SCROLL,
                ScrollbarTrigger.HOVER_WIDGET,
                ScrollbarTrigger.HOVER_BAR,
                ScrollbarTrigger.DRAG,
            }
        )
        return cls(
            triggers=rolling,
            holds=frozenset(
                {
                    ScrollbarTrigger.HOVER_WIDGET,
                    ScrollbarTrigger.HOVER_BAR,
                    ScrollbarTrigger.DRAG,
                }
            ),
        )

    @classmethod
    def always_visible(cls) -> "ScrollbarPolicy":
        always = frozenset({ScrollbarTrigger.ALWAYS})
        return cls(triggers=always, holds=always, fade_seconds=None)

    @classmethod
    def always_hidden(cls) -> "ScrollbarPolicy":
        return cls(
            triggers=frozenset(),
            holds=frozenset(),
            fade_seconds=None,
            hidden=True,
        )

    @classmethod
    def scroll_only(cls) -> "ScrollbarPolicy":
        return cls(
            triggers=frozenset(
                {ScrollbarTrigger.SCROLL, ScrollbarTrigger.DRAG}
            ),
            holds=frozenset({ScrollbarTrigger.DRAG}),
        )

    @classmethod
    def hover_fade(cls) -> "ScrollbarPolicy":
        return cls(
            triggers=frozenset(
                {
                    ScrollbarTrigger.SCROLL,
                    ScrollbarTrigger.HOVER_WIDGET,
                    ScrollbarTrigger.HOVER_BAR,
                    ScrollbarTrigger.DRAG,
                }
            ),
            holds=frozenset({ScrollbarTrigger.DRAG}),
            hide_on_leave=True,
        )

    @classmethod
    def hover_hold(cls) -> "ScrollbarPolicy":
        return cls(
            triggers=frozenset(
                {
                    ScrollbarTrigger.SCROLL,
                    ScrollbarTrigger.HOVER_WIDGET,
                    ScrollbarTrigger.HOVER_BAR,
                    ScrollbarTrigger.DRAG,
                }
            ),
            holds=frozenset(
                {
                    ScrollbarTrigger.HOVER_WIDGET,
                    ScrollbarTrigger.HOVER_BAR,
                    ScrollbarTrigger.DRAG,
                }
            ),
            hide_on_leave=True,
        )


class ScrollbarBehavior(str, Enum):
    """Deprecated string-enum preset names kept as compatibility shims.

    Prefer :class:`ScrollbarPolicy` with :func:`set_scrollbar_policy` /
    :func:`scrollbar_policy`.
    """

    BROWSER = "browser"
    ALWAYS_VISIBLE = "always_visible"
    ALWAYS_HIDDEN = "always_hidden"
    SCROLL_ONLY = "scroll_only"
    HOVER_FADE = "hover_fade"
    HOVER_HOLD = "hover_hold"


_PRESET_BUILDERS: dict[ScrollbarBehavior, Callable[[], ScrollbarPolicy]] = {
    ScrollbarBehavior.BROWSER: ScrollbarPolicy.browser,
    ScrollbarBehavior.ALWAYS_VISIBLE: ScrollbarPolicy.always_visible,
    ScrollbarBehavior.ALWAYS_HIDDEN: ScrollbarPolicy.always_hidden,
    ScrollbarBehavior.SCROLL_ONLY: ScrollbarPolicy.scroll_only,
    ScrollbarBehavior.HOVER_FADE: ScrollbarPolicy.hover_fade,
    ScrollbarBehavior.HOVER_HOLD: ScrollbarPolicy.hover_hold,
}

_SCROLLBAR_POLICY: ScrollbarPolicy = ScrollbarPolicy.browser()
_SCROLLBAR_BARS: WeakSet[Any] = WeakSet()


def _coerce_scrollbar_behavior(value: Any) -> ScrollbarBehavior:
    if isinstance(value, ScrollbarBehavior):
        return value
    if isinstance(value, str):
        key = value.strip().lower().replace("-", "_")
        try:
            return ScrollbarBehavior(key)
        except ValueError:
            pass
    allowed = ", ".join(member.value for member in ScrollbarBehavior)
    raise ValueError(
        f"unknown scrollbar behavior {value!r}; expected one of: {allowed}"
    )


def _policy_for_behavior(behavior: ScrollbarBehavior) -> ScrollbarPolicy:
    return _PRESET_BUILDERS[behavior]()


def scrollbar_behavior() -> ScrollbarBehavior:
    """Deprecated: the legacy preset name matching the active global policy.

    Returns ``ScrollbarBehavior.BROWSER`` when the global policy is a custom
    :class:`ScrollbarPolicy` with no legacy preset equivalent.
    """
    active = _SCROLLBAR_POLICY
    for behavior, builder in _PRESET_BUILDERS.items():
        if active == builder():
            return behavior
    return ScrollbarBehavior.BROWSER


def scrollbar_policy() -> ScrollbarPolicy:
    """The active application-wide scrollbar policy (default browser preset)."""
    return _SCROLLBAR_POLICY


def _register_scrollbar_bar(bar: Any) -> None:
    try:
        _SCROLLBAR_BARS.add(bar)
    except Exception:
        pass


def set_scrollbar_policy(policy: ScrollbarPolicy | None) -> None:
    """Set the application-wide scrollbar policy, live for existing bars.

    ``None`` resets to the default :meth:`ScrollbarPolicy.browser` preset.
    Raises ``TypeError`` for anything else.
    """
    global _SCROLLBAR_POLICY
    if policy is None:
        normalized = ScrollbarPolicy.browser()
    elif isinstance(policy, ScrollbarPolicy):
        normalized = policy
    else:
        raise TypeError(
            "scrollbar policy must be a ScrollbarPolicy or None, "
            f"got {type(policy).__name__}"
        )
    _SCROLLBAR_POLICY = normalized
    bars: list[Any] = []
    try:
        bars.extend(list(_SCROLLBAR_BARS))
    except Exception:
        pass
    try:
        from PySide6.QtWidgets import QApplication as _QA

        app: Any = _QA.instance()
        if app is not None:
            from sli_ui_toolkit.ui.widgets.atomic.minimalist_scrollbar import (
                MinimalistScrollBar as _MSB,
            )

            for widget in list(app.allWidgets()):
                try:
                    if isinstance(widget, _MSB):
                        bars.append(widget)
                except Exception:
                    continue
    except Exception:
        pass
    seen: set[int] = set()
    for bar in bars:
        try:
            marker = id(bar)
            if marker in seen:
                continue
            seen.add(marker)
            apply_fn = getattr(bar, "_apply_scrollbar_policy", None)
            if not callable(apply_fn):
                apply_fn = getattr(bar, "_apply_scrollbar_behavior", None)
            if callable(apply_fn):
                apply_fn()
        except Exception:
            continue


def set_scrollbar_behavior(behavior: Any) -> None:
    """Deprecated: set the global policy from a legacy preset name.

    Accepts a ``ScrollbarBehavior`` member or its value/name string
    case-insensitively (``"browser"``, ``"Always_Visible"``, ...). Raises
    ``ValueError`` for anything else.
    """
    normalized = _coerce_scrollbar_behavior(behavior)
    set_scrollbar_policy(_policy_for_behavior(normalized))

# (key, widget class, handler). Keyed so a widget polished before a late
# registration still gets the new handler on the next sweep, and handlers
# never run twice on the same widget.
_POLICY_HANDLERS: list[tuple[str, type, Callable[[QWidget], None]]] = []
_POLICY_MARK = "_sli_widget_policy_done"

# Module-global ref: the installed proxy must outlive the install call —
# PySide may garbage-collect the Python wrapper otherwise, deleting the
# C++ object out from under QApplication::style().
_STYLE_REF: QProxyStyle | None = None

# True only while install_scrollbar_policy() is inside QApplication.setStyle().
# setStyle fans a StyleChange out over a SNAPSHOT of QApplication.allWidgets(),
# and the handlers below replace scroll bars — Qt deletes the previous native
# bar immediately, so the snapshot is left holding a freed QWidget and the next
# touch is a use-after-free (proven SIGSEGV inside QWidget::testAttribute_helper
# / QWidget::style() called from QApplication::setStyle). Handlers therefore do
# not run during the fan-out; install_scrollbar_policy() sweeps every widget
# once the fan-out has returned.
_STYLE_FANOUT: bool = False


def _applied_keys(widget: QWidget) -> set[str]:
    try:
        raw = widget.property(_POLICY_MARK)
    except Exception:
        return set()
    if not raw:
        return set()
    try:
        return {k for k in str(raw).split(";") if k}
    except Exception:
        return set()


def _mark_applied(widget: QWidget, key: str) -> None:
    try:
        keys = _applied_keys(widget)
        keys.add(key)
        widget.setProperty(_POLICY_MARK, ";".join(sorted(keys)))
    except Exception:
        pass


def _apply_policies(widget: QWidget) -> None:
    try:
        done = _applied_keys(widget)
    except Exception:
        return
    for key, cls, handler in list(_POLICY_HANDLERS):
        if key in done:
            continue
        try:
            match = isinstance(widget, cls)
        except Exception:
            continue
        if not match:
            continue
        try:
            handler(widget)
        except Exception:
            pass
        _mark_applied(widget, key)


def register_widget_policy(
    cls: type, handler: Callable[[QWidget], None], *, key: str | None = None
) -> str:
    """Register a substitution handler for a widget class (and subclasses).

    Returns the handler key. Immediately sweeps already-existing widgets so
    late registrations still apply. Never raises.
    """
    try:
        name = key or getattr(handler, "__name__", None) or cls.__name__
        entry_key = f"{getattr(cls, '__name__', 'widget')}:{name}"
        for existing_key, existing_cls, existing_fn in _POLICY_HANDLERS:
            if existing_key == entry_key:
                return existing_key
        _POLICY_HANDLERS.append((entry_key, cls, handler))
        widgets: list[Any] = []
        try:
            from PySide6.QtWidgets import QApplication as _QA

            the_app: Any = _QA.instance()
            if the_app is not None:
                widgets = list(the_app.allWidgets())
        except Exception:
            pass
        for w in list(widgets):
            try:
                if not isinstance(w, cls):
                    continue
                # isinstance against a dynamic `type` narrows to object for
                # mypy — a fresh Any alias keeps the handler calls clean.
                target: Any = w
                if entry_key not in _applied_keys(target):
                    try:
                        handler(target)
                    except Exception:
                        pass
                    _mark_applied(target, entry_key)
            except Exception:
                continue
        return entry_key
    except Exception:
        return key or "unknown"


def _enforce_scrollbar_policy(area: Any) -> None:
    """Replace native bars with MinimalistScrollBar (built-in policy)."""
    try:
        from PySide6.QtCore import Qt as _Qt

        from sli_ui_toolkit.ui.widgets.atomic.minimalist_scrollbar import (
            MinimalistScrollBar,
            OverlayScrollArea,
        )
    except Exception:
        return
    try:
        if isinstance(area, OverlayScrollArea):
            return
        for orientation, getter_name, setter_name in (
            (_Qt.Orientation.Vertical, "verticalScrollBar", "setVerticalScrollBar"),
            (_Qt.Orientation.Horizontal, "horizontalScrollBar", "setHorizontalScrollBar"),
        ):
            try:
                getter = getattr(area, getter_name, None)
                setter = getattr(area, setter_name, None)
                if not callable(getter) or not callable(setter):
                    continue
                if isinstance(getter(), MinimalistScrollBar):
                    continue
                setter(MinimalistScrollBar(orientation, area))
            except Exception:
                continue
    except Exception:
        pass


def _enforce_overlay_native_hidden(area: Any) -> None:
    """Keep OverlayScrollArea native bars hidden (widget invariant).

    The overlay design mirrors hidden native bars with floating
    MinimalistScrollBar thumbs: any other policy on the native bars shows
    a second, native-looking scrollbar next to the custom one (proven by
    leftover stock-era ``AsNeeded`` lines after call-site migration).
    Re-asserts ``AlwaysOff`` on both native bars. Never raises.
    """
    try:
        from PySide6.QtCore import Qt as _Qt2

        for policy_name in ("setVerticalScrollBarPolicy", "setHorizontalScrollBarPolicy"):
            try:
                setter = getattr(area, policy_name, None)
                if callable(setter):
                    setter(_Qt2.ScrollBarPolicy.ScrollBarAlwaysOff)
            except Exception:
                continue
    except Exception:
        pass


def _register_builtin_policies() -> None:
    try:
        from PySide6.QtWidgets import QAbstractScrollArea as _ASA

        from sli_ui_toolkit.ui.widgets.atomic.minimalist_scrollbar import (
            OverlayScrollArea as _OSA,
        )

        register_widget_policy(_ASA, _enforce_scrollbar_policy, key="scrollbars")
        register_widget_policy(_OSA, _enforce_overlay_native_hidden, key="overlay-native-hidden")
    except Exception:
        pass


# The built-in scrollbar rule is registered at import (key-deduped, so
# re-registration is a no-op): using WidgetPolicyProxyStyle directly works
# without calling install_scrollbar_policy() first.
_register_builtin_policies()


class WidgetPolicyProxyStyle(QProxyStyle):
    """QProxyStyle that enforces the registered widget policies.

    ``polish(QWidget)`` runs every registered handler whose class matches
    (once per widget — re-polishes are cheap no-ops). All other style
    behavior delegates to the base style untouched.

    Access it through ``install_scrollbar_policy()``: that call brackets the
    ``QApplication.setStyle`` fan-out (``_STYLE_FANOUT``) and re-applies the
    handlers right after it. A bare ``app.setStyle(WidgetPolicyProxyStyle())``
    runs them *inside* the fan-out, where replacing a scroll bar frees a widget
    Qt is still iterating (use-after-free, proven SIGSEGV).

    Ownership note: construct WITHOUT a base style (``WidgetPolicyProxyStyle()``)
    whenever the proxy may die before the application — ``QProxyStyle(base)``
    takes ownership of ``base``, so wrapping ``app.style()`` in a short-lived
    proxy deletes the live application style on garbage collection (proven
    segfault). ``install_scrollbar_policy()`` uses the null-base form, which
    delegates dynamically and steals nothing.
    """

    # Narrowed on purpose: only the QWidget polish carries substitutions;
    # QApplication/QPalette polishes delegate straight to the base style.
    def polish(self, widget: QWidget) -> None:  # type: ignore[override] # noqa: N802
        try:
            super().polish(widget)
        except Exception:
            pass
        if _STYLE_FANOUT:
            # Qt is mid-iteration over its allWidgets() snapshot (see
            # _STYLE_FANOUT): substituting a bar here would delete a widget
            # that snapshot still points at. install_scrollbar_policy()
            # applies the handlers right after the fan-out returns.
            return
        try:
            if isinstance(widget, QWidget):
                _apply_policies(widget)
        except Exception:
            pass


def install_scrollbar_policy(app: Any = None) -> bool:
    """Install project-wide widget substitution (idempotent).

    Sets a null-base ``WidgetPolicyProxyStyle`` on the application (dynamic
    delegation — steals no ownership), sweeps already-existing widgets, and
    registers the built-in scrollbar rule. Everything created afterwards is
    covered at polish time, so host apps call this once at startup. Returns
    True when installed (or already installed); False when there is no
    application. Never raises.

    Note: Qt deletes the previous style inside ``setStyle`` — the old style
    object is gone after install, so there is deliberately no uninstall.
    """
    global _STYLE_REF, _STYLE_FANOUT
    try:
        if app is None:
            try:
                from PySide6.QtWidgets import QApplication as _QA

                app = _QA.instance()
            except Exception:
                app = None
        if app is None:
            return False
        try:
            current = app.style()
        except Exception:
            current = None
        if isinstance(current, WidgetPolicyProxyStyle):
            try:
                for w in list(app.allWidgets()):
                    _apply_policies(w)
            except Exception:
                pass
            return True
        _register_builtin_policies()
        try:
            proxy = WidgetPolicyProxyStyle()
        except Exception:
            return False
        try:
            _STYLE_REF = proxy
            _STYLE_FANOUT = True
            try:
                app.setStyle(proxy)
            finally:
                _STYLE_FANOUT = False
        except Exception:
            return False
        try:
            for w in list(app.allWidgets()):
                _apply_policies(w)
        except Exception:
            pass
        return True
    except Exception:
        return False


__all__ = [
    "FADE_DEFAULT",
    "ScrollbarBehavior",
    "ScrollbarPolicy",
    "ScrollbarPolicyContext",
    "ScrollbarTrigger",
    "set_scrollbar_behavior",
    "set_scrollbar_policy",
    "scrollbar_behavior",
    "scrollbar_policy",
    "WidgetPolicyProxyStyle",
    "install_scrollbar_policy",
    "register_widget_policy",
]
