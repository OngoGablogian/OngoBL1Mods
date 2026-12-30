"""Finds the smallest set of changes which stops the game from throwing away an edited item."""

from __future__ import annotations

from collections.abc import Callable
from copy import copy

from unrealsdk import logging
from unrealsdk.unreal import UObject, WrappedStruct

from .legit import LegitRules
from .parts import (
    label_of,
    leaf_of,
    path_of,
    survives_loading,
)

# Creates the final definition data, after the game's picked any names. The bool is if to let it.
Finalize = Callable[[WrappedStruct, bool], WrappedStruct]


def _with_natural_parts(
    def_data: WrappedStruct,
    level: int,
    rules: LegitRules,
    context: UObject,
) -> WrappedStruct:
    """Swaps out every part which can't drop from the item's manufacturer."""
    new_def = copy(def_data)
    for slot in rules.slots:
        current = getattr(new_def, slot.field)
        options = rules.get_parts(new_def, slot, level, context)
        if path_of(current).lower() in options:
            continue
        if not any(options.values()):
            # Nothing drops at this level, so ignore it. Any part is better than an empty slot.
            entries = rules.get_entries(new_def, slot, context)
            options = {path_of(x.part).lower(): x.part for x in entries if x.has_weight} or options
        # Try stay on the same tier: Material_Dahl_2 -> Material_Hyperion_2
        suffix = leaf_of(current)[-1:]
        path = next(
            (x for x in sorted(options) if leaf_of(options[x])[-1:] == suffix),
            min(options),
        )
        setattr(new_def, slot.field, options[path])
    return new_def


def repair(
    def_data: WrappedStruct,
    level: int,
    rules: LegitRules,
    context: UObject,
    *,
    keep_name: bool,
    weapon: bool,
    finalize: Finalize,
) -> tuple[WrappedStruct, bool] | None:
    """
    Fixes an item which the game would throw away when loading your save.

    Args:
        def_data: The definition data to fix. Not modified.
        level: The item's internal level.
        rules: The rules for what the item can drop with.
        context: An item of the same type, to work out any formulas with.
        keep_name: If the item should keep its name if possible.
        weapon: True if the item's a weapon.
        finalize: Gets the definition data the item would really end up with.
    Returns:
        A tuple of the fixed definition data and if to regenerate the name, or None if we couldn't.
    """

    def check(data: WrappedStruct) -> bool:
        return survives_loading(data, weapon=weapon)

    natural: WrappedStruct | None = None
    for regenerate in (False, True) if keep_name else (True,):
        if check(finalize(def_data, regenerate)):
            return def_data, regenerate
        if natural is None:
            natural = _with_natural_parts(def_data, level, rules, context)
        if not check(finalize(natural, regenerate)):
            continue

        # We know this works, so now put back every part we didn't really need to change
        fixed = natural
        for slot in rules.slots:
            original = getattr(def_data, slot.field)
            if path_of(original) == path_of(getattr(fixed, slot.field)):
                continue
            attempt = copy(fixed)
            setattr(attempt, slot.field, original)
            if check(finalize(attempt, regenerate)):
                fixed = attempt
        swaps = [
            f"{x.label}: {label_of(x, getattr(def_data, x.field))} to"
            f" {label_of(x, getattr(fixed, x.field))}"
            for x in rules.slots
            if path_of(getattr(def_data, x.field)) != path_of(getattr(fixed, x.field))
        ]
        logging.dev_warning(
            f"[Vendor Edit] {leaf_of(def_data.ManufacturerDefinition)} can't use every part, so"
            f" swapped {', '.join(swaps)}",
        )
        return fixed, regenerate

    return None
