"""Works out which part slots an item has, and which parts the game allows in each of them."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from copy import copy
from dataclasses import dataclass
from typing import Any

import unrealsdk
from mods_base import ObjectFlags, get_pc
from unrealsdk import logging
from unrealsdk.unreal import UClass, UObject, WrappedStruct

# Known to crash the game natively when a weapon is initialized with it
BLOCKED_PARTS = {"gd_weap_shared_materialparts.manufacturermaterials.material_corraza_1"}

# Each preview is a real item, so keep absurdly long lists in check
MAX_CANDIDATES = 80

# The range WillowTree uses
MAX_QUALITY = 5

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
QUALITY = Slot("Quality", "ManufacturerGradeIndex")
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

# Artifacts are made of the same parts as other gear, but they only use two of them
ELEMENT = Slot("Element", "RightSideItemPartDefinition", "RightSideParts", "RightSidePartData")
ARTIFACT_LEVEL = Slot(
    "Artifact Level",
    "LeftSideItemPartDefinition",
    "LeftSideParts",
    "LeftSidePartData",
)
ARTIFACT_PARTS = (
    ITEM_PARTS[0],
    ELEMENT,
    ARTIFACT_LEVEL,
    ITEM_PARTS[3],
)
# The base game's and every DLC's backpack SDUs are all this same item
BACKPACK_SDU = "gd_StorageDeckUpgrade.INV_InventorySpace.INV_InventorySpace"
ARTIFACT_PACKAGE = "gd_ElementalUpgrade"
# Which character can use an artifact is part of its base definition, there's one for each of them
CHARACTER = Slot("Character", "ItemDefinition")
CHARACTERS = ("Brick", "Lilith", "Mordecai", "Roland")
ARTIFACT_DEFINITION_PREFIX = "ElementalArtifact_"
# Every character has a skill for each combination of these. Some artifacts only list the parts they
# spawn with, so we need to know the rest ourselves.
ARTIFACT_OPTIONS = {
    ELEMENT: tuple(
        f"{ARTIFACT_PACKAGE}.RightSide.RightSide_{x}"
        for x in ("Corrosive", "Explosive", "Incendiary", "Shock")
    ),
    ARTIFACT_LEVEL: tuple(f"{ARTIFACT_PACKAGE}.LeftSide.LeftSide_Level{x}" for x in range(1, 7)),
}


def is_weapon(inv: UObject) -> bool:
    return inv.Class._inherits(unrealsdk.find_class("WillowWeapon"))


def is_artifact_definition(item_def: UObject | None) -> bool:
    # Artifacts share their class with every other consumable, so need to go by name
    return path_of(item_def).lower().startswith(f"{ARTIFACT_PACKAGE.lower()}.")


def is_artifact(inv: UObject) -> bool:
    return not is_weapon(inv) and is_artifact_definition(inv.DefinitionData.ItemDefinition)


def is_backpack_sdu_definition(item_def: UObject | None) -> bool:
    return path_of(item_def).lower() == BACKPACK_SDU.lower()


def is_backpack_sdu(inv: UObject) -> bool:
    """Backpack SDUs don't have any parts to edit, we only support their codes."""
    return not is_weapon(inv) and is_backpack_sdu_definition(inv.DefinitionData.ItemDefinition)


def is_supported_gear(cls: UClass | None, item_def: UObject) -> bool:
    """
    Checks if we support an item which isn't a weapon.

    That's shields, grenade mods, class mods, artifacts and backpack SDUs, but no other consumables.
    """
    if cls is None:
        return False
    if cls._inherits(unrealsdk.find_class("WillowEquipAbleItem")):
        return True
    return cls._inherits(unrealsdk.find_class("WillowUsableItem")) and (
        is_artifact_definition(item_def) or is_backpack_sdu_definition(item_def)
    )


def is_supported(inv: UObject) -> bool:
    return is_weapon(inv) or is_supported_gear(inv.Class, inv.DefinitionData.ItemDefinition)


def part_slots(inv: UObject) -> tuple[Slot, ...]:
    if is_weapon(inv):
        return WEAPON_PARTS
    return ARTIFACT_PARTS if is_artifact(inv) else ITEM_PARTS


def name_slots(inv: UObject) -> tuple[Slot, ...]:
    return WEAPON_NAMES if is_weapon(inv) else ITEM_NAMES


