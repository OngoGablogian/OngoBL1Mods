"""
Builds the Lemon Vendor mod's item database from the item codes on lootlemon.com.

Run this from inside the "Lemon Vendor" folder, next to the "LemonVendor" folder:

    python "Build Database.py"

It downloads each Borderlands 1 item page once (slowly, to be polite to the site), finds the item
codes in it, writes them to LemonVendor/database.py, and packs LemonVendor.sdkmod. The mod itself never
needs the internet.

Pages are kept in "lootlemon_pages", so running it again only downloads what's missing. Delete that
folder to download everything again. Only needs Python 3.10 or later, nothing else to install.
"""

from __future__ import annotations

import html
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PACKAGE = ROOT / "LemonVendor"
PAGES = ROOT / "lootlemon_pages"
SDKMOD = ROOT / "LemonVendor.sdkmod"
DEBUG_ZIP = ROOT / "LemonVendor-debug.zip"

SITE = "https://www.lootlemon.com"
USER_AGENT = "LemonVendorDatabaseBuilder/1.0 (+https://github.com/OngoGablogian/OngoBL1Mods)"
DELAY = 1.5
# If none of the first few pages have a code we can read, there's no point downloading the rest
PROBE_PAGES = 3

# In the order the mod shows them
CATEGORIES = (
    "Assault Rifle",
    "Eridian",
    "Launcher",
    "Repeater",
    "Revolver",
    "Shotgun",
    "SMG",
    "Sniper",
    "Shields",
    "Grenades",
    "Class Mods",
)
GEAR = {"Shields": "shield", "Grenades": "grenade-mod", "Class Mods": "class-mod"}

