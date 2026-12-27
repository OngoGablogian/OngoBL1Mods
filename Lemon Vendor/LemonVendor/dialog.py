"""Asks the user questions, on top of whatever menu's currently open."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping

from mods_base import EInputEvent
from ui_utils import OptionBox, OptionBoxButton, TrainingBox
from unrealsdk import logging
from unrealsdk.hooks import Block

from .ticks import run_later

# The dialog reacts to buttons being released, so ignore the release of the one which opened it
RELEASE_GRACE = 0.4
# Similarly, ignore the menu below for a moment after closing it, so it doesn't see the same press
CLOSE_GRACE = 0.3

_box: OptionBox | None = None
_opened_at = 0.0
_closed_at = 0.0


def is_busy() -> bool:
    """Checks if there's a dialog open, or if there was one only a moment ago."""
    return _box is not None or time.monotonic() - _closed_at < CLOSE_GRACE


def show_message(msg: str) -> None:
    TrainingBox(title="Lemon Vendor", message=msg[:1].upper() + msg[1:]).show()


def show_error(msg: str) -> None:
    logging.error(f"[Lemon Vendor] {msg}")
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
        _closed_at = time.monotonic()
        if callback is not None:
            # Let the dialog finish closing first
            run_later(callback)

    def on_input(_box: OptionBox, _key: str, event: EInputEvent) -> type[Block] | None:
        if event == EInputEvent.IE_Released and time.monotonic() - _opened_at < RELEASE_GRACE:
            return Block
        return None

    _box = OptionBox(
        title=title,
        message=message,
        buttons=[OptionBoxButton(name) for name in options],
        on_select=lambda _, button: finish(options[button.name]),
        on_cancel=lambda _: finish(cancel),
        on_input=on_input,
    )
    _opened_at = time.monotonic()
    try:
        _box.show()
    except Exception:
        _box = None
        raise
