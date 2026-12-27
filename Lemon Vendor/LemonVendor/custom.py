"""Reads the user's own list of items, from a text file in the settings folder."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from mods_base import SETTINGS_DIR
from unrealsdk import logging

from .codes import ITEM_FIELDS, NUM_TRAILING, WEAPON_FIELDS

CUSTOM_FILE = SETTINGS_DIR / "LemonVendorCustom.txt"

TEMPLATE = """\
# Lemon Vendor custom items
#
# Paste item codes below to show them in the Custom tab. These are the same codes Vendor Edit
# copies, with one value per line. Leave a blank line between items.
#
# You can put a name on the line above a code. Without one, the item's own name is used.
# Lines starting with # are ignored. Changes show up the next time you open the Lemon Vendor.
#
# Items are grouped by type: weapons, shields, grenade mods, class mods, artifacts, then upgrades.
# Within each type, they're in the same order as this file.

"""

RE_PATH = re.compile(r"[A-Za-z_][\w\-]*(\.[\w\-]+)+")
RE_NUMBER = re.compile(r"-?\d+")

# Newer codes have two extra numbers, for if the item's marked as junk or locked
MAX_NUMBERS = NUM_TRAILING + 2


@dataclass
class CustomItem:
    name: str | None
    code: str
    line: int


@dataclass
class _Parser:
    items: list[CustomItem] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    name: str | None = None
    # The line the current item starts on
    line: int = 0
    parts: list[str] = field(default_factory=list)
    numbers: list[str] = field(default_factory=list)

    def finish(self) -> None:
        """Adds the current item, if there is one."""
        name, parts, numbers = self.name, self.parts, self.numbers
        self.name, self.parts, self.numbers = None, [], []
        if name is None and not parts:
            return

        where = f"line {self.line}" + ("" if name is None else f" ({name})")
        if not parts:
            self.problems.append(f"{where}: there's no item code under this name")
        elif len(parts) not in (len(WEAPON_FIELDS), len(ITEM_FIELDS)):
            self.problems.append(
                f"{where}: the code has {len(parts)} part(s), it should have {len(WEAPON_FIELDS)} for"
                f" a weapon or {len(ITEM_FIELDS)} for anything else",
            )
        elif len(numbers) < NUM_TRAILING:
            self.problems.append(f"{where}: the code doesn't end in {NUM_TRAILING} numbers")
        else:
            code = "\n".join(parts + numbers[:NUM_TRAILING])
            self.items.append(CustomItem(name, code, self.line))

    def feed(self, idx: int, line: str) -> None:
        line = line.strip()
        if line.startswith("#"):
            return
        if not line:
            # Allow blank lines anywhere except after a code
            if self.numbers:
                self.finish()
            return

        words = line.split()
        is_code = all(
            x.lower() == "none" or RE_PATH.fullmatch(x) or RE_NUMBER.fullmatch(x) for x in words
        )
        # Every code starts with a path, so until we see one anything else has to be a name
        if not is_code or (not self.parts and not RE_PATH.fullmatch(words[0])):
            self.finish()
            self.name, self.line = line, idx
            return

        for word in words:
            if RE_NUMBER.fullmatch(word):
                if len(self.numbers) < MAX_NUMBERS:
                    self.numbers.append(word)
                continue
            if self.numbers:
                self.finish()
            if not self.parts and self.name is None:
                self.line = idx
            self.parts.append(word)


def parse_custom(text: str) -> tuple[list[CustomItem], list[str]]:
    """
    Parses a list of custom items.

    Args:
        text: The contents of the file.
    Returns:
        A tuple of the items, and descriptions of anything which couldn't be understood.
    """
    parser = _Parser()
    for idx, line in enumerate(text.splitlines(), start=1):
        parser.feed(idx, line)
    parser.finish()
    return parser.items, parser.problems


def create_custom_file() -> None:
    """Creates an empty custom item file, if there isn't one already."""
    try:
        with CUSTOM_FILE.open("x", encoding="utf-8") as file:
            file.write(TEMPLATE)
    except FileExistsError:
        pass
    except OSError as ex:
        logging.warning(f"[Lemon Vendor] couldn't create {CUSTOM_FILE.name}: {ex}")


def read_custom() -> tuple[list[CustomItem], list[str]]:
    """Reads the custom item file. Returns the same as `parse_custom`."""
    create_custom_file()
    try:
        data = CUSTOM_FILE.read_bytes()
    except OSError as ex:
        return [], [f"couldn't read the file: {ex}"]
    # Notepad may save as either of these
    is_utf16 = data.startswith((b"\xff\xfe", b"\xfe\xff"))
    return parse_custom(data.decode("utf-16" if is_utf16 else "utf-8-sig", "replace"))