# Everything listed on the site as of December 2026. New items get picked up from its list pages.
KNOWN = {
    "Assault Rifle": {
        "/weapon/ajaxs-spear-bl1": "Ajax's Spear",
        "/weapon/avenger-bl1": "Avenger",
        "/weapon/bastard-bl1": "Bastard",
        "/weapon/destroyer-bl1": "Destroyer",
        "/weapon/draco-bl1": "Draco",
        "/weapon/guardian-bl1": "Guardian",
        "/weapon/mug-shot-bl1": "Mug Shot",
        "/weapon/ogre-bl1": "Ogre",
        "/weapon/raven-bl1": "Raven",
        "/weapon/revolution-bl1": "Revolution",
        "/weapon/serpens-bl1": "Serpens",
        "/weapon/the-chopper-bl1": "The Chopper",
        "/weapon/the-meat-grinder-bl1": "The Meat Grinder",
        "/weapon/the-sentinel-bl1": "The Sentinel",
    },
    "Eridian": {
        "/weapon/blaster-bl1": "Blaster",
        "/weapon/cannon-bl1": "Cannon",
        "/weapon/fireball-bl1": "Fireball",
        "/weapon/firebomb-bl1": "Firebomb",
        "/weapon/flaregun-bl1": "Flaregun",
        "/weapon/glob-gun-bl1": "Glob Gun",
        "/weapon/lightning-bl1": "Lightning",
        "/weapon/mega-cannon-bl1": "Mega Cannon",
        "/weapon/rifle-bl1": "Rifle",
        "/weapon/rolling-spatter-gun-bl1": "Rolling Spatter Gun",
        "/weapon/splat-gun-bl1": "Splat Gun",
        "/weapon/stampeding-spatter-gun-bl1": "Stampeding Spatter",
        "/weapon/thunder-storm-bl1": "Thunder Storm",
    },
    "Launcher": {
        "/weapon/hive-mind-bl1": "Hive Mind",
        "/weapon/leviathan-bl1": "Leviathan",
        "/weapon/mongol-bl1": "Mongol",
        "/weapon/nidhogg-bl1": "Nidhogg",
        "/weapon/redemption-bl1": "Redemption",
        "/weapon/rhino-bl1": "Rhino",
        "/weapon/the-roaster-bl1": "The Roaster",
        "/weapon/undertaker-bl1": "Undertaker",
    },
    "Repeater": {
        "/weapon/athenas-wisdom-bl1": "Athena's Wisdom",
        "/weapon/chiquito-amigo-bl1": "Chiquito Amigo",
        "/weapon/firehawk-bl1": "Firehawk",
        "/weapon/gemini-bl1": "Gemini",
        "/weapon/hornet-bl1": "Hornet",
        "/weapon/invader-bl1": "Invader",
        "/weapon/knoxxs-gold-bl1": "Knoxx's Gold",
        "/weapon/kroms-sidearm-bl1": "Krom's Sidearm",
        "/weapon/lady-finger-bl1": "Lady Finger",
        "/weapon/nemesis-bl1": "Nemesis",
        "/weapon/protector-bl1": "Protector",
        "/weapon/reaper-bl1": "Reaper",
        "/weapon/rebel-bl1": "Rebel",
        "/weapon/stalker-bl1": "Stalker",
        "/weapon/sucker-punch-bl1": "Sucker Punch",
        "/weapon/thanatos-bl1": "Thanatos",
        "/weapon/the-clipper-bl1": "The Clipper",
        "/weapon/the-dove-bl1": "The Dove",
        "/weapon/troll-bl1": "Troll",
        "/weapon/vengeance-bl1": "Vengeance",
        "/weapon/violator-bl1": "Violator",
    },
    "Revolver": {
        "/weapon/anaconda-bl1": "Anaconda",
        "/weapon/aries-bl1": "Aries",
        "/weapon/chimera-bl1": "Chimera",
        "/weapon/defiler-bl1": "Defiler",
        "/weapon/equalizer-bl1": "Equalizer",
        "/weapon/madjack-bl1": "Madjack",
        "/weapon/patton-bl1": "Patton",
        "/weapon/unforgiven-bl1": "Unforgiven",
        "/weapon/violence-bl1": "Violence",
    },
    "Shotgun": {
        "/weapon/bahas-bigger-blaster-bl1": "Baha's Bigger Blaster",
        "/weapon/boom-stick-bl1": "Boom Stick",
        "/weapon/bulldog-bl1": "Bulldog",
        "/weapon/butcher-bl1": "Butcher",
        "/weapon/crux-bl1": "Crux",
        "/weapon/plague-bl1": "Crux (Plague)",
        "/weapon/defender-bl1": "Defender",
        "/weapon/friendly-fire-bl1": "Friendly Fire",
        "/weapon/hammer-bl1": "Hammer",
        "/weapon/hydra-bl1": "Hydra",
        "/weapon/jackal-bl1": "Jackal",
        "/weapon/sledges-shotgun-bl1": "Sledge's Shotgun",
        "/weapon/striker-bl1": "Striker",
        "/weapon/the-blister-bl1": "The Blister",
        "/weapon/t-ks-wave-bl1": "T.K's Wave",
    },
    "SMG": {
        "/weapon/bitch-bl1": "Bitch",
        "/weapon/bone-shredder-bl1": "Bone Shredder",
        "/weapon/gasher-bl1": "Gasher",
        "/weapon/hellfire-bl1": "Hellfire",
        "/weapon/savior-bl1": "Savior",
        "/weapon/the-spy-bl1": "The Spy",
        "/weapon/tsunami-bl1": "Tsunami",
        "/weapon/typhoon-bl1": "Typhoon",
        "/weapon/wildcat-bl1": "Wildcat",
    },
    "Sniper": {
        "/weapon/bessie-bl1": "Bessie",
        "/weapon/cobra-bl1": "Cobra",
        "/weapon/cyclops-bl1": "Cyclops",
        "/weapon/executioner-bl1": "Invader (Executioner)",
        "/weapon/kyros-power-bl1": "Kyros' Power",
        "/weapon/nailer-bl1": "Nailer",
        "/weapon/orion-bl1": "Orion",
        "/weapon/penetrator-bl1": "Penetrator",
        "/weapon/reavers-edge-bl1": "Reaver's Edge",
        "/weapon/rider-bl1": "Rider",
        "/weapon/silent-night-bl1": "Silent Night",
        "/weapon/skullmasher-bl1": "Skullmasher",
        "/weapon/surkov-bl1": "Surkov",
        "/weapon/volcano-bl1": "Volcano",
        "/weapon/whittings-elephant-gun-bl1": "Whitting's Elephant Gun",
    },
    "Shields": {
        "/shield/acid-nova-shield-bl1": "Acid Nova Shield",
        "/shield/ambush-shield-bl1": "Ambush Shield",
        "/shield/cationic-shield-bl1": "Cationic Shield",
        "/shield/cracked-sash-bl1": "Cracked Sash",
        "/shield/endothermic-shield-bl1": "Endothermic Shield",
        "/shield/fire-nova-shield-bl1": "Fire Nova Shield",
        "/shield/fortified-shield-bl1": "Fortified Shield",
        "/shield/hazmat-shield-bl1": "Hazmat Shield",
        "/shield/ironclad-bl1": "Ironclad",
        "/shield/macho-shield-bl1": "Macho Shield",
        "/shield/omega-bl1": "Omega",
        "/shield/panacea-shield-bl1": "Panacea Shield",
        "/shield/rose-bl1": "Rose",
        "/shield/shock-nova-shield-bl1": "Shock Nova Shield",
        "/shield/wee-wees-super-booster-bl1": "Wee Wee's Super Booster",
    },
    "Grenades": {
        "/grenade-mod/bouncing-bettie-bl1": "Bouncing Bettie",
        "/grenade-mod/contact-bl1": "Contact",
        "/grenade-mod/longbow-bl1": "Longbow",
        "/grenade-mod/mirv-bl1": "MIRV",
        "/grenade-mod/proximity-mine-bl1": "Proximity Mine",
        "/grenade-mod/rain-bl1": "Rain",
        "/grenade-mod/rubberized-bl1": "Rubberized",
        "/grenade-mod/sticky-bl1": "Sticky",
        "/grenade-mod/transfusion-bl1": "Transfusion",
    },
    "Class Mods": {
        "/class-mod/bad-ass-brick-bl1": "Bad Ass (Brick)",
        "/class-mod/berserker-brick-bl1": "Berserker (Brick)",
        "/class-mod/blast-master-brick-bl1": "Blast Master (Brick)",
        "/class-mod/bombardier-brick-bl1": "Bombardier (Brick)",
        "/class-mod/centurion-brick-bl1": "Centurion (Brick)",
        "/class-mod/common-man-brick-bl1": "Common Man (Brick)",
        "/class-mod/ogre-brick-bl1": "Ogre (Brick)",
        "/class-mod/skirmisher-brick-bl1": "Skirmisher (Brick)",
        "/class-mod/tank-brick-bl1": "Tank (Brick)",
        "/class-mod/titan-brick-bl1": "Titan (Brick)",
        "/class-mod/warmonger-brick-bl1": "Warmonger (Brick)",
        "/class-mod/catalyst-lilith-bl1": "Catalyst (Lilith)",
        "/class-mod/defender-lilith-bl1": "Defender (Lilith)",
        "/class-mod/eridian-warrior-lilith-bl1": "Eridian Warrior (Lilith)",
        "/class-mod/firefly-lilith-bl1": "Firefly (Lilith)",
        "/class-mod/mercenary-lilith-bl1": "Mercenary (Lilith)",
        "/class-mod/plaguebearer-lilith-bl1": "Plaguebearer (Lilith)",
        "/class-mod/professional-lilith-bl1": "Professional (Lilith)",
        "/class-mod/specialist-lilith-bl1": "Specialist (Lilith)",
        "/class-mod/specter-lilith-bl1": "Specter (Lilith)",
        "/class-mod/tempest-lilith-bl1": "Tempest (Lilith)",
        "/class-mod/tormentor-lilith-bl1": "Tormentor (Lilith)",
        "/class-mod/assassin-mordecai-bl1": "Assassin (Mordecai)",
        "/class-mod/gunfighter-mordecai-bl1": "Gunfighter (Mordecai)",
        "/class-mod/gunslinger-mordecai-bl1": "Gunslinger (Mordecai)",
        "/class-mod/hunter-mordecai-bl1": "Hunter (Mordecai)",
        "/class-mod/peace-keeper-mordecai-bl1": "Peace Keeper (Mordecai)",
        "/class-mod/ranger-mordecai-bl1": "Ranger (Mordecai)",
        "/class-mod/scavenger-mordecai-bl1": "Scavenger (Mordecai)",
        "/class-mod/sharpshooter-mordecai-bl1": "Sharpshooter (Mordecai)",
        "/class-mod/sniper-mordecai-bl1": "Sniper (Mordecai)",
        "/class-mod/survivor-mordecai-bl1": "Survivor (Mordecai)",
        "/class-mod/truxican-wrestler-mordecai-bl1": "Truxican Wrestler (Mordecai)",
        "/class-mod/champion-roland-bl1": "Champion (Roland)",
        "/class-mod/commando-roland-bl1": "Commando (Roland)",
        "/class-mod/gunman-roland-bl1": "Gunman (Roland)",
        "/class-mod/heavy-gunner-roland-bl1": "Heavy Gunner (Roland)",
        "/class-mod/leader-roland-bl1": "Leader (Roland)",
        "/class-mod/marine-roland-bl1": "Marine (Roland)",
        "/class-mod/patriot-roland-bl1": "Patriot (Roland)",
        "/class-mod/rifleman-roland-bl1": "Rifleman (Roland)",
        "/class-mod/shock-trooper-roland-bl1": "Shock Trooper (Roland)",
        "/class-mod/support-gunner-roland-bl1": "Support Gunner (Roland)",
        "/class-mod/tactician-roland-bl1": "Tactician (Roland)",
    },
}

