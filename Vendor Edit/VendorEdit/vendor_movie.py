"""
Opens the game's vending machine menu, filled with whatever items we want.

The menu (VendingMachineGFxMovie) gets everything it shows from one function, PopulateThingLists,
and changes nothing itself: buying goes through extConfirmOK. Replacing those two is enough to turn
it into a generic item picker. The rest of the hooks here are just relabelling things.

The menu's tab buttons normally switch between buy/sell/buyback, we use them to switch lists.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import unrealsdk
from mods_base import ObjectFlags, get_pc, hook
from unrealsdk import logging
from unrealsdk.hooks import Block, Type
from unrealsdk.unreal import BoundFunction, UObject, WrappedStruct

from . import dialog
from .ticks import run_later

MOVIE_DEF_PACKAGE = "menus_vending"
MOVIE_DEF_PATH = "menus_vending.Definitions.VendingMachineDefinition"

COMPARING_CARD = 2

FEATURED_LABEL = "Current Part"


@dataclass
class Page:
    """Everything shown in the menu at one time."""

    title: str
    counter: str
    # The item in the item of the day slot
    featured: UObject
    # Always shown in this order
    items: Sequence[UObject]
    # Which of the items is the one currently in use, if any
    current: UObject | None
    # Given an item, gets the line of text shown above the item of the day
    describe: Callable[[UObject], str]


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
_page: Page | None = None
# A vending machine we had to create ourselves, since there weren't any in the level
_temp_machine: UObject | None = None


def is_open() -> bool:
    return _callbacks is not None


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
    _describe_highlighted(movie)


def _get_contents(container: UObject) -> list[tuple[int, UObject]]:
    """Gets the position and object of every item in a list, skipping any category headers."""
    return [
        (idx, obj)
        for idx in range(len(container.TextEntries))
        if (obj := container.GetObjectAtIndex(idx)) is not None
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


def _fix_order(container: UObject) -> None:
    """
    Puts a list back in the order we gave it.

    The game always sorts lists by rarity, and leaves ties in a random order. There's no option to
    turn that off, so instead swap round which item is in each position afterwards.
    """
    if _page is None:
        return
    before = [obj for _, obj in _get_contents(container)]
    after = [x for x in _page.items if x in before]
    if len(after) != len(before) or after == before:
        return

    # The list keeps items in the order they were added, plus a sorted copy. Changing the item
    # everywhere it's mentioned works no matter how the two are linked.
    for entry in (*container.SortableArray, *container.OneTimeArray):
        old = entry.Data
        if old is not None and old in before:
            entry.Data = after[before.index(old)]

    if [obj for _, obj in _get_contents(container)] != after:
        logging.dev_warning("[Vendor Edit] couldn't fix the order of the list")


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
    global _callbacks, _movie, _page, _temp_machine
    for x in _hooks:
        x.disable()
    machine = _temp_machine
    _callbacks = _movie = _page = _temp_machine = None
    if machine is not None:
        machine.Destroy()


def _is_comparing(movie: UObject) -> bool:
    return movie.ChangingCard == COMPARING_CARD


def _set_text(movie: UObject, name: str, text: str) -> None:
    movie.SetVariableString(f"{movie.ContainerName}.{name}.text", text)


def _describe_highlighted(movie: UObject) -> None:
    if _page is None or _is_comparing(movie):
        return
    if movie.bOnItemOfTheDay:
        item = _page.featured
    elif movie.ActiveTextList is not None:
        item = movie.ActiveTextList.GetHighlightedObject()
    else:
        item = None
    _set_text(movie, "visit1", "" if item is None else _page.describe(item))
    # The menu fills this in by itself, so it's not one of the ones the game's script knows about
    _set_text(movie, "itemOfTheDayText", FEATURED_LABEL)


def _describe_later() -> None:
    if _movie is not None:
        _describe_highlighted(_movie)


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
        logging.error(f"[Vendor Edit] failed to fill the menu: {ex!r}")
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
    _obj: UObject,
    args: WrappedStruct,
    _ret: Any,
    _func: BoundFunction,
) -> None:
    _fix_order(args.Container)


# While comparing, the game adds the player's items on top of the above, then sorts again
@hook("WillowGame.VendingMachineGFxMovie:SetupContainerWithPersonalThings", Type.POST)
def _after_fill_personal(
    _obj: UObject,
    args: WrappedStruct,
    _ret: Any,
    _func: BoundFunction,
) -> None:
    _fix_order(args.Container)


# We always use the same order, so changing how it's sorted would only move your selection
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
    _describe_highlighted(obj)
    # When it opens, the menu may only fill in its own label after this
    run_later(_describe_later)


@hook("WillowGame.VendingMachineGFxMovie:UpdateCardPanelWithCurrentActiveListEntry", Type.POST)
def _on_highlight_item(obj: UObject, *_: Any) -> None:
    _describe_highlighted(obj)


@hook("WillowGame.VendingMachineGFxMovie:UpdateCardPanelWithItemOfTheDay", Type.POST)
def _on_highlight_featured(obj: UObject, *_: Any) -> None:
    _describe_highlighted(obj)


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
            logging.error(f"[Vendor Edit] failed to change tab: {ex!r}")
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
        logging.error(f"[Vendor Edit] failed to edit the item: {ex!r}")
        # We can't tell what state the item's in, don't let any more edits happen
        obj.Close()
    return Block


# Only called when the user leaves the menu, not when it's closed by anything else
@hook("WillowGame.VendingMachineGFxMovie:extHide")
def _on_exit(*_: Any) -> type[Block] | None:
    if dialog.is_busy():
        return Block
    if _callbacks is None or _callbacks.on_exit():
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
    _after_fill_personal,
    _block_sort,
    _block_refresh,
    _force_shop_type,
    _set_tab_display,
    _set_timer,
    _set_featured_label,
    _on_highlight_item,
    _on_highlight_featured,
    _on_tab,
    _on_confirm,
    _on_exit,
    _on_close,
)
