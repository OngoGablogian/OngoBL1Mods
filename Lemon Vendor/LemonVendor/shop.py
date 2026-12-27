"""The shop itself: fills the vendor menu from the database, one category per tab."""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

import unrealsdk
from unrealsdk import logging
from unrealsdk.unreal import UClass, UObject, WeakPointer, WrappedStruct

from . import dialog, vendor_movie
from .codes import parse_code, survives_loading
from .custom import CUSTOM_FILE, read_custom
from .database import ITEMS
from .gear import (
    SUPPORTED_ITEMS,
    WEAPON_TYPE,
    get_item_type,
    is_artifact,
    is_supported,
    match_artifact_balance,
)
from .inventory import create_item, has_backpack_room, spawn_preview
from .ticks import run_later

CUSTOM_CATEGORY = "Custom"

# How long to let the menu finish opening before showing something on top of it
OPEN_TICKS = 30

# The last set of problems with the custom items we told the user about, so we only do so once
_reported_problems: list[str] = []


@dataclass
class Entry:
    # Empty if we don't have one, until we get the game's one
    name: str
    code: str
    # These are filled in the first time we show the item
    weapon: bool = False
    def_data: WrappedStruct | None = None
    failed: bool = False

    def load(self) -> tuple[UClass, WrappedStruct]:
        """Gets the item's class and definition data. Throws if the game doesn't have it."""
        first_load = self.def_data is None
        if self.def_data is None:
            self.weapon, self.def_data = parse_code(self.code)
        if self.weapon:
            return unrealsdk.find_class("WillowWeapon"), self.def_data

        item_def = self.def_data.ItemDefinition
        cls = item_def.InventoryClass
        if not is_supported(cls, item_def):
            raise RuntimeError(f"Only {SUPPORTED_ITEMS} are supported.")
        if first_load and is_artifact(item_def):
            match_artifact_balance(self.def_data)
        return cls, self.def_data

    def get_type(self) -> int:
        """Gets which type of item this is, as a number to sort by. Must've been loaded already."""
        if self.weapon or self.def_data is None:
            return WEAPON_TYPE
        return get_item_type(self.def_data.ItemDefinition)


def discard_preview(item: UObject) -> None:
    """Destroys a preview item, once the menu's had time to stop drawing it."""

    def destroy(ptr: WeakPointer) -> None:
        inner = ptr()
        if inner is not None and not inner.bDeleteMe:
            inner.Destroy()

    run_later(partial(destroy, WeakPointer(item)))


