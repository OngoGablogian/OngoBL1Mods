"""
Opens the game's vending machine menu, filled with whatever items we want.

The menu (VendingMachineGFxMovie) gets everything it shows from one function, PopulateThingLists,
and changes nothing itself: buying goes through extConfirmOK. Replacing those two is enough to turn
it into a generic item picker. The rest of the hooks here are just relabelling things.

The menu's tab buttons normally switch between buy/sell/buyback, we use them to switch lists.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from copy import copy
from dataclasses import dataclass
from typing import Any

import unrealsdk
from mods_base import ObjectFlags, get_pc, hook
from unrealsdk import logging
from unrealsdk.hooks import Block, Type
from unrealsdk.unreal import BoundFunction, UObject, WrappedStruct

from . import dialog

MOVIE_DEF_PACKAGE = "menus_vending"
MOVIE_DEF_PATH = "menus_vending.Definitions.VendingMachineDefinition"

COMPARING_CARD = 2

# From GFxTextListContainer.EArrayKind
ITEM_ROW = 0
HEADER_ROW = 1
INVALID_ROW = 2


@dataclass
class Page:
    """Everything shown in the menu at one time."""

    title: str
    counter: str
    # The item in the item of the day slot, and its label
    featured: UObject
    featured_label: str
    featured_name: str
    # Shown in this order. Items of the same type must be next to each other.
    items: Sequence[UObject]
    # The type of each item. The game shows a header for each one.
    types: Sequence[int]
    # Which of the items to keep highlighted when redrawing, if any
    current: UObject | None


@dataclass
class Callbacks:
    get_page: Callable[[], Page]
    # Passed +1 or -1
    on_change_tab: Callable[[int], None]
    on_select: Callable[[UObject], None]
    # Called when the user tries to leave. Returns False to keep the menu open.
    on_exit: Callable[[], bool]
    on_close: Callable[[], None]


_callbacks: Callbacks | None = None
_movie: UObject | None = None
# If the user's left the menu, but it hasn't finished closing yet
_closing: bool = False
_page: Page | None = None
# A vending machine we had to create ourselves, since there weren't any in the level
_temp_machine: UObject | None = None


def is_open() -> bool:
    return _callbacks is not None


def is_closing() -> bool:
    return _closing


def show(callbacks: Callbacks) -> None:
    """Opens the menu. Throws if unable to."""
    global _callbacks, _movie
    if _callbacks is not None:
        raise RuntimeError("the menu is already open")

    pc = get_pc()
    movie_def = _get_movie_def()
    _callbacks = callbacks
    try:
        for x in _hooks:
            x.enable()
        # The menu's native code expects there to be a machine, but it's only used to look up prices
        _movie = pc.GFxUIManager.PlayMovie(movie_def, _get_machine())
        if _movie is None:
            raise RuntimeError("the game refused to open the vending machine menu")
    except Exception:
        _cleanup()
        raise


def close() -> None:
    """Closes the menu, without asking first."""
    if _movie is not None:
        _movie.Close()


def redraw() -> None:
    """Redraws the menu, if it's open, without moving your selection."""
    if _movie is not None:
        refresh(_movie, keep_position=True)


def refresh(movie: UObject, *, keep_position: bool = False) -> None:
    """
    Redraws the menu with a new page.

    Args:
        movie: The menu to redraw.
        keep_position: If to highlight the current item and avoid scrolling, instead of going back to
                       the top of the list.
    """
    contents = movie.LeftSideTextList
    old_top = int(contents.IndexOfTopEntry)
    movie.FreeTextures()
    movie.bOnItemOfTheDay = False
    movie.SetCellState("normal")
    movie.SetupScreen(movie.ContainerName)

    # Use the same sequence as when changing how it's sorted
    contents.ResetState()
    if keep_position:
        _highlight_current(contents, old_top)
    movie.FreeBackpackCellData()
    movie.InitBackpackCellData()
    movie.UpdateCardPanelWithCurrentActiveListEntry()
    movie.SetButtonBar()
    movie.AS_TextListUpdateComplete(contents.ListDef.ContainerName)


