"""Works out which part slots an item has, and which parts the game allows in each of them."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from copy import copy
from dataclasses import dataclass
from typing import Any

import unrealsdk
from mods_base import get_pc
from unrealsdk import logging
from unrealsdk.unreal import UClass, UObject, WrappedStruct

# Known to crash the game natively when a weapon is initialized with it
BLOCKED_PARTS = {"gd_weap_shared_materialparts.manufacturermaterials.material_corraza_1"}

# Each preview is a real item, so keep absurdly long lists in check
MAX_CANDIDATES = 80

LEVEL_STEPS = (-10, -5, -1, 1, 5, 10)

# An item's internal level is always this much higher than the level needed to use it, which is
# what's shown on the item card. The card may also show less than this on equipped weapons, since
# your proficiency lowers their requirement, but only while they're equipped.
CARD_LEVEL_OFFSET = 2


@dataclass(frozen=True)
class Slot:
    label: str
    # The field on the item's DefinitionData
    field: str
    # The list on the weapon type/item definition
    base_list: str = ""
    # The list on the balance's part list collection, which adds to the above
    overlay_list: str = ""
    # The equivalent list on each physical part. Only used by name slots.
    is_name: bool = False


LEVEL = Slot("Level", "ManufacturerGradeIndex")
MANUFACTURER = Slot("Manufacturer", "ManufacturerDefinition")

WEAPON_PARTS = tuple(
    Slot(name, f"{name}PartDefinition", f"{name}Parts", f"{name}PartData")
    for name in (
        "Body",
        "Grip",
        "Magazine",
        "Barrel",
        "Sight",
        "Stock",
        "Action",
        "Accessory",
        "Material",
    )
)
WEAPON_NAMES = (
    Slot("Prefix", "PrefixPartDefinition", "PrefixList", is_name=True),
    Slot("Title", "TitlePartDefinition", "TitleList", is_name=True),
)

ITEM_PARTS = tuple(
    Slot(label, f"{name}ItemPartDefinition", f"{name}Parts", f"{name}PartData")
    for label, name in (
        ("Body", "Body"),
        ("Left Side", "LeftSide"),
        ("Right Side", "RightSide"),
        ("Material", "Material"),
    )
)
ITEM_NAMES = (
    Slot("Prefix", "PrefixItemNamePartDefinition", "PrefixList", is_name=True),
    Slot("Title", "TitleItemNamePartDefinition", "TitleList", is_name=True),
)


def is_weapon(inv: UObject) -> bool:
    return inv.Class._inherits(unrealsdk.find_class("WillowWeapon"))


def is_supported_class(cls: UClass) -> bool:
    """Weapons, shields, grenade mods and class mods can be edited. Consumables and SDUs can't."""
    return any(
        cls._inherits(unrealsdk.find_class(x)) for x in ("WillowWeapon", "WillowEquipAbleItem")
    )


def is_supported(inv: UObject) -> bool:
    return is_supported_class(inv.Class)


def part_slots(inv: UObject) -> tuple[Slot, ...]:
    return WEAPON_PARTS if is_weapon(inv) else ITEM_PARTS


def name_slots(inv: UObject) -> tuple[Slot, ...]:
    return WEAPON_NAMES if is_weapon(inv) else ITEM_NAMES


def path_of(obj: UObject | None) -> str:
    return "" if obj is None else obj._path_name()


def leaf_of(obj: UObject | None) -> str:
    return "None" if obj is None else str(obj.Name)


# ---------------------------------------------------------------------------------------------------
# Level
# ---------------------------------------------------------------------------------------------------
# ManufacturerGradeIndex holds two 16 bit numbers: the quality in the low half and the level in the
# high half. A level of 0 there means "use the level from the balance's table for this quality".


def unpack_grade(packed: int) -> tuple[int, int]:
    """Splits a grade index into its quality and level."""
    quality, level = packed & 0xFFFF, (packed >> 16) & 0xFFFF
    return (
        quality - 0x10000 if quality & 0x8000 else quality,
        level - 0x10000 if level & 0x8000 else level,
    )


def pack_grade(quality: int, level: int) -> int:
    """Combines a quality and level into a (signed) grade index."""
    packed = ((level & 0xFFFF) << 16) | (quality & 0xFFFF)
    return packed - 0x100000000 if packed & 0x80000000 else packed


def card_level(level: int) -> int:
    """Converts an item's internal level to the one shown on its card."""
    return max(level - CARD_LEVEL_OFFSET, 1)


def level_is_editable(inv: UObject) -> bool:
    # These balances use the whole number as a level curve, rather than splitting it in two
    balance = inv.DefinitionData.BalanceDefinition
    return balance is not None and not balance.bInterpolateExpLevel


def level_candidates(inv: UObject) -> list[int]:
    """Gets the internal levels to offer for an item, including the current one."""
    current = int(inv.GetExpLevel())
    pc = get_pc()
    # Get the highest level item you're able to use
    player_level = int(pc.PlayerReplicationInfo.ExpLevel) + CARD_LEVEL_OFFSET
    min_level = min(1 + CARD_LEVEL_OFFSET, current)
    max_level = max(int(pc.GetMaxExpLevel()) + CARD_LEVEL_OFFSET, current)
    options = (current, player_level, *(current + step for step in LEVEL_STEPS))
    return sorted({max(min_level, min(x, max_level)) for x in options})


