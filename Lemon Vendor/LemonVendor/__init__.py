# Lemon Vendor (Borderlands GOTY Enhanced)
# Based on Vendor Edit (https://github.com/OngoGablogian/OngoBL1Mods/tree/main/Vendor%20Edit), a port
# of apple1417's Borderlands 2 mod of the same name
# (https://github.com/apple1417/willow2-sdk-mods/tree/master/vendor_edit).
#
# This program is free software: you can redistribute it and/or modify it under the terms of the GNU
# General Public License as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
from __future__ import annotations

import time

from mods_base import EInputEvent, build_mod, get_pc, keybind
from unrealsdk import logging

from . import dialog, vendor_movie
from .custom import create_custom_file
from .inventory import is_authority
from .shop import open_shop
from .ticks import run_later

__version__: str
__version_info__: tuple[int, ...]


# Ignore a key being released if we already saw it being pressed this recently
RELEASE_WINDOW = 1.5

_pressed_at = float("-inf")
# If the key was pressed while the menu was still closing
_reopen = False


def on_close() -> None:
    global _reopen
    if _reopen:
        _reopen = False
        run_later(try_open)


def try_open() -> None:
    global _reopen
    pc = get_pc()
    if vendor_movie.is_open():
        _reopen = vendor_movie.is_closing()
        return
    if pc is None or pc.Pawn is None or pc.bStatusMenuOpen or dialog.is_busy():
        return
    if pc.Pawn != pc.GetInventoryPawn():
        dialog.show_error("you can't open the Lemon Vendor while in a vehicle.")
        return
    if not is_authority():
        dialog.show_error("you can only do this in single player, or as the host.")
        return
    try:
        open_shop(on_close)
    except Exception as ex:  # noqa: BLE001
        dialog.show_error(f"couldn't open the Lemon Vendor: {ex}")


# The game sometimes loses one of the press or release, especially just after closing a menu, so use
# whichever one we see first.
# The mod menu shows an extra "(...)" button for each keybind with a description, even though the
# keybind itself is on another page, so don't give it one
@keybind(identifier="Open Lemon Vendor", key="F8", event_filter=None)
def open_bind(event: EInputEvent) -> None:
    global _pressed_at
    now = time.monotonic()
    if event == EInputEvent.IE_Pressed:
        _pressed_at = now
    elif event != EInputEvent.IE_Released or now - _pressed_at < RELEASE_WINDOW:
        return
    try_open()


create_custom_file()

mod = build_mod(
    keybinds=[open_bind],
    hooks=[],
    on_disable=vendor_movie.close,
)

logging.info(f"{mod.name} {mod.version} loaded")