# ---------------------------------------------------------------------------------------------------
# Finding codes
# ---------------------------------------------------------------------------------------------------
# One value per line: 14 parts for weapons or 9 for gear, then some numbers
NUM_WEAPON, NUM_GEAR = 14, 9

RE_TAG = re.compile(r"<[^<>]*>")
RE_PART = re.compile(r"None|[A-Za-z_][\w\-]*(?:\.[\w\-]+)+", re.IGNORECASE)
RE_NUMBER = re.compile(r"-?\d{1,5}")
RE_PATH_START = re.compile(r"(?<![\w.\-])(?:dlc\d+_)?gd_\w+\.", re.IGNORECASE)
RE_LABEL = re.compile(r"Copy\s+(.{1,80}?)\s+Code\b")


def flatten(page: str) -> list[str]:
    """
    Gets different readings of a page, to look for codes in.

    A code might be in the page's text, or inside a button's attribute, where the tags around it
    would get in the way. It might also be escaped, once or twice.
    """
    page = html.unescape(html.unescape(page))
    page = page.replace("\\r", "\n").replace("\\n", "\n").replace("\\t", "\n").replace("\\u002E", ".")
    return [page, RE_TAG.sub("\n", page)]


def read_code(text: str) -> str | None:
    """Reads the code at the very start of some text, or returns None if there isn't one."""
    # Blank lines may stand in for an empty slot, so try both with and without them
    chunk = text[:4000].replace("\r\n", "\n").replace("\r", "\n")
    lines = [x.strip(" \t\"',;|") for x in chunk.split("\n")]
    for tokens in (chunk.replace('"', " ").split(), lines):
        for count in (NUM_WEAPON, NUM_GEAR):
            parts = [x or "None" for x in tokens[:count]]
            if len(parts) < count or not all(RE_PART.fullmatch(x) for x in parts):
                continue
            # The manufacturer's always in a fixed place, which tells the two apart
            if ".manufacturers." not in parts[1 if count == NUM_WEAPON else 6].lower():
                continue
            numbers: list[str] = []
            for token in tokens[count : count + 6]:
                # The last one may run straight into whatever comes after it
                match = RE_NUMBER.fullmatch(token) or (
                    re.match(r"(-?\d{1,5})(?=[\"'<`,;)}\]])", token)
                )
                if match is None:
                    break
                numbers.append(match.group(0))
                if match.end() != len(token):
                    break
            if len(numbers) < 2:
                continue
            # Ammo or quantity, quality, slot, level. Newer codes add two more for junk and locked,
            # and very old ones leave off the level, which means to use the quality's default.
            numbers = (numbers + ["0"] * 4)[:4]
            return "\n".join(parts + numbers)
    return None


