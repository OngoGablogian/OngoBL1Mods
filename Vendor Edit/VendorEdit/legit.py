"""
Works out what each piece of gear can naturally drop with, for legit mode.

These rules come from the part lists themselves, checked against having the game create over 55000
drops, from every piece of gear in it:
- An entry's weight is the one for the item's manufacturer, or else the default. Entries for no
  manufacturer in particular are ignored.
- Rarer parts multiply their weight by the "awesome level" of where the drop came from, so they
  always have some chance to drop, even though they look like zero when there isn't one.
- Entries which don't list any manufacturers ignore their weight, they're all equally likely.
- If nothing has any weight, the slot's left empty.
- Each manufacturer has a list of grades (qualities). They have the range of game stages they drop
  at, and the level the item will be.
"""

from __future__ import annotations

from collections.abc import Iterator
from copy import copy
from dataclasses import dataclass
from typing import Any

import unrealsdk
from unrealsdk import logging
from unrealsdk.unreal import UObject, WrappedStruct

from .parts import (
    BLOCKED_PARTS,
    MANUFACTURER,
    Candidate,
    Slot,
    card_level,
    is_weapon,
    label_of,
    leaf_of,
    part_slots,
    path_of,
)

# EPartReplacementMode - what a balance's own part lists do to the ones on the base definition
REPLACE_SELECTIVE = 1
REPLACE_COMPLETE = 2


# The last grade is for everything from here up, and isn't stuck to a single level
TOP_LEVEL = 50
MAX_STAGE = 100


@dataclass
class Entry:
    """One of the parts the game can pick from. Stages are None if we couldn't work them out."""

    part: UObject | None
    min_stage: float | None
    max_stage: float | None
    has_weight: bool

    def in_range(self, stages: list[tuple[int, int]]) -> bool:
        return any(
            (self.min_stage is None or self.min_stage <= high)
            and (self.max_stage is None or low <= self.max_stage)
            for low, high in stages
        )


@dataclass
class Grade:
    quality: int
    level: int
    min_stage: int
    max_stage: int

    @property
    def is_top(self) -> bool:
        return self.level >= TOP_LEVEL and self.max_stage >= MAX_STAGE


def evaluate(data: Any, context: UObject) -> float | None:
    """Evaluates an AttributeInitializationData struct. Returns None if unable to."""
    try:
        if data.BaseValueAttribute is None and data.InitializationDefinition is None:
            return float(data.BaseValueConstant) * float(data.BaseValueScaleConstant)
        evaluator = unrealsdk.find_class("AttributeInitializationDefinition").ClassDefaultObject
        return float(evaluator.EvaluateInitializationData(data, context))
    except Exception as ex:  # noqa: BLE001
        logging.dev_warning(f"[Vendor Edit] couldn't evaluate a part's weight: {ex!r}")
        return None


def can_be_positive(data: Any, context: UObject) -> bool:
    """Checks if a weight can ever be above zero, no matter where the drop came from."""
    try:
        formula = getattr(data.InitializationDefinition, "ValueFormula", None)
        if formula is not None and formula.bEnabled:
            attribute = formula.Level.BaseValueAttribute
            if attribute is not None and attribute.Name == "AwesomeLevel":
                multiplier = evaluate(formula.Multiplier, context)
                return float(data.BaseValueScaleConstant) > 0 and (
                    multiplier is None or multiplier > 0
                )
    except Exception as ex:  # noqa: BLE001
        logging.dev_warning(f"[Vendor Edit] couldn't read a part's weight: {ex!r}")
        return True
    value = evaluate(data, context)
    return value is None or value > 0


def _balance_chain(def_data: WrappedStruct) -> Iterator[UObject]:
    balance = def_data.BalanceDefinition
    seen: set[str] = set()
    while balance is not None and (path := path_of(balance)) not in seen:
        seen.add(path)
        yield balance
        balance = balance.BaseDefinition


