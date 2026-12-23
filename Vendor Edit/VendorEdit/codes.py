"""
Converts items to and from text.

These are the same formats as WillowTree and Pandora's Workshop use: one value per line. Pandora's
Workshop also has a json format for gear, which can be read but isn't created.
"""

from __future__ import annotations

import json
import re
from typing import Any

import unrealsdk
from mods_base import ObjectFlags
from unrealsdk.unreal import UObject, WrappedStruct

from .part_redirects import ALL_PART_REDIRECTS
from .parts import BLOCKED_PARTS, is_weapon, pack_grade, path_of, unpack_grade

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

JSON_FORMAT = "PandorasWorkshopItem/1"
RE_PATH = re.compile(r"[\w\-]+(\.[\w\-]+)+")

MAX_QUALITY = 5
MAX_LEVEL_LINE = 71


class CodeError(Exception):
    """Something's wrong with an item code. The message is safe to show the user."""


def export_code(inv: UObject) -> str:
    """Gets the code for an item."""
    def_data = inv.DefinitionData
    weapon = is_weapon(inv)
    quality, level = unpack_grade(int(def_data.ManufacturerGradeIndex))
    lines = [
        path_of(getattr(def_data, field)) or "None"
        for field in (WEAPON_FIELDS if weapon else ITEM_FIELDS)
    ]
    lines += (
        ["0", str(quality), str(int(inv.QuickSelectSlot)), str(level)]
        if weapon
        else ["1", str(quality), "0", str(level)]
    )
    return "\r\n".join(lines) + "\r\n"


def _find(cls: str, path: str) -> UObject | None:
    try:
        obj = unrealsdk.find_object(cls, path)
    except ValueError:
        return None
    # Some old names are kept around as a reference to the new object
    if obj is not None and obj.Class.Name == "ObjectRedirector":
        obj = obj.DestinationObject
    return obj


def _resolve(field: str, cls: str, path: str | None) -> UObject | None:
    if path is None or path.lower() == "none":
        if field in REQUIRED_FIELDS:
            raise CodeError(f"The code is missing its {field}.")
        return None
    if not RE_PATH.fullmatch(path):
        raise CodeError(f"The code has an invalid {field}.")

    for name in dict.fromkeys((ALL_PART_REDIRECTS.get(path.lower(), path), path)):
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
            obj.ObjectFlags |= ObjectFlags.KEEP_ALIVE
            return obj

    raise CodeError(f"Couldn't find {path}. It might be from a DLC you don't have.")


def _parse_json(text: str) -> dict[str, Any]:
    try:
        code = json.loads(text)
        fields = code["fields"]
        grade = fields["ManufacturerGradeIndex"]
        valid = code["format"] == JSON_FORMAT and set(fields) == {
            *ITEM_FIELDS,
            "ManufacturerGradeIndex",
        }
        valid = valid and all(isinstance(fields[x], str | None) for x in ITEM_FIELDS)
    except (ValueError, KeyError, TypeError):
        valid = False
    if not valid or type(grade) is not int or not -(1 << 31) <= grade < (1 << 31):
        raise CodeError("Your clipboard doesn't contain a valid item code.")
    return fields


def parse_code(text: str) -> tuple[bool, WrappedStruct]:
    """
    Parses an item code.

    Args:
        text: The code to parse.
    Returns:
        A tuple of if it's for a weapon, and its definition data.
    """
    text = text.strip()
    weapon = False
    fields: dict[str, Any]
    if text.startswith("{"):
        fields = _parse_json(text)
        quality, level = unpack_grade(fields["ManufacturerGradeIndex"])
    else:
        tokens = text.split()
        weapon = len(tokens) == len(WEAPON_FIELDS) + NUM_TRAILING
        if not weapon and len(tokens) != len(ITEM_FIELDS) + NUM_TRAILING:
            raise CodeError("Your clipboard doesn't contain an item code.")
        try:
            _, quality, _, level = (int(x) for x in tokens[-NUM_TRAILING:])
        except ValueError:
            raise CodeError("Your clipboard doesn't contain a valid item code.") from None
        fields = dict(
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
