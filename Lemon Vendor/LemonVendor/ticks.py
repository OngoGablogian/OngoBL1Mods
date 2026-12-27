"""Runs things a few UI ticks later. Unlike the game's own timers, this works while paused."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from mods_base import hook
from unrealsdk import logging
from unrealsdk.hooks import Type

# How long it takes for a menu to be fully gone after closing it
SETTLE_TICKS = 3

_queue: list[tuple[int, Callable[[], None]]] = []


def run_later(func: Callable[[], None], ticks: int = SETTLE_TICKS) -> None:
    _queue.append((ticks, func))
    if len(_queue) == 1:
        _on_tick.enable()


@hook("WillowGame.WillowUIInteraction:TickImp", Type.POST_UNCONDITIONAL)
def _on_tick(*_: Any) -> None:
    due = [func for ticks, func in _queue if ticks <= 1]
    _queue[:] = [(ticks - 1, func) for ticks, func in _queue if ticks > 1]
    for func in due:
        try:
            func()
        except Exception as ex:  # noqa: BLE001
            logging.error(f"[Lemon Vendor] delayed action failed: {ex!r}")
    if not _queue:
        _on_tick.disable()