class LegitRules:
    # The real item being edited
    item: UObject
    slots: tuple[Slot, ...]
    # The entries for each slot, which don't change unless the balance or manufacturer do
    cache: dict[tuple[str, ...], list[Entry]]
    # The grades which can drop, by balance and manufacturer
    grades: dict[tuple[str, str], list[Grade]]
    # Which of those really have a chance to drop
    dropping: set[tuple[str, str]]

    def __init__(self, item: UObject) -> None:
        self.item = item
        self.slots = part_slots(item)
        self.cache = {}
        self.grades = {}
        self.dropping = set()

    def get_collection(self, def_data: WrappedStruct) -> UObject | None:
        """Gets the part lists which are specific to this piece of gear."""
        own = self.item.PartListCollection
        original = self.item.DefinitionData.BalanceDefinition
        if own is not None and path_of(original) == path_of(def_data.BalanceDefinition):
            return own
        # The game has a function for this, but calling it from here isn't safe
        for balance in _balance_chain(def_data):
            if (collection := balance.PartListCollection) is not None:
                return collection
        return None

    def get_raw_entries(self, def_data: WrappedStruct, slot: Slot) -> list[Any]:
        """Gets the lists the game picks from when creating a new one of this piece of gear."""
        base_def = (
            def_data.WeaponTypeDefinition if is_weapon(self.item) else def_data.ItemDefinition
        )
        base_list = getattr(base_def, slot.base_list)
        base = [] if base_list is None else list(base_list.WeightedParts)

        collection = self.get_collection(def_data)
        overlay_data = getattr(collection, slot.overlay_list, None)
        if overlay_data is None:
            return base
        overlay = list(overlay_data.WeightedParts)

        mode = int(collection.PartReplacementMode)  # type: ignore
        if mode == REPLACE_COMPLETE:
            return overlay
        if mode == REPLACE_SELECTIVE and (overlay or getattr(overlay_data, "bEnabled", False)):
            return overlay
        return base + overlay

    def get_entries(self, def_data: WrappedStruct, slot: Slot, context: UObject) -> list[Entry]:
        manufacturer = def_data.ManufacturerDefinition
        key = (slot.label, path_of(def_data.BalanceDefinition), path_of(manufacturer))
        if key in self.cache:
            return self.cache[key]

        entries: list[Entry] = []
        for raw in self.get_raw_entries(def_data, slot):
            if path_of(raw.Part).lower() in BLOCKED_PARTS:
                continue
            weight = next(
                (x.DefaultWeight for x in raw.Manufacturers if x.Manufacturer == manufacturer),
                raw.DefaultWeight,
            )
            entries.append(
                Entry(
                    raw.Part,
                    evaluate(raw.MinGameStage, context),
                    evaluate(raw.MaxGameStage, context),
                    len(raw.Manufacturers) == 0 or can_be_positive(weight, context),
                ),
            )

        self.cache[key] = entries
        return entries

    def get_parts(
        self,
        def_data: WrappedStruct,
        slot: Slot,
        level: int,
        context: UObject,
    ) -> dict[str, UObject | None]:
        """
        Gets the parts a slot can drop with.

        Args:
            def_data: The definition data of the item.
            slot: The slot to look at.
            level: The item's internal level.
            context: An item of the same type, to work out any formulas with.
        Returns:
            The parts, by their lowercase path. An empty path means the slot can be empty.
        """
        stages = self.get_stages(def_data, level, context)
        return {
            path_of(x.part).lower(): x.part
            for x in self.get_entries(def_data, slot, context)
            if x.has_weight and x.in_range(stages)
        } or {"": None}

    def get_problems(self, def_data: WrappedStruct, level: int, context: UObject) -> set[str]:
        """Gets the labels of all slots which have a part they couldn't have dropped with."""
        return {
            slot.label
            for slot in self.slots
            if path_of(getattr(def_data, slot.field)).lower()
            not in self.get_parts(def_data, slot, level, context)
        }

    # -----------------------------------------------------------------------------------------------

    def get_grades(self, def_data: WrappedStruct, context: UObject) -> list[Grade]:
        """Gets all the grades which can drop for an item's current manufacturer."""
        key = (path_of(def_data.BalanceDefinition), path_of(def_data.ManufacturerDefinition))
        if key in self.grades:
            return self.grades[key]

        all_grades: list[Grade] = []
        found: list[Grade] = []
        for balance in _balance_chain(def_data):
            # If a balance lists any manufacturers, they replace the ones from what it's based on
            if len(balance.Manufacturers) == 0:
                continue
            for data in balance.Manufacturers:
                if data.Manufacturer != def_data.ManufacturerDefinition:
                    continue
                for quality, raw in enumerate(data.Grades):
                    grade = Grade(
                        quality,
                        int(raw.GradeModifiers.ExpLevel),
                        int(raw.GameStageRequirement.MinGameStage),
                        int(raw.GameStageRequirement.MaxGameStage),
                    )
                    all_grades.append(grade)
                    # Some are never used, e.g. all but the highest grade of pearlescents
                    if can_be_positive(raw.MinSpawnProbabilityModifier, context) or (
                        can_be_positive(raw.MaxSpawnProbabilityModifier, context)
                    ):
                        found.append(grade)
            break

        if found:
            self.dropping.add(key)
        # If none can drop it must be given out some other way
        self.grades[key] = found or all_grades
        return self.grades[key]

    def is_manufacturer_ok(self, def_data: WrappedStruct, draft: UObject) -> bool:
        """Checks if an item can drop from its manufacturer, if the current one can."""

        def can_drop(data: WrappedStruct) -> bool:
            self.get_grades(data, draft)
            key = (path_of(data.BalanceDefinition), path_of(data.ManufacturerDefinition))
            return key in self.dropping

        return can_drop(def_data) or not can_drop(draft.DefinitionData)

    def matches_player(self, def_data: WrappedStruct) -> bool:
        """Checks if an item always drops at the player's level, no matter its grade."""
        return bool(def_data.BalanceDefinition.bMatchLootToPlayerLevel)

    def find_grades(self, def_data: WrappedStruct, level: int, context: UObject) -> list[Grade]:
        """Gets the grades which can drop at a specific level."""
        return [
            x
            for x in self.get_grades(def_data, context)
            if x.level == level or (x.is_top and level >= x.level) or self.matches_player(def_data)
        ]

    def get_stages(
        self,
        def_data: WrappedStruct,
        level: int,
        context: UObject,
    ) -> list[tuple[int, int]]:
        """
        Gets the ranges of game stages which can drop an item at the given level.

        You can set any level, so if it's not one this item drops at just use the level itself.
        """
        if self.matches_player(def_data):
            return [(1, MAX_STAGE)]
        stages = [
            (x.min_stage, x.max_stage) for x in self.find_grades(def_data, level, context)
        ]
        return stages or [(level, level)]

    # -----------------------------------------------------------------------------------------------

    def fix_parts(self, candidate: Candidate, draft: UObject) -> None:
        """
        Swaps out any parts which can't drop from a candidate's (new) manufacturer.

        Args:
            candidate: The candidate to edit.
            draft: The current item. Any parts which already can't drop on it are left alone.
        """
        def_data, level = candidate.def_data, candidate.level
        before = self.get_problems(draft.DefinitionData, int(draft.GetExpLevel()), draft)
        problems = self.get_problems(def_data, level, draft) - before
        for slot in self.slots:
            if slot.label not in problems:
                continue
            options = self.get_parts(def_data, slot, level, draft)
            if not options:
                continue
            # Try stay on the same tier: Material_Dahl_2 -> Material_Hyperion_2
            suffix = leaf_of(getattr(def_data, slot.field))[-1:]
            path = next(
                (x for x in sorted(options) if leaf_of(options[x])[-1:] == suffix),
                min(options),
            )
            setattr(def_data, slot.field, options[path])

    def is_ok(self, slot: Slot, candidate: Candidate, draft: UObject) -> bool:
        """
        Checks if picking something keeps the item to what can drop.

        Args:
            slot: The slot being changed. Not for names, levels or qualities.
            candidate: What it'd be changed to.
            draft: The current item. Any other parts which already can't drop are ignored.
        """
        def_data, level = candidate.def_data, candidate.level
        if slot == MANUFACTURER and not self.is_manufacturer_ok(def_data, draft):
            return False

        problems = self.get_problems(def_data, level, draft)
        if slot.label in problems:
            return False
        return problems <= self.get_problems(draft.DefinitionData, int(draft.GetExpLevel()), draft)

    def log_summary(self, item: UObject) -> None:
        """Logs what we worked out, since it's the only way to tell why a part isn't offered."""
        def_data, level = copy(item.DefinitionData), int(item.GetExpLevel())
        collection = self.get_collection(def_data)
        mode = "none" if collection is None else str(int(collection.PartReplacementMode))
        counts = []
        for slot in self.slots:
            parts = self.get_parts(def_data, slot, level, item)
            counts.append(f"{slot.label} {len(parts)}/{len(self.get_entries(def_data, slot, item))}")
        problems = self.get_problems(def_data, level, item)
        levels = sorted({card_level(x.level) for x in self.get_grades(def_data, item)})
        odd = [
            f"{x.label} ({label_of(x, getattr(def_data, x.field))})"
            for x in self.slots
            if x.label in problems
        ]
        logging.info(
            f"[Vendor Edit] legit mode: {item.GetShortHumanReadableName()}, level"
            f" {card_level(level)}, drops at {levels}, list mode {mode}, parts: {', '.join(counts)}",
        )
        logging.info(
            f"[Vendor Edit] legit mode: can't drop with its {', '.join(odd)}"
            if odd
            else "[Vendor Edit] legit mode: every part it has now can drop",
        )