def _get_contents(container: UObject) -> list[tuple[int, UObject]]:
    """Gets the row and object of every item in a list, skipping any category headers."""
    return [
        (idx, obj)
        for idx, row in enumerate(container.TextEntries)
        if row.Kind == ITEM_ROW and (obj := container.GetObjectAtIndex(idx)) is not None
    ]


def _highlight_current(container: UObject, old_top: int) -> None:
    if _page is None or _page.current is None:
        return
    contents = _get_contents(container)
    position = next((idx for idx, obj in contents if obj == _page.current), None)
    if position is None:
        return

    # Only scroll if it'd be off screen otherwise
    per_page = max(int(container.NumberEntriesPerPage), 1)
    last_top = max(contents[-1][0] + 1 - per_page, 0)
    top = min(old_top, last_top)
    container.IndexOfTopEntry = max(min(top, position), position + 1 - per_page)
    container.HighlightedEntry = position
    container.PositionHighlightBar()


def _get_groups(container: UObject) -> list[list[int]]:
    """Splits a list's rows up by category. The first row in each has its header."""
    groups: list[list[int]] = []
    for idx, row in enumerate(container.TextEntries):
        if row.Kind == INVALID_ROW:
            continue
        # Some of the game's lists have headers in a row of their own. This one instead sets the
        # label on the first item in each category, and leaves it as -1 on all the others.
        if not groups or row.Kind == HEADER_ROW or row.CategoryLabelIdx >= 0:
            groups.append([])
        groups[-1].append(idx)
    return groups


def _fix_order(container: UObject) -> None:
    """
    Puts a list in the order we gave it.

    The game always sorts lists by type, then by rarity, and leaves ties in a random order. There's
    no option to turn that off, so instead rearrange it afterwards.
    """
    if _page is None:
        return
    items = dict(_get_contents(container))

    position = {idx: _page.items.index(obj) for idx, obj in items.items()}
    groups = [[idx for idx in group if idx in items] for group in _get_groups(container)]
    if any(len({_page.types[position[idx]] for idx in group}) != 1 for group in groups):
        # We'd put items under the wrong header, the game's order is better than that
        rows = [(int(x.Kind), x.CategoryLabelIdx, x.ArrayIdx) for x in container.TextEntries]
        logging.warning(f"[Lemon Vendor] couldn't sort the list, unexpected categories: {rows}")
        return

    # Within each category, swap round which item is in each row
    swaps: list[tuple[UObject, UObject]] = []
    for group in groups:
        ordered = sorted(group, key=lambda idx: position[idx])
        swaps += [(items[old], items[new]) for old, new in zip(group, ordered, strict=True)]
    # The list keeps items in the order they were added, plus a sorted copy. Changing the item
    # everywhere it's mentioned works no matter how the two are linked.
    for entry in (*container.SortableArray, *container.OneTimeArray):
        old = entry.Data
        if old is not None:
            entry.Data = next((new for x, new in swaps if x == old), old)

    _move_groups(container)

    if [obj for _, obj in _get_contents(container)] != list(_page.items):
        logging.warning("[Lemon Vendor] couldn't fix the order of the list")


def _move_groups(container: UObject) -> None:
    """Moves entire categories, along with their headers, to match the order of their items."""
    assert _page is not None
    items = dict(_get_contents(container))
    groups = _get_groups(container)
    ordered = sorted(
        groups,
        key=lambda group: min(_page.items.index(items[idx]) for idx in group if idx in items),
    )
    if ordered == groups:
        return

    def is_linked_to(array: Any) -> bool:
        return all(
            rows[idx].ArrayIdx < len(array) and array[rows[idx].ArrayIdx].Data == obj
            for idx, obj in items.items()
        )

    # These are all references into the arrays we're about to overwrite, so need to copy them
    rows = [copy(x) for x in container.TextEntries]
    entries = [copy(x) for x in container.SortableArray]
    new_order = [idx for group in ordered for idx in group]
    # Only move the rows we know about, in case there's any padding
    new_rows = [copy(x) for x in rows]
    for idx, old_idx in zip(sorted(new_order), new_order, strict=True):
        new_rows[idx] = copy(rows[old_idx])

    # Keep the sorted copy in the same order as the rows, in case the game rebuilds them from it
    if is_linked_to(entries) and not is_linked_to(container.OneTimeArray):
        entry_order = [rows[idx].ArrayIdx for idx in new_order if idx in items]
        entry_order += [idx for idx in range(len(entries)) if idx not in entry_order]
        for row in new_rows:
            if row.Kind == ITEM_ROW:
                row.ArrayIdx = entry_order.index(row.ArrayIdx)
        container.SortableArray = [entries[idx] for idx in entry_order]
    container.TextEntries = new_rows


