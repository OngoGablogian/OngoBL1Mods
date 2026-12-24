"""The editing session: ties the vendor menu to the item being edited."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial

from mods_base import get_pc
from unrealsdk import logging
from unrealsdk.unreal import UObject, WeakPointer, WrappedStruct

from . import dialog, vendor_movie
from .codes import export_code
from .inventory import create_item, has_backpack_room, replace_item, spawn_preview
from .parts import (
    LEVEL,
    MANUFACTURER,
    QUALITY,
    Candidate,
    Slot,
    card_level,
    describe_changes,
    get_candidates,
    get_slots,
    has_unique_name,
    is_artifact,
    is_weapon,
    label_of,
    name_slots,
    path_of,
    quality_of,
    survives_loading,
    unpack_grade,
)
from .ticks import run_later

# The most changes to list when asking if to apply them
MAX_LISTED_CHANGES = 8


def discard_preview(item: UObject) -> None:
    """Destroys a preview item, once the menu's had time to stop drawing it."""

    def destroy(ptr: WeakPointer) -> None:
        inner = ptr()
        if inner is not None and not inner.bDeleteMe:
            inner.Destroy()

    run_later(partial(destroy, WeakPointer(item)))


class Session:
    # The real item. Never touched until you confirm your changes.
    item: UObject
    # A preview item with all the changes so far
    draft: UObject

    slots: list[Slot]
    slot_idx: int
    # If to leave the name alone, instead of keeping it in line with the parts
    keep_name: bool
    # Every part each slot's had this session, so that you can always go back to them
    past_parts: dict[Slot, list[UObject | None]]

    previews: list[tuple[UObject, Candidate]]
    page: vendor_movie.Page | None

    # Set if we failed to apply the changes
    error: str | None

    def __init__(self, item: UObject) -> None:
        self.item = item
        self.slots = get_slots(item)
        if not self.slots:
            raise RuntimeError("there's nothing to change on this item")
        self.slot_idx = 0
        # Name parts carry stats, and are what make a lot of uniques unique, so leave those alone
        # We already rename artifacts to match their element
        self.keep_name = is_artifact(item) or has_unique_name(
            item.DefinitionData,
            name_slots(item),
        )
        self.past_parts = {}
        self.previews = []
        self.page = None
        self.error = None
        self.draft = self.spawn_draft(item.DefinitionData)

    @property
    def slot(self) -> Slot:
        return self.slots[self.slot_idx]

    def spawn_draft(self, def_data: WrappedStruct) -> UObject:
        draft = spawn_preview(self.item.Class, def_data)
        # This isn't part of the definition data, but does affect what parts are available
        draft.PartListCollection = self.item.PartListCollection
        return draft

    def discard_previews(self) -> None:
        for preview, _ in self.previews:
            discard_preview(preview)
        self.previews = []
        self.page = None

    # Called every time the menu redraws, including when nothing changed, e.g. after comparing
    def get_page(self) -> vendor_movie.Page:
        if self.page is not None:
            return self.page

        slot = self.slot
        for candidate in get_candidates(self.draft, slot, self.past_parts.get(slot, ())):
            preview = spawn_preview(
                self.item.Class,
                candidate.def_data,
                regenerate_names=not (
                    slot.is_name or slot is QUALITY or self.keep_name or candidate.is_current
                ),
            )
            if int(preview.GetExpLevel()) != candidate.level:
                logging.dev_warning(f"[Vendor Edit] skipping {candidate.label}: wrong level")
                discard_preview(preview)
                continue
            self.previews.append((preview, candidate))

        return self.update_page()

    def update_page(self) -> vendor_movie.Page:
        self.page = vendor_movie.Page(
            title=self.slot.label,
            # This goes in the box for the item of the day's timer, which only fits about "12:34"
            counter=f"{self.slot_idx + 1}/{len(self.slots)}",
            featured=self.draft,
            featured_label="Edited" if describe_changes(self.item, self.draft) else "Current",
            items=[x for x, _ in self.previews],
            current=next((x for x, candidate in self.previews if candidate.is_current), None),
            describe=self.describe,
        )
        return self.page

    def is_original(self, candidate: Candidate) -> bool:
        if self.slot is LEVEL:
            return candidate.level == int(self.item.GetExpLevel())
        if self.slot is QUALITY:
            grade = int(candidate.def_data.ManufacturerGradeIndex)
            return unpack_grade(grade)[0] == quality_of(self.item)
        original, part = (
            getattr(x, self.slot.field) for x in (self.item.DefinitionData, candidate.def_data)
        )
        return path_of(original) == path_of(part)

    def describe(self, item: UObject) -> str:
        for preview, candidate in self.previews:
            if preview != item:
                continue
            if candidate.is_current:
                return f"{candidate.label} (Current)"
            if self.is_original(candidate):
                return f"{candidate.label} (Original)"
            return candidate.label

        if self.slot is LEVEL:
            return f"Level {card_level(int(self.draft.GetExpLevel()))}"
        if self.slot is QUALITY:
            return f"Quality {quality_of(self.draft)}"
        return label_of(self.slot, getattr(self.draft.DefinitionData, self.slot.field))

    def on_change_tab(self, direction: int) -> None:
        self.slot_idx = (self.slot_idx + direction) % len(self.slots)
        self.discard_previews()

    def on_select(self, item: UObject) -> None:
        picked = next((x for preview, x in self.previews if preview == item), None)
        if picked is None or picked.is_current:
            return  # Picked the current item, nothing to do

        slot = self.slot
        old_draft = self.draft
        self.draft = self.spawn_draft(item.DefinitionData)
        discard_preview(old_draft)

        if slot not in (LEVEL, QUALITY, MANUFACTURER):
            self.past_parts.setdefault(slot, []).append(
                getattr(old_draft.DefinitionData, slot.field),
            )
        if slot.is_name:
            self.keep_name = True

        # This may have changed what other parts are available
        self.slots = get_slots(self.draft)
        self.slot_idx = self.slots.index(slot) if slot in self.slots else 0

        if slot is MANUFACTURER:
            # The new one might not be able to use the old one's parts
            self.past_parts.clear()
        if slot in (LEVEL, MANUFACTURER) or self.slot != slot:
            self.discard_previews()
            return

        # Swapping a part doesn't change what the others in the same slot would give you, so keep
        # the list exactly as it is, and just update which one's current
        for _, candidate in self.previews:
            candidate.is_current = candidate is picked
        self.update_page()

    def on_exit(self) -> bool:
        if not describe_changes(self.item, self.draft):
            return True
        # Can't open another menu from inside this one's input handler
        run_later(self.ask_to_apply)
        return False

    def ask_to_apply(self) -> None:
        if not vendor_movie.is_open() or dialog.is_busy():
            return

        changes = describe_changes(self.item, self.draft)
        lines = changes[:MAX_LISTED_CHANGES]
        if len(changes) > len(lines):
            lines.append(f"...and {len(changes) - len(lines)} more")
        if self.item.bReadied and not self.draft.CanBeUsedBy(get_pc().GetInventoryPawn()):
            lines += [
                "",
                "You can't equip this at its new level, so applying moves it to your backpack.",
            ]

        if not survives_loading(self.draft.DefinitionData, weapon=is_weapon(self.item)):
            logging.warning(
                f"[Vendor Edit] fails the game's own check: {export_code(self.draft).split()}",
            )
            lines += ["", "WARNING: The game will delete this item when you next load your save."]

        options = {"Apply Changes": self.apply}
        if has_backpack_room():
            options["Save as Copy"] = self.save_copy
        else:
            lines += ["", "Your backpack is full, so you can't save this as a copy."]
        # The dialog only fits four buttons on a page
        options |= {"Discard Changes": vendor_movie.close, "Keep Editing": lambda: None}

        try:
            dialog.ask(
                "Apply your changes?",
                "\n".join(lines),
                options,
            )
        except Exception as ex:  # noqa: BLE001
            # Don't leave you stuck in the menu
            self.error = f"couldn't ask if to apply your changes, so they were discarded: {ex}"
            vendor_movie.close()

    def apply(self) -> None:
        # The menu could've been closed by something else while the dialog was open
        if not vendor_movie.is_open():
            return
        changes = describe_changes(self.item, self.draft)
        try:
            new_item = replace_item(self.item, self.draft.DefinitionData)
            logging.info(
                f"[Vendor Edit] edited {new_item.GetShortHumanReadableName()}: "
                + ", ".join(changes),
            )
        except Exception as ex:  # noqa: BLE001
            self.error = f"couldn't apply your changes: {ex}"
        finally:
            vendor_movie.close()

    def save_copy(self) -> None:
        """Adds the edited item to your backpack as a new item, leaving the original alone."""
        if not vendor_movie.is_open():
            return
        changes = describe_changes(self.item, self.draft)
        try:
            new_item = create_item(self.draft.DefinitionData, weapon=is_weapon(self.item))
            logging.info(
                f"[Vendor Edit] saved a copy of {new_item.GetShortHumanReadableName()}: "
                + ", ".join(changes),
            )
        except Exception as ex:  # noqa: BLE001
            self.error = f"couldn't save a copy: {ex}"
        finally:
            vendor_movie.close()


def open_editor(item: UObject, weapon_slot: int, on_close: Callable[[], None]) -> None:
    """
    Opens the editor.

    Args:
        item: The item to edit.
        weapon_slot: The slot of the weapon to switch back to when done.
        on_close: Called when the menu's closed.
    """
    session = Session(item)

    def close_session() -> None:
        session.discard_previews()
        discard_preview(session.draft)
        if session.error is not None:
            run_later(partial(dialog.show_error, session.error))
        else:
            on_close()

    try:
        vendor_movie.show(
            vendor_movie.Callbacks(
                get_page=session.get_page,
                on_change_tab=session.on_change_tab,
                on_select=session.on_select,
                on_exit=session.on_exit,
                on_close=close_session,
            ),
        )
    except Exception:
        session.discard_previews()
        discard_preview(session.draft)
        raise
    # Menus put your weapon away, and get it back out when closed. We got here straight from another
    # menu, so this one would've seen your hands empty.
    get_pc().ActiveWeaponSlot = weapon_slot
