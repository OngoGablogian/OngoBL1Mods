"""The editing session: ties the vendor menu to the item being edited."""

from __future__ import annotations

from collections.abc import Callable
from copy import copy
from functools import partial

from mods_base import get_pc
from unrealsdk import logging
from unrealsdk.unreal import UObject, WeakPointer, WrappedStruct

from . import dialog, vendor_movie
from .codes import export_code
from .inventory import create_item, has_backpack_room, replace_item, spawn_preview
from .legit import LegitRules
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
from .repair import repair
from .ticks import run_later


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
    # Set in legit mode, to only offer what the item can drop with
    rules: LegitRules | None
    # What the item can drop with, no matter the mode, to replace parts the game doesn't accept
    drop_rules: LegitRules
    # The names the game would pick for the current draft, by field. None if not worked out yet.
    natural_names: dict[str, str] | None
    # Every part each slot's had this session, so that you can always go back to them
    past_parts: dict[Slot, list[UObject | None]]
    # What we last logged as hidden from each tab
    logged: dict[Slot, str]

    previews: list[tuple[UObject, Candidate]]
    page: vendor_movie.Page | None

    # Set if we failed to apply the changes
    error: str | None

    def __init__(self, item: UObject, *, legit: bool) -> None:
        self.item = item
        self.slot_idx = 0
        # Name parts carry stats, and are what make a lot of uniques unique, so leave those alone
        # We already rename artifacts to match their element
        self.keep_name = is_artifact(item) or has_unique_name(
            item.DefinitionData,
            name_slots(item),
        )
        self.past_parts = {}
        self.logged = {}
        self.previews = []
        self.page = None
        self.error = None
        self.drop_rules = LegitRules(item)
        self.rules = self.drop_rules if legit else None
        self.natural_names = None
        self.draft = self.spawn_draft(item.DefinitionData)
        try:
            if self.rules is not None:
                self.rules.log_summary(item)
            self.slots = self.find_slots()
            if not self.slots:
                raise RuntimeError(
                    "there's nothing else this item can drop with"
                    if legit
                    else "there's nothing to change on this item",
                )
        except Exception:
            discard_preview(self.draft)
            raise

    @property
    def slot(self) -> Slot:
        return self.slots[self.slot_idx]

    def spawn_draft(self, def_data: WrappedStruct) -> UObject:
        draft = spawn_preview(self.item.Class, def_data)
        # This isn't part of the definition data, but does affect what parts are available
        draft.PartListCollection = self.item.PartListCollection
        return draft

    def spawn_candidate(self, candidate: Candidate) -> UObject:
        """Creates the preview for one of the current tab's options."""
        return spawn_preview(
            self.item.Class,
            candidate.def_data,
            # Only parts and manufacturers affect the name. The game's pick might not match the
            # item's current name, so don't let anything else trigger it.
            regenerate_names=not (
                self.keep_name
                or candidate.is_current
                or self.slot.is_name
                or self.slot in (LEVEL, QUALITY)
            ),
        )

    def survives(self, def_data: WrappedStruct) -> bool:
        return survives_loading(def_data, weapon=is_weapon(self.item))

    def check_name(self, preview: UObject, candidate: Candidate) -> UObject:
        """
        Goes back to the current name if the one the game picked would get the item deleted.

        Returns:
            The preview to use, which may be a new one.
        """
        if self.survives(preview.DefinitionData) or not self.survives(candidate.def_data):
            return preview
        discard_preview(preview)
        return spawn_preview(self.item.Class, candidate.def_data)

    def repair_manufacturer(self, candidate: Candidate) -> bool:
        """
        Swaps any parts the game won't accept from a new manufacturer.

        Returns:
            True if the game accepts the item.
        """

        def finalize(def_data: WrappedStruct, regenerate: bool) -> WrappedStruct:
            if not regenerate:
                return def_data
            temp = spawn_preview(self.item.Class, def_data, regenerate_names=True)
            final = copy(temp.DefinitionData)
            discard_preview(temp)
            return final

        try:
            result = repair(
                candidate.def_data,
                candidate.level,
                self.drop_rules,
                self.draft,
                keep_name=self.keep_name,
                weapon=is_weapon(self.item),
                finalize=finalize,
            )
        except Exception as ex:  # noqa: BLE001
            # Don't let one odd item stop the whole menu from opening
            logging.warning(f"[Vendor Edit] couldn't check {candidate.label}: {ex!r}")
            return False
        if result is None:
            return False
        candidate.def_data, regenerate = result
        if regenerate and self.keep_name:
            candidate.def_data = finalize(candidate.def_data, True)
        return True

    def remove_deleted(self, slot: Slot, candidates: list[Candidate]) -> list[Candidate]:
        """Removes anything the game would delete the item for."""
        if slot is MANUFACTURER:
            kept = [x for x in candidates if x.is_current or self.repair_manufacturer(x)]
        elif self.survives(self.draft.DefinitionData):
            kept = [
                x
                for x in candidates
                if x.is_current or self.is_original(slot, x) or self.survives(x.def_data)
            ]
        else:
            # It's already broken, so this can't tell us anything about a single part
            return candidates
        if len(kept) < len(candidates):
            removed = ", ".join(x.label for x in candidates if not any(x is y for y in kept))
            # This runs after every change, so only log it when it's something new
            if self.logged.get(slot) != removed:
                self.logged[slot] = removed
                logging.info(
                    f"[Vendor Edit] hid what the game won't accept, {slot.label}: {removed}"
                )
        return kept

    def find_slots(self) -> list[Slot]:
        """Gets all the tabs to show, which are those with at least one alternative."""
        return [x for x in get_slots(self.draft) if len(self.find_candidates(x)) > 1]

    def find_candidates(self, slot: Slot) -> list[Candidate]:
        """Gets everything to offer in a tab."""
        candidates = get_candidates(self.draft, slot, self.past_parts.get(slot, ()))
        # Even in legit mode, you can pick any level and quality
        if slot is LEVEL:
            return candidates
        if slot is QUALITY:
            # A few items only have the one, e.g. the Mug Shot
            return self.remove_deleted(slot, candidates)

        if slot is MANUFACTURER and self.rules is not None:
            for candidate in candidates:
                if not candidate.is_current:
                    self.rules.fix_parts(candidate, self.draft)
        candidates = self.remove_deleted(slot, candidates)
        if self.rules is None:
            return candidates
        # You can always go back to what the item started with
        return [
            x
            for x in candidates
            if x.is_current
            or self.is_original(slot, x)
            or (
                self.is_natural_name(slot, x)
                if slot.is_name
                else self.rules.is_ok(slot, x, self.draft)
            )
        ]

    def is_natural_name(self, slot: Slot, candidate: Candidate) -> bool:
        """Checks if a name is the one the game would pick for the current parts."""
        if self.keep_name:
            return False
        if self.natural_names is None:
            preview = spawn_preview(
                self.item.Class,
                self.draft.DefinitionData,
                regenerate_names=True,
            )
            self.natural_names = {
                x.field: path_of(getattr(preview.DefinitionData, x.field))
                for x in name_slots(self.item)
            }
            discard_preview(preview)
        return path_of(getattr(candidate.def_data, slot.field)) == self.natural_names[slot.field]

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
        for candidate in self.find_candidates(slot):
            preview = self.spawn_candidate(candidate)
            if slot not in (LEVEL, QUALITY) and not candidate.is_current:
                preview = self.check_name(preview, candidate)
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
            items=[x for x, _ in self.previews],
            current=next((x for x, candidate in self.previews if candidate.is_current), None),
            describe=self.describe,
        )
        return self.page

    def is_original(self, slot: Slot, candidate: Candidate) -> bool:
        if slot is LEVEL:
            return candidate.level == int(self.item.GetExpLevel())
        if slot is QUALITY:
            grade = int(candidate.def_data.ManufacturerGradeIndex)
            return unpack_grade(grade)[0] == quality_of(self.item)
        original, part = (
            getattr(x, slot.field) for x in (self.item.DefinitionData, candidate.def_data)
        )
        return path_of(original) == path_of(part)

    def describe(self, item: UObject) -> str:
        for preview, candidate in self.previews:
            if preview != item:
                continue
            if candidate.is_current:
                return f"{candidate.label} (Current)"
            if self.is_original(self.slot, candidate):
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
        # In legit mode you can only pick the game's own name, so let it keep updating
        if slot.is_name and self.rules is None:
            self.keep_name = True
        self.natural_names = None

        # This may have changed what other parts are available
        self.slots = self.find_slots()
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

        # These go above the changes, since they're more important
        notes: list[str] = []
        if self.item.bReadied and not self.draft.CanBeUsedBy(get_pc().GetInventoryPawn()):
            notes.append("Applying moves this to your backpack, its level is too high to equip.")

        if not survives_loading(self.draft.DefinitionData, weapon=is_weapon(self.item)):
            logging.warning(
                f"[Vendor Edit] fails the game's own check: {export_code(self.draft).split()}",
            )
            notes.insert(0, "WARNING: The game will delete this item when you next load your save.")

        options = {"Apply Changes": self.apply}
        if has_backpack_room():
            options["Save as Copy"] = self.save_copy
        else:
            notes.append("Your backpack is full, so you can't save a copy.")
        # The dialog only fits four buttons on a page
        options |= {"Discard Changes": vendor_movie.close, "Keep Editing": lambda: None}

        try:
            dialog.ask(
                "Apply your changes?",
                "\n\n".join((*notes, "\n".join(describe_changes(self.item, self.draft)))),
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


def open_editor(
    item: UObject,
    weapon_slot: int,
    on_close: Callable[[], None],
    *,
    legit: bool,
) -> None:
    """
    Opens the editor.

    Args:
        item: The item to edit.
        weapon_slot: The slot of the weapon to switch back to when done.
        on_close: Called when the menu's closed.
        legit: If to only offer what the item can drop with.
    """
    session = Session(item, legit=legit)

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