class Shop:
    categories: list[tuple[str, list[Entry]]]
    category_idx: int

    # The items on display, with the featured one last
    previews: list[tuple[UObject, Entry]]
    last_taken: Entry | None
    # Any custom items we couldn't use
    problems: list[str]

    def __init__(self) -> None:
        self.categories = [
            (category, [Entry(name, code) for name, code in items])
            for category, items in ITEMS.items()
            if items
        ]
        self.problems = []
        if custom := self.load_custom():
            self.categories.append((CUSTOM_CATEGORY, custom))
        self.previews = []
        self.last_taken = None
        self.category_idx = -1
        self.change_category(1)

    def load_custom(self) -> list[Entry]:
        # Read this every time, so that you can edit it without restarting the game
        items, self.problems = read_custom()
        entries = []
        for item in items:
            entry = Entry(item.name or "", item.code)
            try:
                entry.load()
            except Exception as ex:  # noqa: BLE001
                where = f"line {item.line}" + (f" ({item.name})" if item.name else "")
                self.problems.append(f"{where}: {ex}")
            else:
                entries.append(entry)
        for problem in self.problems:
            logging.warning(f"[Lemon Vendor] {CUSTOM_FILE.name}, {problem}")
        return entries

    def report_problems(self) -> None:
        """Tells the user about any custom items we couldn't use, unless we already have."""
        global _reported_problems
        if self.problems == _reported_problems:
            return
        _reported_problems = self.problems
        if not self.problems:
            return
        count = len(self.problems)
        has_custom = self.categories[-1][0] == CUSTOM_CATEGORY
        run_later(
            partial(
                self.tell,
                f"Found {count} problem{'s' if count > 1 else ''} with your custom items:"
                f"\n\n{self.problems[0][:1].upper()}{self.problems[0][1:]}"
                + ("\n\nSee unrealsdk.log for the rest." if count > 1 else "")
                + f"\n\nPlease review your {CUSTOM_FILE.name} and make sure your code is correct."
                + ("" if has_custom else "\n\nThe Custom tab is hidden until an item works."),
            ),
            OPEN_TICKS,
        )

    def change_category(self, direction: int) -> None:
        """Moves to the next category which has something to show, and stocks it."""
        for _ in self.categories:
            self.category_idx = (self.category_idx + direction) % len(self.categories)
            self.discard_previews()
            self.last_taken = None
            if self.stock():
                return
        raise RuntimeError("none of the items could be loaded")

    def stock(self) -> bool:
        for entry in self.categories[self.category_idx][1]:
            if (preview := self.spawn(entry)) is not None:
                self.previews.append((preview, entry))
        if not self.previews:
            return False
        # This gets its own copy, the menu doesn't expect the same item in both places
        entry = random.choice(self.previews)[1]
        featured = self.spawn(entry)
        if featured is None:
            self.discard_previews()
            return False
        self.previews.append((featured, entry))
        return True

    def spawn(self, entry: Entry) -> UObject | None:
        if entry.failed:
            return None
        try:
            preview = spawn_preview(*entry.load())
            entry.name = entry.name or str(preview.GetShortHumanReadableName())
            return preview
        except Exception as ex:  # noqa: BLE001
            # Leave it out, but still show everything else
            logging.warning(
                f"[Lemon Vendor] skipping {entry.name}, it might be from a DLC you don't have: {ex}",
            )
            entry.failed = True
            return None

    def discard_previews(self) -> None:
        for preview, _ in self.previews:
            discard_preview(preview)
        self.previews = []

    # Called every time the menu redraws, including when nothing changed, e.g. after comparing
    def get_page(self) -> vendor_movie.Page:
        *stock, (featured, featured_entry) = self.previews
        # Custom items can be any mix of types. This keeps their order within each type.
        stock.sort(key=lambda x: x[1].get_type())
        return vendor_movie.Page(
            title=self.categories[self.category_idx][0],
            # This goes in the box for the item of the day's timer, which only fits about "12:34"
            counter=f"{self.category_idx + 1}/{len(self.categories)}",
            featured=featured,
            featured_label="Featured",
            featured_name=featured_entry.name,
            items=[x for x, _ in stock],
            types=[entry.get_type() for _, entry in stock],
            current=next((x for x, entry in stock if entry is self.last_taken), None),
        )

    def find_entry(self, item: UObject) -> Entry | None:
        return next((entry for preview, entry in self.previews if preview == item), None)

    def on_select(self, item: UObject) -> None:
        entry = self.find_entry(item)
        if entry is None or entry.def_data is None:
            return
        # Can't open another menu from inside this one's input handler, so do these later
        if not has_backpack_room():
            run_later(partial(self.tell, "Your backpack is full."))
            return
        if not survives_loading(entry.def_data, weapon=entry.weapon):
            logging.warning(f"[Lemon Vendor] {entry.name} fails the game's own check")
            run_later(partial(self.ask_to_take, entry))
            return
        self.take(entry)

    def take(self, entry: Entry) -> None:
        self.last_taken = entry
        try:
            create_item(entry.def_data, weapon=entry.weapon)  # type: ignore
        except Exception as ex:  # noqa: BLE001
            logging.error(f"[Lemon Vendor] couldn't create {entry.name}: {ex!r}")
            run_later(partial(self.tell, f"Couldn't create {entry.name}: {ex}"))
            return
        logging.info(f"[Lemon Vendor] added {entry.name}")

    def ask_to_take(self, entry: Entry) -> None:
        def take_anyway() -> None:
            # The menu could've been closed by something else while the dialog was open
            if vendor_movie.is_open():
                self.take(entry)
                vendor_movie.redraw()

        if vendor_movie.is_open() and not dialog.is_busy():
            dialog.ask(
                "Take this item?",
                f"WARNING: The game will delete {entry.name} when you next load your save, since its"
                " parts don't go together.",
                {"Take It": take_anyway, "Cancel": lambda: None},
            )

    def tell(self, message: str) -> None:
        if vendor_movie.is_open() and not dialog.is_busy():
            dialog.ask("Lemon Vendor", message, {"OK": lambda: None})


def open_shop(on_close: Callable[[], None]) -> None:
    """
    Opens the shop. Throws if unable to.

    Args:
        on_close: Called once the menu's fully closed.
    """
    if not any(ITEMS.values()):
        raise RuntimeError(
            "the item list is empty. Run Build Database.py, then install the LemonVendor.sdkmod it"
            " makes.",
        )

    shop = Shop()

    def close() -> None:
        shop.discard_previews()
        on_close()

    try:
        vendor_movie.show(
            vendor_movie.Callbacks(
                get_page=shop.get_page,
                on_change_tab=shop.change_category,
                on_select=shop.on_select,
                on_exit=lambda: True,
                on_close=close,
            ),
        )
    except Exception:
        shop.discard_previews()
        raise
    shop.report_problems()
