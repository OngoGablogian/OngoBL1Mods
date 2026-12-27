"""
Turns item codes into items.

These use the same format as WillowTree, Vendor Edit and Pandora's Workshop: one value per line.
"""

from __future__ import annotations

import re
from typing import Any

import unrealsdk
from mods_base import ObjectFlags, get_pc
from unrealsdk import logging
from unrealsdk.unreal import UObject, WrappedStruct

from .part_redirects import ALL_PART_REDIRECTS

# Known to crash the game natively when a weapon is initialized with it
BLOCKED_PARTS = {"gd_weap_shared_materialparts.manufacturermaterials.material_corraza_1"}

# The Bone Shredder really does have its title where its material should be, even on ones the game
# drops. In case we aren't allowed to put it there, use the material which was made for it instead.
FALLBACK_PARTS = {
    ("MaterialPartDefinition", "gd_weap_patrol_smg.title.titleu_bonehead_boneshredder"): (
        "gd_weap_patrol_smg.UniqueParts.BoneShredder_Material"
    ),
}

# The range WillowTree uses
MAX_QUALITY = 5

# Each field, and the class it must be, in the order they're written
WEAPON_FIELDS = {
    "BalanceDefinition": "InventoryBalanceDefinition",
    "ManufacturerDefinition": "ManufacturerDefinition",
    "WeaponTypeDefinition": "WeaponTypeDefinition",
    "BodyPartDefinition": "WeaponPartDefinition",
    "GripPartDefinition": "WeaponPartDefinition",
    "MagazinePartDefinition": "WeaponPartDefinition",
    "BarrelPartDefinition": "WeaponPartDefinition",
    "SightPartDefinition": "WeaponPartDefinition",
    "StockPartDefinition": "WeaponPartDefinition",
    "ActionPartDefinition": "WeaponPartDefinition",
    "AccessoryPartDefinition": "WeaponPartDefinition",
    "MaterialPartDefinition": "WeaponPartDefinition",
    "PrefixPartDefinition": "WeaponNamePartDefinition",
    "TitlePartDefinition": "WeaponNamePartDefinition",
}
ITEM_FIELDS = {
    "BalanceDefinition": "InventoryBalanceDefinition",
    "ItemDefinition": "ItemDefinition",
    "BodyItemPartDefinition": "ItemPartDefinition",
    "LeftSideItemPartDefinition": "ItemPartDefinition",
    "RightSideItemPartDefinition": "ItemPartDefinition",
    "MaterialItemPartDefinition": "ItemPartDefinition",
    "ManufacturerDefinition": "ManufacturerDefinition",
    "PrefixItemNamePartDefinition": "ItemNamePartDefinition",
    "TitleItemNamePartDefinition": "ItemNamePartDefinition",
}
REQUIRED_FIELDS = {
    "BalanceDefinition",
    "ManufacturerDefinition",
    "WeaponTypeDefinition",
    "ItemDefinition",
}

# Both formats end in four numbers: ammo or quantity, quality, equipped slot, and level
NUM_TRAILING = 4

RE_PATH = re.compile(r"[\w\-]+(\.[\w\-]+)+")

MAX_LEVEL_LINE = 71


class CodeError(Exception):
    """Something's wrong with an item code."""


def path_of(obj: UObject | None) -> str:
    return "" if obj is None else obj._path_name()


def pack_grade(quality: int, level: int) -> int:
    """
    Combines a quality and level into a (signed) grade index.

    It holds two 16 bit numbers, the quality in the low half and the level in the high half.
    """
    packed = ((level & 0xFFFF) << 16) | (quality & 0xFFFF)
    return packed - 0x100000000 if packed & 0x80000000 else packed


def survives_loading(def_data: WrappedStruct, *, weapon: bool) -> bool:
    """
    Checks if the game will keep an item when loading a save.

    It runs this same check on everything in the save, and silently skips anything which fails.
    """
    pc = get_pc()
    try:
        if weapon:
            return bool(pc.ValidateWeaponDefinition(def_data))
        return bool(pc.ValidateItemDefinition(def_data))
    except Exception as ex:  # noqa: BLE001
        logging.warning(f"[Lemon Vendor] couldn't check if the game will keep this item: {ex!r}")
        return True