def _get_movie_def() -> UObject:
    try:
        movie_def = unrealsdk.find_object("VendingMachineGFxDefinition", MOVIE_DEF_PATH)
    except ValueError:
        unrealsdk.load_package(MOVIE_DEF_PACKAGE)
        movie_def = unrealsdk.find_object("VendingMachineGFxDefinition", MOVIE_DEF_PATH)
    movie_def.ObjectFlags |= ObjectFlags.KEEP_ALIVE
    return movie_def


def _get_machine() -> UObject:
    global _temp_machine
    for machine in unrealsdk.find_all("WillowVendingMachine", exact=False):
        if not str(machine.Name).startswith("Default__") and not machine.bDeleteMe:
            return machine

    _temp_machine = get_pc().Spawn(unrealsdk.find_class("WillowVendingMachine"))
    if _temp_machine is None:
        raise RuntimeError("couldn't find or create a vending machine")
    _temp_machine.SetHidden(True)
    _temp_machine.SetCollision(False, False)
    return _temp_machine


def _cleanup() -> None:
    global _callbacks, _movie, _closing, _page, _temp_machine
    for x in _hooks:
        x.disable()
    machine = _temp_machine
    _callbacks = _movie = _page = _temp_machine = None
    _closing = False
    if machine is not None:
        machine.Destroy()


def _is_comparing(movie: UObject) -> bool:
    return movie.ChangingCard == COMPARING_CARD


def _set_text(movie: UObject, name: str, text: str) -> None:
    movie.SetVariableString(f"{movie.ContainerName}.{name}.text", text)


# ---------------------------------------------------------------------------------------------------
# Contents
# ---------------------------------------------------------------------------------------------------
@hook("WillowGame.VendingMachineGFxMovie:PopulateThingLists")
def _populate(obj: UObject, *_: Any) -> type[Block]:
    global _page
    # Never fall back to the default, it'd fill the menu with a real vendor's items
    page: Page | None = None
    try:
        if _callbacks is not None:
            page = _callbacks.get_page()
    except Exception as ex:  # noqa: BLE001
        logging.error(f"[Lemon Vendor] failed to fill the menu: {ex!r}")
    _page = page

    obj.PersonalThings = []
    obj.ShopItems = (
        []
        if page is None
        else [unrealsdk.make_struct("ShopItemData", Item=x, Price=0) for x in page.items]
    )
    featured = obj.ItemOfTheDayData
    featured.Item = None if page is None else page.featured
    featured.Price = 0
    obj.CheckInvMarkedJunk()
    return Block


@hook("WillowGame.VendingMachineGFxMovie:SetupContainerWithShopThings", Type.POST)
def _after_fill_shop(
    obj: UObject,
    args: WrappedStruct,
    _ret: Any,
    _func: BoundFunction,
) -> None:
    # The game has its own order while comparing, with the item you picked at the top
    if not _is_comparing(obj):
        _fix_order(args.Container)


# Comparing adds the player's items to the end of the list, under their own headers
@hook("WillowGame.VendingMachineGFxMovie:extCompare")
def _before_compare(obj: UObject, *_: Any) -> None:
    if _is_comparing(obj):
        return
    try:
        # Get these now, rather than with everything else, so that they're always up to date
        _, readied, unreadied, items = get_pc().GetInventoryLists([], [], [])
        obj.PersonalThings = [x for x in (*readied, *unreadied, *items) if x is not None]
    except Exception as ex:  # noqa: BLE001
        # You can still compare with everything else in the shop
        logging.error(f"[Lemon Vendor] failed to get your items to compare with: {ex!r}")


# We always use the same order, so that items are easy to find
@hook("WillowGame.VendingMachineGFxMovie:extToggleSort")
def _block_sort(*_: Any) -> type[Block]:
    return Block