# ---------------------------------------------------------------------------------------------------
# Part lists
# ---------------------------------------------------------------------------------------------------
def _balance_chain(def_data: WrappedStruct) -> Iterator[UObject]:
    balance = def_data.BalanceDefinition
    seen: set[str] = set()
    while balance is not None and (path := path_of(balance)) not in seen:
        seen.add(path)
        yield balance
        balance = balance.BaseDefinition


def _base_definition(inv: UObject) -> UObject:
    def_data = inv.DefinitionData
    return def_data.WeaponTypeDefinition if is_weapon(inv) else def_data.ItemDefinition


def _entries(inv: UObject, slot: Slot) -> list[Any]:
    """Gets all the weighted entries the game may pick from for one of the physical slots."""
    entries: list[Any] = []

    base = getattr(_base_definition(inv), slot.base_list)
    if base is not None:
        entries.extend(base.WeightedParts)

    collections = [inv.PartListCollection]
    collections.extend(bal.PartListCollection for bal in _balance_chain(inv.DefinitionData))
    seen: set[str] = set()
    for collection in collections:
        if collection is None or (path := path_of(collection)) in seen:
            continue
        seen.add(path)
        try:
            overlay = getattr(collection, slot.overlay_list)
        except AttributeError:  # A collection for another type of item
            continue
        entries.extend(overlay.WeightedParts)

    return entries


def _allowed_for(entry: Any, manufacturer: UObject | None) -> bool:
    restrictions = [x.Manufacturer for x in entry.Manufacturers]
    return not restrictions or any(x is None or x == manufacturer for x in restrictions)


def _allowed_parts(
    inv: UObject,
    slot: Slot,
    manufacturer: UObject | None,
) -> list[UObject | None]:
    found: dict[str, UObject | None] = {}
    for entry in _entries(inv, slot):
        part = entry.Part
        path = path_of(part).lower()
        if path in found or path in BLOCKED_PARTS or not _allowed_for(entry, manufacturer):
            continue
        found[path] = part
    return [found[path] for path in sorted(found)]


def _name_candidates(inv: UObject, slot: Slot) -> list[UObject | None]:
    """The names the game itself picks from: the base definition's, plus those of its parts."""
    def_data = inv.DefinitionData
    found: dict[str, UObject | None] = {}
    sources = [_base_definition(inv), *(getattr(def_data, s.field) for s in part_slots(inv))]
    for source in sources:
        if source is None:
            continue
        for part in getattr(source, slot.base_list):
            if part is not None:
                found[path_of(part).lower()] = part
    return [found[path] for path in sorted(found)]


def part_candidates(
    inv: UObject,
    slot: Slot,
    extra: Sequence[UObject | None] = (),
) -> list[UObject | None]:
    """
    Gets every part which can go in the given slot, including the current one.

    Args:
        inv: The item to look at.
        slot: The slot to get parts for.
        extra: Extra parts to include, on top of what's in the game's lists.
    Returns:
        The parts, always in the same order.
    """
    def_data = inv.DefinitionData
    parts = (
        _name_candidates(inv, slot)
        if slot.is_name
        else _allowed_parts(inv, slot, def_data.ManufacturerDefinition)
    )
    if len(parts) > MAX_CANDIDATES:
        logging.warning(
            f"[Vendor Edit] {slot.label} has {len(parts)} options, only showing the first"
            f" {MAX_CANDIDATES}",
        )
    # The current part might not be in the lists, e.g. on some uniques
    found = {path_of(x).lower(): x for x in parts[:MAX_CANDIDATES]}
    for part in (*extra, getattr(def_data, slot.field)):
        found.setdefault(path_of(part).lower(), part)
    return [found[path] for path in sorted(found)]


# ---------------------------------------------------------------------------------------------------
# Manufacturer
# ---------------------------------------------------------------------------------------------------
def _with_manufacturer(inv: UObject, manufacturer: UObject) -> WrappedStruct | None:
    """
    Gets the def data for the same item, from another manufacturer.

    Some parts (at the very least materials) are exclusive to a manufacturer. Any the new one can't
    use are swapped out, since the game may throw away items which mix them.

    Returns:
        The new def data, or None if there's no valid way to make this swap.
    """
    new_def = copy(inv.DefinitionData)
    new_def.ManufacturerDefinition = manufacturer

    for slot in part_slots(inv):
        current = getattr(new_def, slot.field)
        path = path_of(current).lower()
        listed = [x for x in _entries(inv, slot) if path_of(x.Part).lower() == path]
        # If it's not in any list it's some special case, which we can't tell anything about
        if not listed or any(_allowed_for(x, manufacturer) for x in listed):
            continue
        replacements = _allowed_parts(inv, slot, manufacturer)
        if not replacements:
            return None
        # Try stay on the same tier: Material_Dahl_2 -> Material_Hyperion_2
        suffix = leaf_of(current)[-1:]
        setattr(
            new_def,
            slot.field,
            next((x for x in replacements if leaf_of(x)[-1:] == suffix), replacements[0]),
        )
    return new_def


