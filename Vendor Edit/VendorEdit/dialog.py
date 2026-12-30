"""Asks the user questions, on top of whatever menu's currently open."""

from __future__ import annotations

import textwrap
import time
from collections.abc import Callable, Mapping
from typing import Any

from mods_base import EInputEvent, hook
from ui_utils import OptionBox, OptionBoxButton, TrainingBox
from unrealsdk import logging
from unrealsdk.hooks import Block
from unrealsdk.unreal import BoundFunction, UObject, WrappedStruct

from .ticks import run_later

# The dialog reacts to buttons being released, so ignore the release of the one which opened it
RELEASE_GRACE = 0.4
# Similarly, ignore the menu below for a moment after closing it, so it doesn't see the same press
CLOSE_GRACE = 0.3

# How much text fits above the buttons, when there's four of them. The game doesn't cut off any extra,
# it just draws it on top of them.
MAX_LINES = 7
# The longest line which always fits. We wrap the text ourselves, to know exactly how many there are.
LINE_LENGTH = 48
SCROLL_HINT = "(Scroll for more)"

_box: OptionBox | None = None
# What to show at each scroll position
_views: list[str] = []
_opened_at = 0.0
_closed_at = 0.0


def is_busy() -> bool:
    """Checks if there's a dialog open, or if there was one only a moment ago."""
    return _box is not None or time.monotonic() - _closed_at < CLOSE_GRACE


def split_views(message: str) -> list[str]:
    """Splits a message into what to show at each scroll position, so that it all fits."""
    lines: list[str] = []
    for line in message.split("\n"):
        lines += textwrap.wrap(line, LINE_LENGTH) or [""]
    if len(lines) <= MAX_LINES:
        return ["\n".join(lines)]
    # Leave the last line for the hint
    size = MAX_LINES - 1
    last = len(lines) - size
    return [
        "\n".join(lines[x : x + size] + ([SCROLL_HINT] if x < last else []))
        for x in range(last + 1)
    ]


# Which way each input scrolls, and the events to do it on
SCROLL_INPUTS = {
    "Gamepad_RightStick_Up": (-1, (EInputEvent.IE_Pressed, EInputEvent.IE_Repeat)),
    "Gamepad_RightStick_Down": (1, (EInputEvent.IE_Pressed, EInputEvent.IE_Repeat)),
    # The wheel sends both a press and a release for each step
    "MouseScrollUp": (-1, (EInputEvent.IE_Released,)),
    "MouseScrollDown": (1, (EInputEvent.IE_Released,)),
}


# The game's box can't scroll its text while it has buttons, so redraw it with different lines
@hook("WillowGame.WillowGFxDialogBox:HandleInputKey")
def _on_scroll(
    obj: UObject,
    args: WrappedStruct,
    _ret: Any,
    _func: BoundFunction,
) -> tuple[type[Block], bool] | None:
    if _box is None or (scroll := SCROLL_INPUTS.get(str(args.ukey))) is None:
        return None
    shown = str(obj.DlgTextMarkup)
    if str(obj.DlgCaptionMarkup) != _box.title or shown not in _views:
        return None  # Some other box

    direction, events = scroll
    if args.uevent in events:
        current = _views.index(shown)
        new = max(0, min(current + direction, len(_views) - 1))
        if new != current:
            obj.DlgTextMarkup = _views[new]
            obj.ApplyFlashText()
    return Block, True


def show_message(msg: str) -> None:
    TrainingBox(title="Vendor Edit", message=msg[:1].upper() + msg[1:]).show()


def show_error(msg: str) -> None:
    logging.error(f"[Vendor Edit] {msg}")
    show_message(msg)


def ask(
    title: str,
    message: str,
    options: Mapping[str, Callable[[], None]],
    cancel: Callable[[], None] | None = None,
) -> None:
    """
    Asks a question.

    Args:
        title: The dialog's title.
        message: The dialog's message.
        options: A map of button names to what to do when they're picked.
        cancel: What to do when backing out of the dialog.
    """
    global _box, _opened_at
    if _box is not None:
        raise RuntimeError("there's already a dialog open")

    def finish(callback: Callable[[], None] | None) -> None:
        global _box, _closed_at
        _box = None
        _on_scroll.disable()
        _closed_at = time.monotonic()
        if callback is not None:
            # Let the dialog finish closing first
            run_later(callback)

    def on_input(_box: OptionBox, _key: str, event: EInputEvent) -> type[Block] | None:
        if event == EInputEvent.IE_Released and time.monotonic() - _opened_at < RELEASE_GRACE:
            return Block
        return None

    _views[:] = split_views(message)
    _box = OptionBox(
        title=title,
        message=_views[0],
        buttons=[OptionBoxButton(name) for name in options],
        on_select=lambda _, button: finish(options[button.name]),
        on_cancel=lambda _: finish(cancel),
        on_input=on_input,
    )
    _opened_at = time.monotonic()
    try:
        _box.show()
        _on_scroll.enable()
    except Exception:
        _box = None
        raise
