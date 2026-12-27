"""Works out which items we support, other than weapons. This follows the same rules as Vendor Edit."""

from __future__ import annotations

import unrealsdk
from unrealsdk.unreal import UClass, UObject, WrappedStruct

from .codes import find_or_load, path_of, survives_loading

SUPPORTED_ITEMS = "weapons, shields, grenade mods, class mods, artifacts and Backpack SDUs"

# The base game's and every DLC's backpack SDUs are all this same item
BACKPACK_SDU = "gd_StorageDeckUpgrade.INV_InventorySpace.INV_InventorySpace"
ARTIFACT_PACKAGE = "gd_ElementalUpgrade"

# The order to show each type of item in, and what's in the path of their definitions. These match
# the game's own categories: shields, grenade mods, class mods, artifacts, then SDUs. Weapons always
# go first.
WEAPON_TYPE = 0
ITEM_TYPES = ("shield", "tunercuff", "commanddeck", "elementalupgrade", "storagedeck")


def is_artifact(item_def: UObject | None) -> bool:
    # Artifacts share their class with every other consumable, so need to go by name
    return path_of(item_def).lower().startswith(f"{ARTIFACT_PACKAGE.lower()}.")


def is_supported(cls: UClass | None, item_def: UObject) -> bool:
    """Checks if we support an item, given its class and definition. Not for weapons."""
    if cls is None:
        return False
    if cls._inherits(unrealsdk.find_class("WillowEquipAbleItem")):
        return True
    return cls._inherits(unrealsdk.find_class("WillowUsableItem")) and (
        is_artifact(item_def) or path_of(item_def).lower() == BACKPACK_SDU.lower()
    )


def get_item_type(item_def: UObject) -> int:
    """Gets which type an item is, given its definition, as a number to sort by. Not for weapons."""
    path = path_of(item_def).lower()
    return next(
        (idx for idx, name in enumerate(ITEM_TYPES, WEAPON_TYPE + 1) if name in path),
        len(ITEM_TYPES) + 1,
    )


def match_artifact_balance(def_data: WrappedStruct) -> None:
    """
    Makes an artifact's balance match its character and element, if it doesn't already.

    There's a balance for each combination, which only allows that one. The game throws the artifact
    away when loading your save if they don't match, which is easy to cause when editing a code.

    Args:
        def_data: The artifact's definition data. Edited in place.
    """
    if survives_loading(def_data, weapon=False):
        return

    # e.g. "ElementalArtifact_Roland" and "RightSide_Shock"
    character = path_of(def_data.ItemDefinition).rsplit("_", 1)[-1]
    element = path_of(def_data.RightSideItemPartDefinition).rsplit("_", 1)[-1]
    original = def_data.BalanceDefinition
    for path in (
        f"gd_customitems.Items.CustomItem_Elemental_{character}_{element}",
        f"gd_itemgrades.ElementalUpgrades.ItemGrade_Elemental_{character}",
    ):
        balance = find_or_load("InventoryBalanceDefinition", path)
        if balance is None:
            continue
        def_data.BalanceDefinition = balance
        if survives_loading(def_data, weapon=False):
            return
    # Leave it as is, we warn about it before you take it
    def_data.BalanceDefinition = original