def _manufacturers(inv: UObject) -> list[UObject]:
    """Gets all manufacturers which make this item, including the current one."""
    found: dict[str, UObject] = {}
    if (current := inv.DefinitionData.ManufacturerDefinition) is not None:
        found[path_of(current)] = current
    for balance in _balance_chain(inv.DefinitionData):
        for entry in balance.Manufacturers:
            if (manufacturer := entry.Manufacturer) is not None:
                found[path_of(manufacturer)] = manufacturer
    return [found[path] for path in sorted(found)]


# ---------------------------------------------------------------------------------------------------
# Public interface
# ---------------------------------------------------------------------------------------------------
@dataclass
class Candidate:
    def_data: WrappedStruct
    label: str
    # What internal level the item must end up as
    level: int
    # True if this is what the item already has
    is_current: bool = False


def get_candidates(
    inv: UObject,
    slot: Slot,
    extra: Sequence[UObject | None] = (),
) -> list[Candidate]:
    """
    Gets everything the given slot can be set to, including its current value.

    Args:
        inv: The item to look at.
        slot: The slot to look at.
        extra: Extra parts to include, on top of what's in the game's lists.
    Returns:
        The candidates, always in the same order.
    """
    def_data = inv.DefinitionData
    level = int(inv.GetExpLevel())
    quality, _ = unpack_grade(int(def_data.ManufacturerGradeIndex))
    out: list[Candidate] = []

    if slot is LEVEL:
        for new_level in level_candidates(inv):
            new_def = copy(def_data)
            is_current = new_level == level
            if not is_current:
                new_def.ManufacturerGradeIndex = pack_grade(quality, new_level)
            out.append(Candidate(new_def, f"Level {card_level(new_level)}", new_level, is_current))
        return out

    if slot is MANUFACTURER:
        current = path_of(def_data.ManufacturerDefinition)
        for manufacturer in _manufacturers(inv):
            if path_of(manufacturer) == current:
                out.append(Candidate(copy(def_data), leaf_of(manufacturer), level, True))
                continue
            new_def = _with_manufacturer(inv, manufacturer)
            if new_def is None:
                continue
            if level_is_editable(inv):
                # The level tables are per manufacturer, so pin the current one
                new_def.ManufacturerGradeIndex = pack_grade(quality, level)
            out.append(Candidate(new_def, leaf_of(manufacturer), level))
        return out

    current = path_of(getattr(def_data, slot.field)).lower()
    for part in part_candidates(inv, slot, extra):
        new_def = copy(def_data)
        setattr(new_def, slot.field, part)
        out.append(Candidate(new_def, leaf_of(part), level, path_of(part).lower() == current))
    return out


def get_slots(inv: UObject) -> list[Slot]:
    """Gets all the slots which have at least one alternative."""
    slots: list[Slot] = []
    for slot in (*part_slots(inv), *name_slots(inv)):
        try:
            if len(part_candidates(inv, slot)) > 1:
                slots.append(slot)
        except Exception as ex:  # noqa: BLE001
            logging.warning(f"[Vendor Edit] couldn't read the {slot.label} parts: {ex!r}")
    if len(_manufacturers(inv)) > 1:
        slots.append(MANUFACTURER)
    if level_is_editable(inv):
        slots.append(LEVEL)
    return slots


def unlisted_parts(inv: UObject) -> list[str]:
    """Gets a description of each part which isn't in the game's lists for this item."""
    manufacturer = inv.DefinitionData.ManufacturerDefinition
    out: list[str] = []
    for slot in part_slots(inv):
        part = getattr(inv.DefinitionData, slot.field)
        allowed = _allowed_parts(inv, slot, manufacturer)
        if part is None and not allowed:
            continue
        if path_of(part).lower() not in {path_of(x).lower() for x in allowed}:
            out.append(f"{slot.label}: {leaf_of(part)}")
    return out


def describe_changes(before: UObject, after: UObject) -> list[str]:
    """Gets a description of each difference between two versions of the same item."""
    out: list[str] = []
    for slot in (*part_slots(before), MANUFACTURER, *name_slots(before)):
        old, new = (getattr(x.DefinitionData, slot.field) for x in (before, after))
        if path_of(old) != path_of(new):
            out.append(f"{slot.label}: {leaf_of(old)} to {leaf_of(new)}")
    if (old_level := int(before.GetExpLevel())) != (new_level := int(after.GetExpLevel())):
        out.append(f"Level: {card_level(old_level)} to {card_level(new_level)}")
    return out


def has_unique_name(def_data: WrappedStruct, slots: tuple[Slot, ...]) -> bool:
    return any(
        part is not None and part.bNameIsUnique
        for part in (getattr(def_data, slot.field) for slot in slots)
        if part is None or hasattr(part, "bNameIsUnique")
    )