# Runs on a timer, to keep up to date with the machine
@hook("WillowGame.VendingMachineGFxMovie:RefreshVendingMachine")
def _block_refresh(*_: Any) -> type[Block]:
    return Block


# Whatever machine we found, always use the layout of a weapon vendor. The medical one replaces
# parts of the menu with your health.
@hook("WillowGame.WillowVendingMachine:GetShopType")
def _force_shop_type(*_: Any) -> tuple[type[Block], Any]:
    return Block, unrealsdk.find_enum("EShopType").SType_Weapons


# ---------------------------------------------------------------------------------------------------
# Text
# ---------------------------------------------------------------------------------------------------
@hook("WillowGame.VendingMachineGFxMovie:SetTabDisplay")
def _set_tab_display(*_: Any) -> type[Block]:
    # This runs before the lists get filled, so do it alongside the timer instead
    return Block


@hook("WillowGame.VendingMachineGFxMovie:UpdateTimeRemaining")
def _set_timer(obj: UObject, *_: Any) -> type[Block]:
    if _page is not None:
        _set_text(obj, "timer.timer", _page.counter)
        _set_text(obj, "tab", _page.title)
    return Block


@hook("WillowGame.VendingMachineGFxMovie:SetItemOfTheDay", Type.POST)
def _set_featured_label(obj: UObject, *_: Any) -> None:
    if _page is not None and not _is_comparing(obj):
        _set_text(obj, "rightSideLabel", _page.featured_label)
        _set_text(obj, "visit1", _page.featured_name)


# ---------------------------------------------------------------------------------------------------
# Input
# ---------------------------------------------------------------------------------------------------
@hook("WillowGame.VendingMachineGFxMovie:extGotoTab")
def _on_tab(
    obj: UObject,
    args: WrappedStruct,
    _ret: Any,
    _func: BoundFunction,
) -> type[Block]:
    if _callbacks is None or dialog.is_busy():
        return Block

    if _is_comparing(obj):
        # Same as the default. This plays an animation, so we can't change tab at the same time.
        obj.AS_LeaveCompare()
        return Block

    # Clicking a header gives you its name instead of a direction. "buy" is always the active one.
    direction = {"right": 1, "sell": 1, "left": -1, "buyback": -1}.get(str(args.Tab).lower())
    if direction is not None:
        try:
            _callbacks.on_change_tab(direction)
            refresh(obj)
        except Exception as ex:  # noqa: BLE001
            logging.error(f"[Lemon Vendor] failed to change tab: {ex!r}")
            obj.Close()
    return Block


@hook("WillowGame.VendingMachineGFxMovie:extConfirmOK")
def _on_confirm(obj: UObject, *_: Any) -> type[Block]:
    # Always block this, the default tries to actually buy the item
    item = obj.AttemptedShopOperationThing
    obj.AttemptedShopOperationThing = None
    try:
        obj.PotentiallyFadeConfirm()
        if _callbacks is not None and item is not None and not dialog.is_busy():
            _callbacks.on_select(item)
            refresh(obj, keep_position=True)
    except Exception as ex:  # noqa: BLE001
        logging.error(f"[Lemon Vendor] failed to take the item: {ex!r}")
        obj.Close()
    return Block


# Only called when the user leaves the menu, not when it's closed by anything else
@hook("WillowGame.VendingMachineGFxMovie:extHide")
def _on_exit(*_: Any) -> type[Block] | None:
    global _closing
    if dialog.is_busy():
        return Block
    if _callbacks is None or _callbacks.on_exit():
        _closing = _callbacks is not None
        return None
    return Block


@hook("WillowGame.VendingMachineGFxMovie:OnClose", Type.POST_UNCONDITIONAL)
def _on_close(*_: Any) -> None:
    callbacks = _callbacks
    _cleanup()
    if callbacks is not None:
        callbacks.on_close()


_hooks = (
    _populate,
    _after_fill_shop,
    _before_compare,
    _block_sort,
    _block_refresh,
    _force_shop_type,
    _set_tab_display,
    _set_timer,
    _set_featured_label,
    _on_tab,
    _on_confirm,
    _on_exit,
    _on_close,
)
