"""Creates the items on display, and adds copies of them to the player's backpack."""

from __future__ import annotations

from copy import copy

from mods_base import get_pc
from unrealsdk.unreal import UClass, UObject, WrappedStruct

ROLE_AUTHORITY = 3


def get_manager() -> UObject | None:
    pawn = get_pc().GetInventoryPawn()
    return None if pawn is None else pawn.InvManager


def spawn_preview(cls: UClass, def_data: WrappedStruct) -> UObject:
    """
    Creates an item which isn't in anyone's inventory, the same way the game does.

    Args:
        cls: The class of the item.
        def_data: The definition data to use.
    Returns:
        The new item. The caller must make sure this gets destroyed.
    """
    manager = get_manager()
    if manager is None:
        raise RuntimeError("couldn't find the player's inventory")
    preview = manager.Spawn(cls)
    if preview is None:
        raise RuntimeError("the game refused to spawn a preview item")
    # The last argument is if to pick a new name, we always want the one from the code
    preview.InitializeFromDefinitionData(def_data, None, False)
    preview.Quantity = 1
    # The vendor works out prices from this - everything's free
    preview.CashValue = 0
    return preview


def has_backpack_room() -> bool:
    manager = get_manager()
    return (
        manager is not None
        and manager.CountUnreadiedInventory() < manager.GetUnreadiedInventoryMaxSize()
    )


def _count_backpack(manager: UObject) -> int:
    # Some items may stack, rather than taking up another slot
    return sum(max(int(x.Quantity), 1) for x in manager.Backpack)


def create_item(def_data: WrappedStruct, *, weapon: bool) -> None:
    """Adds a brand new item to the player's backpack."""
    manager = get_manager()
    if manager is None:
        raise RuntimeError("couldn't find the player's inventory")

    count_before = _count_backpack(manager)
    if weapon:
        manager.ClientAddWeaponToBackpack(copy(def_data), False, False)
    else:
        manager.ClientAddItemToBackpack(copy(def_data), 1, False, False)
    if _count_backpack(manager) != count_before + 1:
        raise RuntimeError("the game didn't create the item")

    # The server keeps its own count, which adding items this way doesn't update
    manager.UpdateBackpackInventoryCount()


def is_authority() -> bool:
    manager = get_manager()
    return manager is not None and int(manager.Role) == ROLE_AUTHORITY
