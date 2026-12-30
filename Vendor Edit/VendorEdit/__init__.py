# Vendor Edit (Borderlands GOTY Enhanced)
# Port of apple1417's Borderlands 2 mod "Vendor Edit"
# (https://github.com/apple1417/willow2-sdk-mods/tree/master/vendor_edit).
#
# This program is free software: you can redistribute it and/or modify it under the terms of the GNU
# General Public License as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
from __future__ import annotations

from typing import Any

from mods_base import (
    BoolOption,
    EInputEvent,
    KeybindOption,
    SpinnerOption,
    build_mod,
    get_pc,
    hook,
)
from ui_utils import clipboard_copy, clipboard_paste
from unrealsdk import find_class, logging
from unrealsdk.hooks import Block
from unrealsdk.unreal import BoundFunction, UObject, WeakPointer, WrappedStruct

from . import dialog, vendor_movie
from .codes import CodeError, export_code, parse_code
from .editor import discard_preview, open_editor
from .inventory import create_item, has_backpack_room, is_authority, spawn_preview
from .parts import (
    is_artifact_definition,
    is_backpack_sdu,
    is_supported,
    is_supported_gear,
    match_artifact_balance,
    survives_loading,
    unlisted_parts,
)
from .ticks import SETTLE_TICKS, run_later

__version__: str
__version_info__: tuple[int, ...]

SUPPORTED_ITEMS = "weapons, shields, grenade mods, class mods, artifacts and Backpack SDUs"

# EBackButtonScreen
CS_INVENTORY = 2

# How many UI ticks to wait for the inventory to close before giving up
CLOSE_TIMEOUT = 300

CONTROLLER_KEYS = {
    "None": None,
    "Left Stick Click": "XboxTypeS_LeftThumbstick",
    "Left Trigger": "XboxTypeS_LeftTrigger",
    "Right Trigger": "XboxTypeS_RightTrigger",
}

# The mod menu shows an extra "(...)" button for each keybind with a description, even though the
# keybind itself is on another page, so don't give them any
edit_bind = KeybindOption(
    "Edit Item",
    "F9",
)
controller_bind = SpinnerOption(
    "Edit Item (Controller)",
    "Left Stick Click",
    list(CONTROLLER_KEYS),
    description="While in your inventory, press this button on an item to start editing.",
)
copy_bind = KeybindOption(
    "Copy Code",
    "F10",
)
paste_bind = KeybindOption(
    "Paste Code",
    "F11",
)
reopen_inventory = BoolOption(
    "Reopen Inventory After Editing",
    True,
    description="If to go back to your inventory after you finish editing an item.",
)
legit_mode = BoolOption(
    "Legit Mode",
    True,
    description=(
        "If to only show parts, manufacturers and names which the piece of gear you're editing can"
        " drop with naturally. You can still pick any level and quality."
    ),
)


# ---------------------------------------------------------------------------------------------------
# Editing
# ---------------------------------------------------------------------------------------------------
_opening = False


def start_editing(movie: UObject) -> None:
    global _opening
    if _opening or vendor_movie.is_open():
        return
    item = get_selected_item(movie)
    if item is None:
        return
    if is_backpack_sdu(item):
        dialog.show_message("Backpack SDUs can't be edited.")
        return
    if not check_can_edit():
        return
    pc = get_pc()
    if pc.Pawn is None or pc.Pawn != pc.GetInventoryPawn():
        dialog.show_error("you can't edit items while in a vehicle.")
        return

    # Opening a menu from inside another one's input handler leaves you unable to control it, so
    # wait until it's gone
    _opening = True
    wait_for_inventory_close(WeakPointer(item), int(pc.ActiveWeaponSlot), CLOSE_TIMEOUT, 0)
    movie.extHide()


def wait_for_inventory_close(
    item_ptr: WeakPointer,
    weapon_slot: int,
    timeout: int,
    settled: int,
) -> None:
    global _opening
    if settled < SETTLE_TICKS and timeout > 0:
        settled = 0 if get_pc().bStatusMenuOpen else settled + 1
        run_later(
            lambda: wait_for_inventory_close(item_ptr, weapon_slot, timeout - 1, settled),
            1,
        )
        return

    _opening = False
    if settled < SETTLE_TICKS:
        logging.error("[Vendor Edit] gave up waiting for the inventory to close")
        return
    if not mod.is_enabled:
        return
    item = item_ptr()
    if item is None:
        logging.error("[Vendor Edit] the item disappeared before we could edit it")
        return
    try:
        open_editor(item, weapon_slot, on_editor_close, legit=legit_mode.value)
    except Exception as ex:  # noqa: BLE001
        dialog.show_error(f"couldn't edit this item: {ex}")