def find_codes(page: str) -> list[tuple[str | None, str]]:
    """Finds every different item code in a page, with the text of the copy button nearest to it."""
    found: dict[str, tuple[str | None, str]] = {}
    for text in flatten(page):
        labels = [
            (m.start(), " ".join(RE_TAG.sub(" ", m.group(1)).split()))
            for m in RE_LABEL.finditer(text)
        ]
        for match in RE_PATH_START.finditer(text):
            code = read_code(text[match.start() :])
            if code is None or code.lower() in found:
                continue
            nearest = min(labels, key=lambda x: abs(x[0] - match.start()), default=None)
            found[code.lower()] = (nearest[1] if nearest else None, code)
    return list(found.values())


def normalize(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def name_codes(name: str, codes: list[tuple[str | None, str]]) -> list[tuple[str, str]]:
    """Gives each code on a page its own name."""
    out: list[tuple[str, str]] = []
    used: Counter[str] = Counter()
    for label, code in codes:
        # Pages for variants (e.g. "Ajax Ogre") have their own copy button, use its name
        base = name
        if len(codes) > 1 and label and normalize(label) != normalize(name.split(" (")[0]):
            base = label if normalize(name.split(" (")[0]) in normalize(label) else f"{name}: {label}"
        used[base] += 1
        out.append((base if used[base] == 1 else f"{base} #{used[base]}", code))
    return out


# ---------------------------------------------------------------------------------------------------
# Downloading
# ---------------------------------------------------------------------------------------------------
class Refused(Exception):
    pass


def download(path: str, *, keep: bool = True) -> str | None:
    """Gets a page, or None if it doesn't exist."""
    file = PAGES / (re.sub(r"[^\w\-]+", "_", path.strip("/")) + ".html")
    if keep and file.is_file():
        return file.read_text(encoding="utf-8")

    request = urllib.request.Request(SITE + path, headers={"User-Agent": USER_AGENT})
    for attempt in range(3):
        time.sleep(DELAY * (1 + attempt * 4))
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                text = response.read().decode("utf-8", "replace")
            break
        except urllib.error.HTTPError as ex:
            if ex.code == 404:
                return None
            if ex.code in (401, 403, 429):
                raise Refused(f"the site refused the request (error {ex.code})") from ex
            error: Exception = ex
        except OSError as ex:
            error = ex
    else:
        raise Refused(f"couldn't download {path}: {error}")

    PAGES.mkdir(exist_ok=True)
    file.write_text(text, encoding="utf-8")
    return text


def weapon_category(page: str) -> str | None:
    """Reads a weapon's type from its page."""
    text = " ".join(RE_TAG.sub(" ", html.unescape(page)).split())
    match = re.search(r"Weapon Type\s+(" + "|".join(CATEGORIES[:8]) + r")\b", text)
    return match.group(1) if match else None


def find_new_items() -> dict[str, tuple[str | None, str]]:
    """Looks for items on the site's lists which aren't in ours."""
    known = {path for items in KNOWN.values() for path in items}
    new: dict[str, tuple[str | None, str]] = {}
    for kind, prefix, category in (
        ("weapons", "weapon", None),
        ("shields", "shield", "Shields"),
        ("grenades", "grenade-mod", "Grenades"),
        ("class-mods", "class-mod", "Class Mods"),
    ):
        base = f"/db/borderlands-1/{kind}"
        queue, seen = [base], {base}
        while queue:
            page = download(queue.pop(0)) or ""
            for link in re.findall(r'href="\??([^"]*_page=\d+)"', html.unescape(page)):
                url = f"{base}?{link.rsplit('?', 1)[-1]}"
                # The first page has two addresses
                if url not in seen and not url.endswith("_page=1"):
                    seen.add(url)
                    queue.append(url)
            for path in re.findall(rf'href="(?:{re.escape(SITE)})?(/{prefix}/[\w\-]+-bl1)"', page):
                if path not in known and path not in new:
                    name = path.rsplit("/", 1)[1].removesuffix("-bl1").replace("-", " ").title()
                    new[path] = (category, name)
    return new


# ---------------------------------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------------------------------
def write_database(items: dict[str, list[tuple[str, str]]]) -> None:
    lines = [
        '"""',
        'Every item for sale. Generated by "Build Database.py", from the item codes on lootlemon.com.',
        "",
        "Maps each category to a list of names and item codes, in the order they're shown.",
        '"""',
        "",
        "ITEMS: dict[str, list[tuple[str, str]]] = {",
    ]
    for category in CATEGORIES:
        if not items.get(category):
            continue
        lines.append(f"    {category!r}: [")
        for name, code in items[category]:
            lines += ["        (", f"            {name!r},"]
            parts = code.split("\n")
            lines += [f"            {part + chr(10)!r}" for part in parts[:-1]]
            lines += [f"            {parts[-1]!r},", "        ),"]
        lines.append("    ],")
    lines += ["}", ""]
    (PACKAGE / "database.py").write_text("\n".join(lines), encoding="utf-8", newline="\n")


def pack() -> None:
    with zipfile.ZipFile(SDKMOD, "w", zipfile.ZIP_DEFLATED) as file:
        for path in sorted(PACKAGE.iterdir()):
            if path.suffix in (".py", ".toml"):
                file.write(path, f"LemonVendor/{path.name}")


def write_debug_zip() -> None:
    with zipfile.ZipFile(DEBUG_ZIP, "w", zipfile.ZIP_DEFLATED) as file:
        for path in sorted(PAGES.glob("*.html"))[:12]:
            file.write(path, path.name)


def main() -> int:
    if not (PACKAGE / "__init__.py").is_file():
        print('Couldn\'t find the "LemonVendor" folder. Keep this script next to it.')
        return 1

    found: dict[str, list[tuple[str, str]]] = {category: [] for category in CATEGORIES}
    missing: list[str] = []
    queue: list[tuple[str | None, str, str]] = [
        (category, path, name) for category, items in KNOWN.items() for path, name in items.items()
    ]
    checked = with_code = 0

    try:
        while queue:
            category, path, name = queue.pop(0)
            page = download(path)
            checked += 1
            codes = [] if page is None else find_codes(page)
            category = category or weapon_category(page or "")
            if codes and category:
                # Make sure a gear page didn't give us a weapon, or the other way around
                size = (NUM_GEAR if category in GEAR else NUM_WEAPON) + 4
                codes = [x for x in codes if x[1].count("\n") + 1 == size]
            if codes and category:
                with_code += 1
                found[category] += name_codes(name, codes)
                print(f"[{checked}/{checked + len(queue)}] {name}: {len(codes)} code(s)")
            else:
                missing.append(f"{name} ({SITE}{path})")
                print(f"[{checked}/{checked + len(queue)}] {name}: NO CODE FOUND")

            if checked == PROBE_PAGES:
                if with_code == 0:
                    write_debug_zip()
                    print(
                        "\nCouldn't read a code from any of the first pages, so I stopped there."
                        f"\nNothing was changed. Send {DEBUG_ZIP.name} to Claude to get this fixed.",
                    )
                    return 1
                queue += [(cat, path, name) for path, (cat, name) in find_new_items().items()]
    except Refused as ex:
        print(f"\nStopped: {ex}.\nNothing was changed. Run this again later to carry on.")
        return 1
    except KeyboardInterrupt:
        print("\nStopped. Nothing was changed. Run this again to carry on.")
        return 1

    for category, items in found.items():
        # Class mods are listed by character instead
        if category != "Class Mods":
            items.sort(key=lambda x: normalize(x[0]))
    write_database(found)
    pack()

    print("\nDone!")
    for category in CATEGORIES:
        print(f"  {category}: {len(found[category])}")
    print(f"  Total: {sum(map(len, found.values()))} codes, from {with_code} of {checked} pages")
    owners: dict[str, list[str]] = {}
    for items in found.values():
        for name, code in items:
            owners.setdefault(code.lower(), []).append(name)
    if shared := [names for names in owners.values() if len(names) > 1]:
        print("\nThese have identical codes on the site:")
        print("\n".join(f"  {', '.join(names)}" for names in shared))
    if missing:
        print("\nNo code found for these, so they're not in the mod:")
        print("\n".join(f"  {x}" for x in missing))
    print(f"\nThe finished mod is {SDKMOD.name}. Copy it into your sdk_mods folder.")
    return 0


if __name__ == "__main__":
    result = main()
    # Keep the window open when double clicked
    if sys.stdin is not None and sys.stdin.isatty():
        input("\nPress Enter to close.")
    sys.exit(result)