def path_of(obj: UObject | None) -> str:
    return "" if obj is None else obj._path_name()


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
        logging.warning(f"[Vendor Edit] couldn't check if the game will keep this item: {ex!r}")
        return True


def leaf_of(obj: UObject | None) -> str:
    return "None" if obj is None else str(obj.Name)


def label_of(slot: Slot, part: UObject | None) -> str:
    """Gets the name to show for a part."""
    name = leaf_of(part)
    if slot is ELEMENT:
        return name.removeprefix("RightSide_")
    if slot is ARTIFACT_LEVEL:
        return name.removeprefix("LeftSide_Level")
    if slot is CHARACTER:
        return name.removeprefix(ARTIFACT_DEFINITION_PREFIX)
    return name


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


def quality_of(inv: UObject) -> int:
    return unpack_grade(int(inv.DefinitionData.ManufacturerGradeIndex))[0]


def card_level(level: int) -> int:
    """Converts an item's internal level to the one shown on its card."""
    return max(level - CARD_LEVEL_OFFSET, 1)


def level_is_editable(inv: UObject) -> bool:
    """Checks if an item's quality and level can be changed."""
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


# Paths we've already tried and failed to load, so that we don't keep retrying, since it's slow
_missing_paths: set[str] = set()


def _find_or_load(cls: str, path: str) -> UObject | None:
    """Finds an object which might not be loaded, if nothing in the current level uses it."""
    if path in _missing_paths:
        return None
    for attempt in range(2):
        if attempt == 1:
            try:
                unrealsdk.load_package(path.split(".", 1)[0])
            except Exception:  # noqa: BLE001
                break
        try:
            obj = unrealsdk.find_object(cls, path)
        except ValueError:
            continue
        obj.ObjectFlags |= ObjectFlags.KEEP_ALIVE
        return obj
    logging.warning(f"[Vendor Edit] couldn't find {path}")
    _missing_paths.add(path)
    return None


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
    if is_artifact(inv):
        for name in ARTIFACT_OPTIONS.get(slot, ()):
            if (part := _find_or_load("ItemPartDefinition", name)) is not None:
                found.setdefault(path_of(part).lower(), part)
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
            if is_weapon(inv):
                return None
            # The game leaves these empty, e.g. most elemental shields have no material
            setattr(new_def, slot.field, None)
            continue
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
# Artifacts
# ---------------------------------------------------------------------------------------------------
def match_artifact_balance(def_data: WrappedStruct) -> bool:
    """
    Makes an artifact's balance match its character and element.

    There's a balance for each combination, which only allows that one. The game throws the artifact
    away when loading your save if they don't match.

    Args:
        def_data: The artifact's definition data. Edited in place.
    Returns:
        True if we found a matching balance.
    """
    character = label_of(CHARACTER, def_data.ItemDefinition)
    element = label_of(ELEMENT, def_data.RightSideItemPartDefinition)
    original = def_data.BalanceDefinition

    fallback: UObject | None = None
    for path in (
        f"gd_customitems.Items.CustomItem_Elemental_{character}_{element}",
        f"gd_itemgrades.ElementalUpgrades.ItemGrade_Elemental_{character}",
    ):
        balance = _find_or_load("InventoryBalanceDefinition", path)
        if balance is None:
            continue
        def_data.BalanceDefinition = balance
        if survives_loading(def_data, weapon=False):
            return True
        fallback = fallback or balance

    # We warn about it before you apply this
    def_data.BalanceDefinition = fallback or original
    return fallback is not None


