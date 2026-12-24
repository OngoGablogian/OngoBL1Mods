"""Creates preview items, and swaps items in the player's inventory for edited ones."""

from __future__ import annotations

from copy import copy

from mods_base import get_pc
from unrealsdk.unreal import UClass, UObject, WrappedStruct

from .parts import is_weapon

ROLE_AUTHORITY = 3


def get_manager() -> UObject | None:
    pawn = get_pc().GetInventoryPawn()
    return None if pawn is None else pawn.InvManager


def spawn_preview(
    cls: UClass,
    def_data: WrappedStruct,
    *,
    regenerate_names: bool = False,
) -> UObject:
    """
    Creates an item which isn't in anyone's inventory, the same way the game does.

    Args:
        cls: The class of the item.
        def_data: The definition data to use.
        regenerate_names: If to let the game pick a prefix and title to match the parts.
    Returns:
        The new item. The caller must make sure this gets destroyed.
    """
    manager = get_manager()
    if manager is None:
        raise RuntimeError("couldn't find the player's inventory")
    preview = manager.Spawn(cls)
    if preview is None:
        raise RuntimeError("the game refused to spawn a preview item")
    preview.InitializeFromDefinitionData(def_data, None, regenerate_names)
    preview.Quantity = 1
    # The vendor works out prices from this - edits are free
    preview.CashValue = 0
    return preview


def _discard(manager: UObject, inv: UObject) -> None:
    """Removes a single item from the player's inventory, equipped or not."""
    if inv.Quantity > 1:
        # Only take one from the stack
        inv.Quantity -= 1
        return
    if inv in list(manager.Backpack):
        manager.RemoveInventoryFromBackpack(inv)
    else:
        if is_weapon(inv) and inv.StoredAmmo > 0:
            # Hand the loaded ammo back, as when moving a weapon to your backpack
            manager.GiveStoredAmmoBeforeGoingToBackpack(
                inv.DefinitionData.WeaponTypeDefinition.AmmoResource,
                inv.StoredAmmo,
            )
        manager.RemoveFromInventory(inv)
    inv.Destroy()


def _find_equipped_item(def_data: WrappedStruct) -> UObject | None:
    location = int(def_data.ItemDefinition.EquipmentLocation)
    return get_pc().GetInventoryPawn().EquippedItems[location]


def _find_equipped_weapon(manager: UObject, quick_slot: int) -> UObject | None:
    entry = manager.InventoryChain
    while entry is not None:
        if is_weapon(entry) and entry.bReadied and int(entry.QuickSelectSlot) == quick_slot:
            return entry
        entry = entry.Inventory
    return None


def _add_to_backpack(
    manager: UObject,
    def_data: WrappedStruct,
    *,
    weapon: bool,
    junk: bool = False,
    locked: bool = False,
) -> UObject:
    size_before = len(manager.Backpack)
    if weapon:
        manager.ClientAddWeaponToBackpack(def_data, junk, locked)
    else:
        manager.ClientAddItemToBackpack(def_data, 1, junk, locked)
    if len(manager.Backpack) != size_before + 1:
        raise RuntimeError("the game didn't create the item")
    return manager.Backpack[size_before]


def has_backpack_room() -> bool:
    manager = get_manager()
    return (
        manager is not None
        and manager.CountUnreadiedInventory() < manager.GetUnreadiedInventoryMaxSize()
    )


def create_item(def_data: WrappedStruct, *, weapon: bool) -> UObject:
    """Adds a brand new item to the player's backpack."""
    manager = get_manager()
    if manager is None:
        raise RuntimeError("couldn't find the player's inventory")
    new_item = _add_to_backpack(manager, copy(def_data), weapon=weapon)
    # The server keeps its own count, which adding items this way doesn't update
    manager.UpdateBackpackInventoryCount()
    return new_item


def replace_item(inv: UObject, def_data: WrappedStruct) -> UObject:
    """
    Replaces an item in the player's inventory.

    The game never moves items around, it deletes them and creates a new one from the same data. We
    just do the same with different data.

    Args:
        inv: The item to replace. Destroyed by this call, unless it's a stack.
        def_data: The definition data of the new item.
    Returns:
        The new item.
    """
    manager = get_manager()
    if manager is None:
        raise RuntimeError("couldn't find the player's inventory")

    if inv.bDeleteMe or not (inv.bReadied or inv in list(manager.Backpack)):
        raise RuntimeError("the original item isn't in your inventory anymore")

    # `def_data` normally belongs to a preview, make sure it can't change under us
    def_data = copy(def_data)
    weapon = is_weapon(inv)
    was_equipped = bool(inv.bReadied)
    quick_slot = int(inv.QuickSelectSlot) if weapon else 0
    junk, locked = bool(inv.bJunk), bool(inv.bLocked)

    # Add the new item before touching the old one, so that if this fails nothing's lost
    new_item = _add_to_backpack(manager, def_data, weapon=weapon, junk=junk, locked=locked)

    _discard(manager, inv)

    # If we raised its level we might not be able to equip it anymore, leave it in the backpack
    if was_equipped and new_item.CanBeUsedBy(get_pc().GetInventoryPawn()):
        if weapon:
            manager.ReadyBackpackInventory(new_item, quick_slot)
        else:
            manager.ReadyBackpackInventory(new_item)
        # That call deleted it and made yet another one
        equipped = (
            _find_equipped_weapon(manager, quick_slot) if weapon else _find_equipped_item(def_data)
        )
        if equipped is None:
            raise RuntimeError("couldn't find the edited item after equipping it")
        new_item = equipped

    manager.UpdateBackpackInventoryCount()
    return new_item


def is_authority() -> bool:
    manager = get_manager()
    return manager is not None and int(manager.Role) == ROLE_AUTHORITY