def _find(cls: str, path: str) -> UObject | None:
    try:
        obj = unrealsdk.find_object(cls, path)
    except ValueError:
        return None
    # Some old names are kept around as a reference to the new object
    if obj is not None and obj.Class.Name == "ObjectRedirector":
        obj = obj.DestinationObject
    return obj


def find_or_load(cls: str, path: str) -> UObject | None:
    """Finds an object, loading its package if needed. Returns None if it doesn't exist."""
    if (obj := _find(cls, path)) is None:
        # It's normal for things not to be loaded, if nothing in this level uses them
        try:
            unrealsdk.load_package(path.split(".", 1)[0])
        except Exception:  # noqa: BLE001
            return None
        obj = _find(cls, path)
    if obj is not None:
        obj.ObjectFlags |= ObjectFlags.KEEP_ALIVE
    return obj


def _resolve(field: str, cls: str, path: str | None) -> UObject | None:
    if path is None or path.lower() == "none":
        if field in REQUIRED_FIELDS:
            raise CodeError(f"The code is missing its {field}.")
        return None
    if not RE_PATH.fullmatch(path):
        raise CodeError(f"The code has an invalid {field}.")

    fallback = FALLBACK_PARTS.get((field, path.lower()))
    names = (ALL_PART_REDIRECTS.get(path.lower(), path), path, fallback)
    for name in dict.fromkeys(x for x in names if x is not None):
        for attempt in range(2):
            if attempt == 1:
                # It's normal for things not to be loaded, if nothing in this level uses them
                try:
                    unrealsdk.load_package(name.split(".", 1)[0])
                except Exception:  # noqa: BLE001
                    break
            obj = _find(cls, name) or _find("ObjectRedirector", name)
            if obj is None:
                continue
            if not obj.Class._inherits(unrealsdk.find_class(cls)):
                raise CodeError(f"{name} can't be used as a {field}.")
            if path_of(obj).lower() in BLOCKED_PARTS:
                raise CodeError(f"{name} is blocked, since it crashes the game.")
            if name == fallback:
                logging.info(f"[Lemon Vendor] using {name} in place of {path}")
            obj.ObjectFlags |= ObjectFlags.KEEP_ALIVE
            return obj

    raise CodeError(f"Couldn't find {path}.")


def parse_code(text: str) -> tuple[bool, WrappedStruct]:
    """
    Parses an item code.

    Args:
        text: The code to parse.
    Returns:
        A tuple of if it's for a weapon, and its definition data.
    """
    tokens = text.split()
    weapon = len(tokens) == len(WEAPON_FIELDS) + NUM_TRAILING
    if not weapon and len(tokens) != len(ITEM_FIELDS) + NUM_TRAILING:
        raise CodeError("The code has the wrong number of lines.")
    try:
        _, quality, _, level = (int(x) for x in tokens[-NUM_TRAILING:])
    except ValueError:
        raise CodeError("The code doesn't end in four numbers.") from None
    fields: dict[str, Any] = dict(
        zip(WEAPON_FIELDS if weapon else ITEM_FIELDS, tokens[:-NUM_TRAILING], strict=True),
    )

    resolved = {
        field: _resolve(field, cls, fields[field])
        for field, cls in (WEAPON_FIELDS if weapon else ITEM_FIELDS).items()
    }

    if resolved["BalanceDefinition"].bInterpolateExpLevel:  # type: ignore
        # These use both numbers together as a level curve
        in_range = all(-(1 << 15) <= x < (1 << 16) for x in (quality, level))
    else:
        in_range = 0 <= quality <= MAX_QUALITY and 0 <= level <= MAX_LEVEL_LINE
    if not in_range:
        raise CodeError(f"The code has an invalid quality or level ({quality}, {level}).")

    return weapon, unrealsdk.make_struct(
        "WeaponDefinitionData" if weapon else "ItemDefinitionData",
        **resolved,
        ManufacturerGradeIndex=pack_grade(quality, level),
    )