def on_editor_close() -> None:
    if reopen_inventory.value and mod.is_enabled:
        run_later(lambda: get_pc().ShowStatusMenu_Inventory())


# ---------------------------------------------------------------------------------------------------
# Item codes
# ---------------------------------------------------------------------------------------------------
def copy_code(movie: UObject) -> None:
    item = get_selected_item(movie)
    if item is None:
        return
    clipboard_copy(export_code(item))
    dialog.show_message(f"Copied the code for {item.GetShortHumanReadableName()}.")


def paste_code(_movie: UObject) -> None:
    if not check_can_edit():
        return
    if not has_backpack_room():
        dialog.show_error("your backpack is full.")
        return

    preview: UObject | None = None
    try:
        weapon, def_data = parse_code(clipboard_paste() or "")
        if weapon:
            cls = find_class("WillowWeapon")
        else:
            cls = def_data.ItemDefinition.InventoryClass
            if not is_supported_gear(cls, def_data.ItemDefinition):
                raise CodeError(f"Only {SUPPORTED_ITEMS} can be pasted.")
            if is_artifact_definition(def_data.ItemDefinition) and not survives_loading(
                def_data,
                weapon=False,
            ):
                # The balance might be for a different element or character, e.g. if edited by hand
                match_artifact_balance(def_data)
        # Make sure this works before adding anything to your inventory
        preview = spawn_preview(cls, def_data)
        name = preview.GetShortHumanReadableName()
        unlisted = unlisted_parts(preview)
        survives = survives_loading(def_data, weapon=weapon)
    except Exception as ex:  # noqa: BLE001
        dialog.show_error(str(ex) if isinstance(ex, CodeError) else f"couldn't use this code: {ex}")
        return
    finally:
        if preview is not None:
            discard_preview(preview)

    def create() -> None:
        try:
            create_item(def_data, weapon=weapon)
        except Exception as ex:  # noqa: BLE001
            dialog.show_error(f"couldn't create the item: {ex}")
            return
        logging.info(f"[Vendor Edit] created {name} from a code")
        dialog.show_message(f"Added {name} to your backpack.")

    if survives and not unlisted:
        create()
        return
    if not survives:
        logging.warning(f"[Vendor Edit] the code for {name} fails the game's own check")
        dialog.ask(
            "Create this item?",
            f"WARNING: The game will delete {name} when you next load your save, since its parts"
            " don't go together.",
            {"Create It": create, "Cancel": lambda: None},
        )
        return

    logging.warning(f"[Vendor Edit] unlisted parts in the code for {name}: {', '.join(unlisted)}")
    dialog.ask(
        "Create this item?",
        f"{name} has parts the game doesn't list for it:\n"
        + "\n".join(unlisted)
        + "\n\nThis is normal for some uniques. On anything else, the game might not keep it.",
        {"Create It": create, "Cancel": lambda: None},
    )


# ---------------------------------------------------------------------------------------------------
# Inventory
# ---------------------------------------------------------------------------------------------------
def get_selected_item(movie: UObject) -> UObject | None:
    item = movie.GetCurrentHighlightedObject()
    if item is None:
        return None
    if not is_supported(item):
        dialog.show_error(f"only {SUPPORTED_ITEMS} are supported.")
        return None
    return item


def check_can_edit() -> bool:
    if is_authority():
        return True
    dialog.show_error("you can only do this in single player, or as the host.")
    return False


@hook("WillowGame.StatusMenuExGFxMovie:HandleInputKey")
def on_inventory_input(
    obj: UObject,
    args: WrappedStruct,
    _ret: Any,
    _func: BoundFunction,
) -> tuple[type[Block], bool] | None:
    key = str(args.ukey)
    if key in (edit_bind.value, CONTROLLER_KEYS[controller_bind.value]):
        action = start_editing
    elif key == copy_bind.value:
        action = copy_code
    elif key == paste_bind.value:
        action = paste_code
    else:
        return None
    if not obj.bIsInitialized or int(obj.CurrentScreen) != CS_INVENTORY:
        return None

    if args.uevent == EInputEvent.IE_Released and not obj.IsComparing() and not dialog.is_busy():
        action(obj)
    # Block the other events too, so that the button doesn't do anything else
    return Block, True


mod = build_mod(
    options=[edit_bind, controller_bind, copy_bind, paste_bind, reopen_inventory, legit_mode],
    hooks=[on_inventory_input],
    on_disable=vendor_movie.close,
)

logging.info(f"{mod.name} {mod.version} loaded")