def _with_character(inv: UObject, character: str) -> WrappedStruct | None:
    """
    Gets the def data for the same artifact, for another character.

    Returns:
        The new def data, or None if there's no valid way to make this swap.
    """
    item_def = _find_or_load(
        "ItemDefinition",
        f"{ARTIFACT_PACKAGE}.A_Item.{ARTIFACT_DEFINITION_PREFIX}{character}",
    )
    if item_def is None:
        return None
    new_def = copy(inv.DefinitionData)
    new_def.ItemDefinition = item_def
    return new_def if match_artifact_balance(new_def) else None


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

    if slot is QUALITY:
        for new_quality in sorted({*range(MAX_QUALITY + 1), quality}):
            new_def = copy(def_data)
            is_current = new_quality == quality
            if not is_current:
                # The level tables are per quality, so pin the current one
                new_def.ManufacturerGradeIndex = pack_grade(new_quality, level)
            out.append(Candidate(new_def, f"Quality {new_quality}", level, is_current))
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

    if slot is CHARACTER:
        current = label_of(slot, def_data.ItemDefinition)
        for character in CHARACTERS:
            is_current = character == current
            new_def = copy(def_data) if is_current else _with_character(inv, character)
            if new_def is None:
                continue
            if not is_current and level_is_editable(inv):
                # The level tables are per character, so pin the current one
                new_def.ManufacturerGradeIndex = pack_grade(quality, level)
            out.append(Candidate(new_def, character, level, is_current))
        return out

    current = path_of(getattr(def_data, slot.field)).lower()
    for part in part_candidates(inv, slot, extra):
        new_def = copy(def_data)
        setattr(new_def, slot.field, part)
        is_current = path_of(part).lower() == current
        if slot is ELEMENT and not is_current:
            # Artifacts are named after their element
            prefix = _find_or_load(
                "ItemNamePartDefinition",
                f"{ARTIFACT_PACKAGE}.Prefix.Prefix_{label_of(slot, part)}",
            )
            if prefix is not None:
                new_def.PrefixItemNamePartDefinition = prefix
        if not is_current and (
            slot is ELEMENT
            or (slot is ARTIFACT_LEVEL and not survives_loading(new_def, weapon=False))
        ):
            match_artifact_balance(new_def)
            if level_is_editable(inv):
                # The level tables are per balance, so pin the current one
                new_def.ManufacturerGradeIndex = pack_grade(quality, level)
        out.append(Candidate(new_def, label_of(slot, part), level, is_current))
    return out


def get_slots(inv: UObject) -> list[Slot]:
    """Gets all the slots which have at least one alternative."""
    slots: list[Slot] = []
    # An artifact's name always follows its element
    names = () if is_artifact(inv) else name_slots(inv)
    for slot in (*part_slots(inv), *names):
        try:
            if len(part_candidates(inv, slot)) > 1:
                slots.append(slot)
        except Exception as ex:  # noqa: BLE001
            logging.warning(f"[Vendor Edit] couldn't read the {slot.label} parts: {ex!r}")
    if is_artifact(inv):
        slots.append(CHARACTER)
    if len(_manufacturers(inv)) > 1:
        slots.append(MANUFACTURER)
    if level_is_editable(inv):
        slots += [QUALITY, LEVEL]
    return slots


def unlisted_parts(inv: UObject) -> list[str]:
    """Gets a description of each part which isn't in the game's lists for this item."""
    if is_backpack_sdu(inv):
        # These never have any parts
        return []
    manufacturer = inv.DefinitionData.ManufacturerDefinition
    out: list[str] = []
    for slot in part_slots(inv):
        part = getattr(inv.DefinitionData, slot.field)
        allowed = _allowed_parts(inv, slot, manufacturer)
        if part is None and not allowed:
            continue
        if path_of(part).lower() not in {path_of(x).lower() for x in allowed}:
            out.append(f"{slot.label}: {label_of(slot, part)}")
    return out


def describe_changes(before: UObject, after: UObject) -> list[str]:
    """Gets a description of each difference between two versions of the same item."""
    out: list[str] = []
    base = (CHARACTER,) if is_artifact(before) else ()
    for slot in (*base, *part_slots(before), MANUFACTURER, *name_slots(before)):
        old, new = (getattr(x.DefinitionData, slot.field) for x in (before, after))
        if path_of(old) != path_of(new):
            out.append(f"{slot.label}: {label_of(slot, old)} to {label_of(slot, new)}")
    if level_is_editable(before) and (old := quality_of(before)) != (new := quality_of(after)):
        out.append(f"Quality: {old} to {new}")
    if (old_level := int(before.GetExpLevel())) != (new_level := int(after.GetExpLevel())):
        out.append(f"Level: {card_level(old_level)} to {card_level(new_level)}")
    return out


def has_unique_name(def_data: WrappedStruct, slots: tuple[Slot, ...]) -> bool:
    return any(
        part is not None and part.bNameIsUnique
        for part in (getattr(def_data, slot.field) for slot in slots)
        if part is None or hasattr(part, "bNameIsUnique")
    )
