# Fast Travel Anywhere
# The "Open Fast Travel Menu/Respec" keybind is a standalone extraction from
# Bonk Utilities by Pyrex (https://github.com/PyrexBLJ/BL1-SDK-Mods), GPL-3.0.
#
# DLC fast travel: the New-U stations inside DLC areas are respawn-only, so the
# game's fast travel menu only offers each DLC's hub. This mod adds one station
# per DLC area to the menu.
#
# This mod never writes to your save. It decides which areas to offer only from
# data the game has already loaded from your save: your visited stations and
# your mission progress. The extra stations exist only in game memory, and they
# are taken out of the station list (and the last-visited station is put back to
# a normal one) whenever the game saves, then put back afterwards.
import re
import time
from pathlib import Path
from typing import Any

import unrealsdk
from mods_base import SETTINGS_DIR, BoolOption, EInputEvent, build_mod, get_pc, hook, keybind
from unrealsdk.hooks import Block, Type, add_hook, remove_hook
from unrealsdk.unreal import BoundFunction, UObject, WrappedStruct

PREFIX = "FTA_"
DEBUG_FILE = Path(SETTINGS_DIR) / "FastTravelAnywhere_Debug.txt"

# Mission status values that mean a mission's objectives are done (BL1 EMissionStatus):
# 2 = required objectives complete, 3 = ready to turn in, 4 = complete.
DONE = (2, 3, 4)

K_MAIN = "dlc3_MainMissions.MainMissions.M_dlc3_"
K_SIDE = "dlc3_SideMissions.SideMissions.M_dlc3_"
K_CIRCLE = "dlc3_CircleMissions.MainMissions.M_dlc3_"


def _knoxx(main: tuple[str, ...] = (), side: tuple[str, ...] = (), circle: tuple[str, ...] = ()) -> set[str]:
    return {K_MAIN + m for m in main} | {K_SIDE + m for m in side} | {K_CIRCLE + m for m in circle}


# An area counts as reached when a mission that takes place there, or in an area
# you can only get to through it, has its objectives done.
_LOCKDOWN = _knoxx(main=("PrisonMrShank",), side=("ClaptrapRescue",))
_SUNKEN = _knoxx(main=("PrisonInfiltrate",), side=("DryWell", "Power", "Motorhead")) | _LOCKDOWN
_RIDGEWAY = _knoxx(main=("Roadblocks2",)) | _SUNKEN
_ARMORY = _knoxx(main=("DestroyDepot", "GetLoot"), side=("GetLoot02", "GetLoot03"))
_ROADS_END = _knoxx(side=("Gondola", "Treasure")) | _ARMORY
_MOXXI = _knoxx(main=("MeetMoxxi",))
_FATHOMS = _knoxx(main=("ActivateBridge",), side=("Graffiti", "LoopDeLoop")) | _MOXXI | _ROADS_END
_TOLLWAY = _knoxx(main=("Roadblocks1",)) | _FATHOMS
_CIRCLE = _knoxx(circle=("CircleMeet", "Circle_Wave1", "Circle_Wave2", "Circle_Wave3", "Circle_Wave4", "Circle_Wave5"))
_LAIR = _knoxx(side=("UberBoss",))

_HYPERION = {
    "DLC4_Hyperion_Dump_Missions.MainMissions.M_dlc4_AreyoufromtheseParts",
    "DLC4_Hyperion_Dump_Missions.SideMissions.M_dlc4_Burn_Rubber",
} | {f"DLC4_Hyperion_Dump_Missions.SideMissions.M_dlc4_TannisParts{n}" for n in range(2, 6)}
_SANDERS = {
    "DLC4_Sanders_Gorge_Missions.MainMissions.M_dlc4_OTCT_Phase_One",
    "DLC4_Sanders_Gorge_Missions.MainMissions.M_dlc4_Finger_Lickin_Bad",
    "DLC4_Sanders_Gorge_Missions.MainMissions.M_dlc4_Eleven_Rakks_Spices",
}
_FAULTS = {
    "DLC4_D_Faults_Missions.MainMissions.M_DLC4_OTCT_Phase2",
    "DLC4_D_Faults_Missions.SideMissions.M_DLC4_DFault",
    "DLC4_D_Faults_Missions.SideMissions.M_DLC4_TakingStock",
}
_CANYON = {
    "DLC4_SS_Canyon_Missions.MainMissions.M_DLC4_TripWIRED",
    "DLC4_SS_Canyon_Missions.SideMissions.M_side_dlc4_OldSpicy",
}
_WAYWARD = {"DLC4_Wayward_Pass_Missions.MainMissions.M_dlc4_OTCT_Reboot"}

PERSISTENT = "TheWorld:PersistentLevel.EmergencyTeleportOutpost_"

# One station per Knoxx / Claptrap area, the New-U station nearest the area's main
# entrance, plus a few extra stations (from RedxYeti's DLC Fast Travel mod). Listed in
# story order: the menu shows them in this order under their hub (or, for Dr. Ned's
# areas, under that area's own station). These New-U stations have no names, so the
# game never saves them.
# (dlc, station name, menu name, station path, location, postcard, missions)
# location None: keep the hub's. postcard "": keep the hub's. missions None: shown as
# soon as the hub (or Dr. Ned's area) is unlocked. A mission written "name:<Mission Name>"
# matches by the mission's in-game name.
AREAS: list[tuple[str, str, str, str, tuple[float, float, float] | None, str, set[str] | None]] = [
    ("dlc3", "FTA_CrimsonTollway", "The Crimson Tollway", f"dlc3_SLanceStrip_p.{PERSISTENT}0", (103836, 62669, 2642),
     "dlc3_transition_postcards.Textures.crimson_tollway", _TOLLWAY),
    ("dlc3", "FTA_DeepFathoms", "Deep Fathoms", f"dlc3_southlake_p.{PERSISTENT}6", (77634, 14548, 4264),
     "dlc3_transition_postcards.Textures.deep_fathoms", _FATHOMS),
    ("dlc3", "FTA_MoxxisRedLight", "Moxxi's Red Light", f"dlc3_MoxxiePlace_p.{PERSISTENT}1", (-1911, -2911, 4661),
     "dlc3_transition_postcards.Textures.moxxis_red_light", _MOXXI),
    ("dlc3", "FTA_Ridgeway", "The Ridgeway", f"dlc3_NLanceStrip_p.{PERSISTENT}3", (-116889, 37069, 2023),
     "dlc3_transition_postcards.Textures.ridgeway", _RIDGEWAY),
    ("dlc3", "FTA_RidgewayMidpoint", "The Ridgeway (Midpoint)", f"dlc3_NLanceStrip_p.{PERSISTENT}0", None,
     "dlc3_transition_postcards.Textures.ridgeway", _RIDGEWAY),
    ("dlc3", "FTA_SunkenSea", "Sunken Sea", f"dlc3_lakebed_p.{PERSISTENT}0", (-104331, 16489, 2830),
     "dlc3_transition_postcards.Textures.sunken_sea", _SUNKEN),
    ("dlc3", "FTA_LockdownPalace", "Lockdown Palace", f"dlc3_prison_p.{PERSISTENT}1", (-1098, 423, 4),
     "dlc3_transition_postcards.Textures.lockdown_palace", _LOCKDOWN),
    ("dlc3", "FTA_RoadsEnd", "Road's End", f"dlc3_gondola_p.{PERSISTENT}16", (-4561, -41028, 2988),
     "dlc3_transition_postcards.Textures.Gondola", _ROADS_END),
    ("dlc3", "FTA_CrimsonArmory", "Crimson Armory", f"dlc3_lancedepot_p.{PERSISTENT}0", (33561, 5738, -960),
     "dlc3_transition_postcards.Textures.crimson_armory", _ARMORY),
    # Uses the Crimson Armory station; on arrival you're moved into the vault (see ARRIVAL_MOVE).
    ("dlc3", "FTA_ArmoryVault", "Crimson Armory (Vault)", f"dlc3_lancedepot_p.{PERSISTENT}0", None,
     "dlc3_transition_postcards.Textures.crimson_armory", {"name:It's Like Christmas!"}),
    ("dlc3", "FTA_CircleOfDuty", "Circle of Duty", f"dlc3_circle_p.{PERSISTENT}1", (637, -5637, -128),
     "dlc3_transition_postcards.Textures.circle_honor", _CIRCLE),
    ("dlc3", "FTA_CrawmeraxsLair", "Crawmerax's Lair", f"dlc3_uberboss_p.{PERSISTENT}0", (-15019, 1785, -10983),
     "dlc3_transition_postcards.Textures.uberboss_lair", _LAIR),
    ("dlc4", "FTA_TartarusTown", "Tartarus Station (Town)", f"DLC4_Tartarus_Station_p.{PERSISTENT}7",
     (3668.6, -1869.5, 2122.8), "", None),
    ("dlc4", "FTA_HyperionDump", "Hyperion Dump", f"DLC4_Hyperion_Dump_p.{PERSISTENT}0", (24121, 13468, 1875),
     "dlc4_transition_postcards.Textures.hyperionDump", _HYPERION),
    ("dlc4", "FTA_SandersGorge", "Sanders Gorge", f"DLC4_Sanders_Gorge_p.{PERSISTENT}2", (-109, 2497, -17334),
     "dlc4_transition_postcards.Textures.SandersGorge", _SANDERS),
    ("dlc4", "FTA_DividingFaults", "Dividing Faults", f"DLC4_Dividing_Faults_p.{PERSISTENT}0", (1325, 61914, -262),
     "dlc4_transition_postcards.Textures.DividingFaults", _FAULTS),
    ("dlc4", "FTA_SSCanyon", "Scorched Snake Canyon", f"DLC4_SS_Canyon_p.{PERSISTENT}2", (21817, 25598, 466),
     "dlc4_transition_postcards.Textures.scorchedSnakeCanyon", _CANYON),
    ("dlc4", "FTA_WaywardPass", "Wayward Pass", f"DLC4_Wayward_Pass_p.{PERSISTENT}2", (-227, -10094, 538),
     "dlc4_transition_postcards.Textures.WaywardPass", _WAYWARD),
    ("dlc4", "FTA_AridBadlands", "Arid Badlands (Claptrap)", f"DLC4_Arid_Badlands_p.{PERSISTENT}11", (-4720, 48283, -29),
     "ui_transition_postcards.prop_postcard_arid_d", _WAYWARD),
    ("dlc1", "FTA_HallowsEndTown", "Hallow's End (Town)", f"dlc1_swamp_ned_p.{PERSISTENT}3", None,
     "dlc1_transition_postcards.Textures.hallows_end", None),
    ("dlc1", "FTA_LumberYardBridge", "The Lumber Yard (Bridge)", f"dlc1_mill_p.{PERSISTENT}5", None,
     "dlc1_transition_postcards.Textures.lumber_yard", None),
]

# Areas left out of the menu: travelling to Arid Badlands (Claptrap) from another map
# leaves a black screen.
HIDDEN_AREAS: set[str] = set()

# Dr. Ned's area stations already have names and are saved by the game itself, but
# the menu hides them as respawn-only. The first one per area in the game's own
# list is shown. (map -> menu name, postcard)
NED_AREAS: dict[str, tuple[str, str]] = {
    "dlc1_zombiehaven_p": ("Dead Haven", "dlc1_transition_postcards.Textures.dead_haven"),
    "dlc1_swamp_ned_p": ("Hallow's End", "dlc1_transition_postcards.Textures.hallows_end"),
    "dlc1_mill_p": ("The Lumber Yard", "dlc1_transition_postcards.Textures.lumber_yard"),
    "dlc1_mill_boss_p": ("The Mill", "dlc1_transition_postcards.Textures.the_mill"),
    "dlc1_monsterhouse_p": ("Generally Hospital", "dlc1_transition_postcards.Textures.generally_hospital"),
}

# Each DLC's hub station: an area only appears once its hub is unlocked, and it
# is the last-visited station the save gets if you save after using our stations.
DLC_HUBS: dict[str, str] = {"dlc3": "TBoneJunc", "dlc4": "TartarusStation"}
POSTCARD_PACKAGES = ("dlc1_transition_postcards", "dlc3_transition_postcards",
                     "dlc4_transition_postcards", "ui_transition_postcards")

def _on_dlc_toggle(_: BoolOption, new_value: bool) -> None:
    if new_value:
        _refresh(get_pc())
    else:
        _revert()


DLCFastTravel = BoolOption(
    "DLC Fast Travel",
    True,
    "On",
    "Off",
    description=(
        "Adds the DLC areas to the fast travel menu, one station per area. An area "
        "appears once your save shows you've been there. Nothing is written to your save."
    ),
    on_change_while_enabled=_on_dlc_toggle,
)
def _on_markers_toggle(_: BoolOption, new_value: bool) -> None:
    _log(f"Setting changed: DLC Quest Markers = {new_value}")
    if not new_value:
        _undo_diamond()


DLCQuestMarkers = BoolOption(
    "DLC Quest Markers",
    True,
    "On",
    "Off",
    description=(
        "Puts the fast travel menu's quest diamond on the DLC area where your active "
        "mission takes place, instead of the DLC's hub. Also switches back to your active "
        "mission if the game changes it to a finished DLC story mission when you first "
        "arrive in that DLC."
    ),
    on_change_while_enabled=_on_markers_toggle,
)
DebugLog = BoolOption(
    "Debug Log",
    False,
    "On",
    "Off",
    description="Writes FastTravelAnywhere_Debug.txt in sdk_mods/settings, for troubleshooting.",
    # Not shown on the settings page. To turn it on for a bug report, set "Debug Log" to
    # true in sdk_mods/settings/FastTravelAnywhere.json while the game is closed.
    is_hidden=True,
)


# ---------------------------------------------------------------- helpers

def _log(msg: str) -> None:
    if not DebugLog.value:
        return
    try:
        with DEBUG_FILE.open("a", encoding="utf-8") as f:
            f.write(msg + "\n")
    except Exception:
        pass


def _names(pc: UObject) -> list[str]:
    return [str(n) for n in pc.ActivatedTeleportersList]


def _master_lookup() -> UObject | None:
    try:
        for globs in unrealsdk.find_all("WillowGlobals", exact=False):
            if "Default__" in str(globs):
                continue
            master = globs.MasterRegistrationStationList
            if master is not None:
                return master
    except Exception as ex:
        _log(f"Couldn't find the master station list: {ex}")
    return None


def _dlc_list(dlc: str) -> UObject | None:
    try:
        return unrealsdk.find_object("EmergencyTeleportOutpostLookup", f"{dlc}_registrationstationlist.RegList")
    except Exception:
        return None


def _map_of(path: str) -> str:
    return path.split(".", 1)[0].lower()


_ned_cache: dict[str, tuple[str, str]] = {}


def _ned_maps() -> dict[str, tuple[str, str]]:
    """Dr. Ned's own stations: name in lower case -> (name, map). Game definitions, read-only."""
    if not _ned_cache:
        reg = _dlc_list("dlc1")
        if reg is not None:
            for o in reg.OutpostLookupList:
                if o is None or str(o.OutpostName).startswith(PREFIX):
                    continue
                m = _map_of(str(o.OutpostPathName))
                if m in NED_AREAS:
                    _ned_cache.setdefault(str(o.OutpostName).lower(), (str(o.OutpostName), m))
    return _ned_cache


def _anchor_of(area: tuple, names: list[str]) -> str | None:
    """The game's own station an added area is listed after, as spelled in names: the
    DLC's hub, or for Dr. Ned's areas, one of his stations in the same map."""
    if area[0] in DLC_HUBS:
        hub = DLC_HUBS[area[0]].lower()
        return next((n for n in names if n.lower() == hub), None)
    m = _map_of(area[3])
    ned = _ned_maps()
    return next((n for n in names if not n.startswith(PREFIX) and ned.get(n.lower(), ("", ""))[1] == m), None)


def _base_reached(area: tuple, visited: set[str]) -> bool:
    """Is the area's hub (or Dr. Ned's area) unlocked? visited is in lower case."""
    if area[0] in DLC_HUBS:
        return DLC_HUBS[area[0]].lower() in visited
    m = _map_of(area[3])
    ned = _ned_maps()
    return any(ned.get(v, ("", ""))[1] == m for v in visited)


def _grouped(areas: list[tuple], names: list[str]) -> list[tuple[str, list[tuple]]]:
    """Areas grouped by the station they're listed after, in AREAS order. Areas whose
    station isn't in names are left out."""
    groups: dict[str, list[tuple]] = {}
    for area in areas:
        anchor = _anchor_of(area, names)
        if anchor is not None:
            groups.setdefault(anchor, []).append(area)
    return list(groups.items())


# ---------------------------------------------------------------- postcards

_postcards_loaded = False


def _load_postcards() -> None:
    """Load the postcard packages once. Only called outside of loading screens."""
    global _postcards_loaded
    if _postcards_loaded:
        return
    _postcards_loaded = True
    for package in POSTCARD_PACKAGES:
        try:
            unrealsdk.load_package(package)
        except Exception as ex:
            _log(f"Couldn't load {package}: {ex}")


def _postcard(path: str) -> UObject | None:
    try:
        return unrealsdk.find_object("Texture2D", path)
    except Exception:
        return None


# ---------------------------------------------------------------- which areas are reached

def _done_missions(pc: UObject, current_only: bool = False) -> set[str]:
    """Missions whose objectives are done, in any playthrough (or only the current one).
    Read-only."""
    done: set[str] = set()
    try:
        data = pc.MissionPlaythroughData
        if current_only:
            index = int(pc.GetCurrentPlaythrough())
            if not 0 <= index < len(data):
                return done  # the save's missions aren't loaded yet
            data = [data[index]]
        for playthrough in data:
            for entry in playthrough.MissionList:
                try:
                    if int(entry.Status) in DONE and entry.MissionDef is not None:
                        done.add(entry.MissionDef._path_name().lower())
                        done.add(f"name:{entry.MissionDef.MissionName}".lower())
                except Exception:
                    continue
    except Exception as ex:
        _log(f"Couldn't read mission progress: {ex}")
    return done


def _reached_areas(pc: UObject) -> list[tuple]:
    """The Knoxx / Claptrap areas to offer, in menu order."""
    visited = {n.lower() for n in _names(pc) if not n.startswith(PREFIX)}
    done = _done_missions(pc)
    done_here = _done_missions(pc, current_only=True)
    reached = []
    for area in AREAS:
        dlc, _name, _display, _path, _loc, _card, missions = area
        if _name in HIDDEN_AREAS or not _base_reached(area, visited):
            continue
        need = done_here if _name in THIS_PLAYTHROUGH_ONLY else done
        if missions is None or any(m.lower() in need for m in missions):
            reached.append(area)
    return _with_touched(reached, visited)


# Added stations the game itself marked as visited this session, e.g. when you reach
# an area's New-U station before finishing the mission that unlocks it. Kept in memory
# only: they're removed before every save like the rest, and forgotten on a save load.
_touched: set[str] = set()


# Stations that share a New-U station with another entry: reaching that station doesn't
# unlock them, only their missions do.
NO_TOUCH = {"FTA_ArmoryVault"}

# Stations whose unlock mission must be done in the playthrough you're playing, not just
# in either one. The Vault spot is past a point where It's Like Christmas! can be locked
# out, so it only appears once that mission is done in this playthrough.
THIS_PLAYTHROUGH_ONLY = {"FTA_ArmoryVault"}


def _note_touched(names: list[str], reached: list[tuple] | None) -> None:
    ours = {a[1] for a in reached or []}
    for n in names:
        if (n.startswith(PREFIX) and n not in ours and n not in _touched and n not in NO_TOUCH
                and any(a[1] == n for a in AREAS)):
            _touched.add(n)
            _log(f"Station visited this session: {n}")


def _with_touched(reached: list[tuple], visited: set[str]) -> list[tuple]:
    if not _touched:
        return reached
    have = {a[1] for a in reached}
    return [a for a in AREAS if a[1] in have or (
        a[1] in _touched and a[1] not in HIDDEN_AREAS and _base_reached(a, visited))]


# ---------------------------------------------------------------- station entries (game memory only)

_ours: dict[str, UObject] = {}
_flipped: list[UObject] = []


def _station_entry(area: tuple) -> UObject | None:
    """Create our station entry once per game session, inside the DLC's own station
    list, so the game includes it whenever it rebuilds its master list."""
    dlc, name, display, path, loc, card, _missions = area
    if name in _ours:
        return _ours[name]
    reg = _dlc_list(dlc)
    if reg is None:
        _log(f"No station list for {dlc}")
        return None
    existing = [o for o in reg.OutpostLookupList if o is not None]
    for obj in existing:
        if str(obj.OutpostName) == name:
            _ours[name] = obj
            return obj
    if dlc in DLC_HUBS:
        hub = next((o for o in existing if str(o.OutpostName).lower() == DLC_HUBS[dlc].lower()), None)
    else:
        hub = next((o for o in existing if not str(o.OutpostName).startswith(PREFIX)
                    and _map_of(str(o.OutpostPathName)) == _map_of(path)), None)
    if hub is None:
        _log(f"No hub entry in {dlc} station list for {name}")
        return None
    try:
        obj = unrealsdk.construct_object("TeleportOutpostLookupObject", reg, name, 0, hub)
        obj.OutpostName = name
        obj.OutpostPathName = path
        obj.OutpostDisplayName = display
        obj.OutpostDescription = display
        obj.bCheckpointOnly = False
        if loc is not None:
            obj.OutpostLocation = unrealsdk.make_struct("Vector", X=loc[0], Y=loc[1], Z=loc[2])
        reg.OutpostLookupList.append(obj)
        _ours[name] = obj
        _log(f"Created station {name} -> {path}")
    except Exception as ex:
        _log(f"Couldn't create station {name}: {ex}")
        return None
    return obj


def _prepare_lookups(pc: UObject | None) -> None:
    """Station entries, names and postcards. These are game definitions in memory,
    not save data."""
    master = _master_lookup()
    for area in AREAS:
        obj = _station_entry(area)
        if obj is None:
            continue
        if master is not None and obj not in master.OutpostLookupList:
            master.OutpostLookupList.append(obj)
        card = _postcard(area[5]) if area[5] else None
        if card is not None and obj.OutpostDisplayImage != card:
            obj.OutpostDisplayImage = card
    if master is None:
        return
    _ned_postcards()
    _prepare_ned(master, pc)


_ned_original: dict[str, tuple[Any, Any, Any]] = {}


def _ned_postcards() -> None:
    """Postcards for every Dr. Ned area station, so the main menu shows one for a save
    whose last location is in his areas. Game definitions in memory only."""
    reg = _dlc_list("dlc1")
    if reg is None:
        return
    for obj in reg.OutpostLookupList:
        if obj is None or str(obj.OutpostName).startswith(PREFIX):
            continue
        area = NED_AREAS.get(_map_of(str(obj.OutpostPathName)))
        if area is None:
            continue
        key = str(obj.OutpostName)
        if key not in _ned_original:
            _ned_original[key] = (obj.OutpostDisplayName, obj.OutpostDescription, obj.OutpostDisplayImage)
        card = _postcard(area[1])
        if card is not None:
            obj.OutpostDisplayImage = card


def _prepare_ned(master: UObject, pc: UObject | None) -> None:
    """Dr. Ned: show one station per area, preferring one you've visited, named after
    its area."""
    visited = {n.lower() for n in _names(pc)} if pc is not None else set()
    by_map: dict[str, list[UObject]] = {}
    for obj in master.OutpostLookupList:
        if obj is None or str(obj.OutpostName).startswith(PREFIX):
            continue
        map_name = _map_of(str(obj.OutpostPathName))
        if map_name in NED_AREAS and obj not in by_map.setdefault(map_name, []):
            by_map[map_name].append(obj)
    wanted: list[UObject] = []
    for map_name, objs in by_map.items():
        pick = next((o for o in objs if str(o.OutpostName).lower() in visited), objs[0])
        wanted.append(pick)
        display, card_path = NED_AREAS[map_name]
        key = str(pick.OutpostName)
        if key not in _ned_original:
            _ned_original[key] = (pick.OutpostDisplayName, pick.OutpostDescription, pick.OutpostDisplayImage)
        if pick.bCheckpointOnly:
            pick.bCheckpointOnly = False
            _flipped.append(pick)
            _log(f"Showing Dr. Ned station {key} as {display}")
        pick.OutpostDisplayName = display
        pick.OutpostDescription = display
        card = _postcard(card_path)
        if card is not None:
            pick.OutpostDisplayImage = card
    for obj in list(_flipped):
        if obj not in wanted:
            _unflip(obj)


def _unflip(obj: UObject) -> None:
    try:
        obj.bCheckpointOnly = True
        original = _ned_original.get(str(obj.OutpostName))
        if original is not None:
            obj.OutpostDisplayName, obj.OutpostDescription = original[0], original[1]
    except Exception:
        pass
    if obj in _flipped:
        _flipped.remove(obj)


def _restore_ned_postcards() -> None:
    reg = _dlc_list("dlc1")
    if reg is None:
        return
    for obj in reg.OutpostLookupList:
        original = _ned_original.get(str(obj.OutpostName)) if obj is not None else None
        if original is not None:
            try:
                obj.OutpostDisplayImage = original[2]
            except Exception:
                pass


# ---------------------------------------------------------------- the station list (game memory only)

_saving = 0
_saved_last_visited: str | None = None
_last_real_station: str | None = None


def _strip(pc: UObject) -> None:
    """Before a save: remove our stations from the list and never let one of them be
    the last-visited station, so the save holds only what the game would save."""
    global _saved_last_visited, _last_real_station
    names = _names(pc)
    _note_touched(names, _last_reached)
    kept = [n for n in names if not n.startswith(PREFIX)]
    if kept != names:
        pc.ActivatedTeleportersList = kept
        _log(f"Save: removed {len(names) - len(kept)} added stations from the list")
    last = str(pc.LastVisitedTeleporter)
    if last.startswith(PREFIX):
        _saved_last_visited = last
        replacement = _real_station_for(last, pc)
        pc.LastVisitedTeleporter = replacement
        _log(f"Save: last-visited station {last} -> {replacement}")
    else:
        _saved_last_visited = None
        if last and last != "None":
            _last_real_station = last


def _real_station_for(name: str, pc: UObject | None = None) -> str:
    """The game's own station to use in place of one of ours: that area's DLC hub, or
    for Dr. Ned's areas, a station of his in the same map you've been to."""
    area = next((a for a in AREAS if a[1] == name), None)
    if area is None:
        return _last_real_station or "None"
    if area[0] in DLC_HUBS:
        return DLC_HUBS[area[0]]
    anchor = _anchor_of(area, _names(pc)) if pc is not None else None
    if anchor is not None:
        return anchor
    m = _map_of(area[3])
    return next((n for n, mm in _ned_maps().values() if mm == m), _last_real_station or "None")


def _restore(pc: UObject) -> None:
    global _saved_last_visited
    if _saved_last_visited is not None:
        pc.LastVisitedTeleporter = _saved_last_visited
        _saved_last_visited = None
    # Put back the same areas as before the save, without reading every mission again.
    # Opening the fast travel menu works the list out afresh, so an area unlocked by
    # the mission that triggered this save still shows up there.
    _insert_names(pc, _last_reached)


# The areas last put into the station list, so a save can put them back cheaply.
_last_reached: list[tuple] | None = None


def _insert_names(pc: UObject, reached: list[tuple] | None = None) -> None:
    """Put the reached areas into the station list (in memory), right after their DLC
    hub, without moving any of the game's own entries."""
    global _last_reached
    if _saving or not DLCFastTravel.value:
        return
    current = _names(pc)
    _note_touched(current, _last_reached)
    names = [n for n in current if not n.startswith(PREFIX)]
    lower = [n.lower() for n in names]
    if reached is None:
        reached = _reached_areas(pc)
    else:
        reached = _with_touched(reached, set(lower))
    _last_reached = reached
    for anchor, group in _grouped(reached, list(names)):
        pos = names.index(anchor) + 1
        names[pos:pos] = [a[1] for a in group]
    if names != _names(pc):
        pc.ActivatedTeleportersList = names
        _log(f"Menu stations: {', '.join(a[1] for a in reached) or 'none'}")


def _refresh(pc: UObject | None) -> None:
    if pc is None or not DLCFastTravel.value:
        return
    _prepare_lookups(pc)
    _insert_names(pc)


def _revert() -> None:
    _undo_diamond()
    pc = get_pc()
    if pc is not None:
        try:
            pc.ActivatedTeleportersList = [n for n in _names(pc) if not n.startswith(PREFIX)]
            last = str(pc.LastVisitedTeleporter)
            if last.startswith(PREFIX):
                pc.LastVisitedTeleporter = _real_station_for(last, pc)
        except Exception as ex:
            _log(f"Couldn't clean the station list: {ex}")
    for obj in list(_flipped):
        _unflip(obj)
    _restore_ned_postcards()
    for lookup in [_master_lookup()] + [_dlc_list(d) for d in ("dlc1", *DLC_HUBS)]:
        if lookup is None:
            continue
        try:
            lookup.OutpostLookupList = [
                o for o in lookup.OutpostLookupList if o is not None and not str(o.OutpostName).startswith(PREFIX)
            ]
        except Exception as ex:
            _log(f"Couldn't remove added stations: {ex}")
    _ours.clear()
    _touched.clear()
    _ned_cache.clear()
    global _last_reached
    _last_reached = None



# ---------------------------------------------------------------- hooks

def _save_pre(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    global _saving
    _saving += 1
    if _saving == 1:
        _strip(obj)


def _save_post(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    global _saving
    _saving = max(0, _saving - 1)
    if _saving == 0:
        _restore(obj)


# Every way the game saves passes through these, so our entries are out of the
# list while the save is written.
@hook("WillowGame.WillowPlayerController:SaveGame", Type.PRE)
def _pre_SaveGame(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    _save_pre(obj, args, ret, func)


@hook("WillowGame.WillowPlayerController:SaveGame", Type.POST)
def _post_SaveGame(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    _save_post(obj, args, ret, func)


@hook("WillowGame.WillowPlayerController:sg_save_game", Type.PRE)
def _pre_sg_save_game(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    _save_pre(obj, args, ret, func)


@hook("WillowGame.WillowPlayerController:sg_save_game", Type.POST)
def _post_sg_save_game(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    _save_post(obj, args, ret, func)


@hook("WillowGame.WillowPlayerController:SavePlayerProfileData", Type.PRE)
def _pre_SavePlayerProfileData(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    _save_pre(obj, args, ret, func)


@hook("WillowGame.WillowPlayerController:SavePlayerProfileData", Type.POST)
def _post_SavePlayerProfileData(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    _save_post(obj, args, ret, func)


@hook("WillowGame.WillowPlayerController:SaveVisitedTeleporterData", Type.PRE)
def _pre_SaveVisitedTeleporterData(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    _save_pre(obj, args, ret, func)


@hook("WillowGame.WillowPlayerController:SaveVisitedTeleporterData", Type.POST)
def _post_SaveVisitedTeleporterData(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    _save_post(obj, args, ret, func)


@hook("WillowGame.WillowPlayerController:ApplyVisitedTeleporterData", Type.PRE)
def _before_apply(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    if DLCFastTravel.value:
        _prepare_lookups(obj)


@hook("WillowGame.WillowPlayerController:ApplyVisitedTeleporterData", Type.POST)
def _after_apply(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    _refresh(obj)


@hook("WillowGame.FastTravelGFxHelper:Init", Type.PRE)
def _before_menu(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    _undo_diamond()  # work the diamond out afresh each time the menu opens
    _load_postcards()
    _refresh(get_pc())


# The menu builds its own list of entries (menu data, not save data) when the fast
# travel screen opens, and leaves out stations the base game doesn't know. Add the
# reached areas to that list, right after their DLC hub.

_here_name: str | None = None


def _nearest_entry(helper: UObject, pc: UObject) -> str | None:
    """The menu entry whose station is in a loaded map and nearest to the player.
    Read-only. Used when the menu was opened with the hotkey or at an unnamed station."""
    try:
        here = pc.Pawn.Location
    except Exception:
        return None
    master = _master_lookup()
    if master is None:
        return None
    paths: dict[str, str] = {}
    for obj in master.OutpostLookupList:
        if obj is not None:
            paths.setdefault(str(obj.OutpostName), str(obj.OutpostPathName))
    best, best_dist = None, None
    locations = helper.Locations
    for i in range(len(locations)):
        name = str(locations[i].OutpostName)
        path = paths.get(name)
        if not path:
            continue
        try:
            actor = unrealsdk.find_object("EmergencyTeleportOutpost", path)
        except Exception:
            continue
        if actor is None:
            continue
        loc = actor.Location
        dist = (loc.X - here.X) ** 2 + (loc.Y - here.Y) ** 2 + (loc.Z - here.Z) ** 2
        if best_dist is None or dist < best_dist:
            best, best_dist = name, dist
    return best


def _choose_here(helper: UObject, pc: UObject) -> None:
    """Decide which entry gets the "you are here" arrow, before our entries move rows."""
    global _here_name
    _here_name = None
    try:
        index = helper.CurrentLocationIndex
        locations = helper.Locations
        if 0 <= index < len(locations):
            _here_name = str(locations[index].OutpostName)
    except Exception:
        pass
    _log(f"Game's own location: {_here_name}")


def _set_here(name: str | None) -> None:
    global _here_name
    _here_name = name
    _log(f"You are here: {name}")


def _point_arrow(helper: UObject) -> None:
    if _here_name is None:
        return
    locations = helper.Locations
    for i in range(len(locations)):
        if str(locations[i].OutpostName) == _here_name:
            if helper.CurrentLocationIndex != i:
                helper.CurrentLocationIndex = i
            return


def _menu_in_order(locations: Any, wanted: set[str]) -> bool:
    """True if our areas already sit right after their hubs, in AREAS order."""
    names = [str(e.OutpostName) for e in locations]
    base = [n for n in names if not n.startswith(PREFIX)]
    for anchor, group in _grouped([a for a in AREAS if a[1] in wanted], base):
        pos = names.index(anchor) + 1
        if names[pos:pos + len(group)] != [a[1] for a in group]:
            return False
    listed = [n for n in names if n.startswith(PREFIX)]
    return sorted(listed) == sorted(wanted)


def _add_menu_entries(helper: UObject) -> bool:
    """Insert blank entries in place and fill in only those. The game's own entries
    are never copied or moved by us, so their text stays intact."""
    if not DLCFastTravel.value:
        return False
    pc = get_pc()
    if pc is None:
        return False
    try:
        locations = helper.Locations
        if len(locations) == 0:
            return False
        listed = [str(e.OutpostName) for e in locations]
        present = set(listed)
        struct_type = locations[0]._type
    except Exception as ex:
        _log(f"Couldn't read the menu list: {ex}")
        return False
    # Every one of our areas that should be listed: those reached by missions, plus any
    # the game has already put in the menu itself. Shown in AREAS order, right after
    # their DLC hub, wherever the game had put them.
    wanted = {a[1] for a in _reached_areas(pc) if a[1] not in HIDDEN_AREAS} | (
        present & {a[1] for a in AREAS})
    base = [n for n in listed if not n.startswith(PREFIX)]
    wanted = {a[1] for a in AREAS if a[1] in wanted and _anchor_of(a, base) is not None}
    if not wanted:
        return False
    if _menu_in_order(locations, wanted):
        return False
    for i in reversed(range(len(locations))):
        if str(locations[i].OutpostName).startswith(PREFIX):
            del locations[i]  # only our own areas are taken out; the game's stay put
    for anchor, ours in _grouped([a for a in AREAS if a[1] in wanted], base):
        pos = next((i for i in range(len(locations)) if str(locations[i].OutpostName) == anchor), None)
        if pos is None:
            continue
        for offset, area in enumerate(ours, start=1):
            _dlc, name, display, _path, _loc, card, _missions = area
            locations.insert(pos + offset, WrappedStruct(struct_type))
            entry = locations[pos + offset]
            entry.DisplayName = display
            entry.Description = display
            entry.OutpostName = name
            entry.Texture = _postcard(card) if card else getattr(_ours.get(name), "OutpostDisplayImage", None)
    _log(f"Menu list: {', '.join(str(locations[i].OutpostName) for i in range(len(locations)))}")
    return True


@hook("WillowGame.RegistrationStationGFxMovie:extEnterTeleportScreen", Type.POST)
def _after_teleport_screen(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    pc = get_pc()
    _log(f"Settings: DLC Fast Travel={DLCFastTravel.value}, DLC Quest Markers={DLCQuestMarkers.value}")
    try:
        for helper in unrealsdk.find_all("FastTravelGFxHelper", exact=False):
            if "Default__" in str(helper):
                continue
            if pc is not None and len(helper.Locations):
                _choose_here(helper, pc)
            _add_menu_entries(helper)
            if _here_name is None and pc is not None:
                _set_here(_nearest_entry(helper, pc))
            _point_arrow(helper)
            try:
                helper.SendLocationData()
            except Exception as ex:
                _log(f"Couldn't refresh the menu: {ex}")
    except Exception as ex:
        _log(f"Couldn't update the menu: {ex}")


@hook("WillowGame.FastTravelGFxHelper:SendLocationData", Type.PRE)
def _before_send(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    try:
        _add_menu_entries(obj)
        _point_arrow(obj)
        _point_diamond(obj)
    except Exception as ex:
        _log(f"Couldn't update the menu: {ex}")


# ---------------------------------------------------------------- quest diamond

# The menu puts the quest diamond on the active mission's fast travel station, and
# every DLC mission names its DLC's hub there. The mission's own waypoints name the map
# where it currently takes place (the same area the Mission Log shows), so while the
# menu is open the mission's stations point at that map's entry instead. Only the
# mission definition in game memory is changed, never the save, and it is put back
# when the menu closes.
_diamond_changed: list[tuple[UObject, str, str]] = []
_diamond_for: str | None = None   # the active mission already handled while this menu is open


def _active_mission(pc: UObject) -> tuple[UObject | None, int]:
    """The active mission and its status in the current playthrough. Read-only."""
    try:
        pt = pc.MissionPlaythroughData[pc.GetCurrentPlaythrough()]
        mdef = pt.ActiveMission
        if mdef is None:
            return None, -1
        path = mdef._path_name()
        for entry in pt.MissionList:
            if entry.MissionDef is not None and entry.MissionDef._path_name() == path:
                return mdef, int(entry.Status)
        return mdef, -1
    except Exception as ex:
        _log(f"Couldn't read the active mission: {ex}")
        return None, -1


def _station_maps() -> dict[str, str]:
    """Station name -> map, for every station the game knows, ours included."""
    out: dict[str, str] = {}
    for lookup in [_master_lookup()] + [_dlc_list(d) for d in ("dlc1", *DLC_HUBS)]:
        if lookup is None:
            continue
        try:
            for o in lookup.OutpostLookupList:
                if o is not None:
                    out.setdefault(str(o.OutpostName), _map_of(str(o.OutpostPathName)))
        except Exception:
            continue
    return out


def _log_active(when: str) -> None:
    """Debug log only: which mission is active. Read only."""
    if not DebugLog.value:
        return
    pc = get_pc()
    if pc is None:
        return
    mdef, status = _active_mission(pc)
    try:
        name = mdef.MissionName if mdef is not None else None
    except Exception:
        name = mdef
    _log(f"Active mission {when}: {name} (status {status})")


# The first time a DLC loads after a save is loaded (by fast travel, a New-U station or
# loading the save in that DLC), the game makes that DLC's story mission active, even
# when it's already finished. This only changes which mission is active: no mission
# status changes, so nothing is locked out. With "DLC Quest Markers" on, the mod puts back
# the mission that was active before, but only when all of these hold:
#   - it's the first arrival in that DLC since the save was loaded,
#   - the game switched to a finished story mission of that same DLC,
#   - the mission the player had is still unfinished,
#   - single player or the co-op host.
# The mission it puts back is read from the game: the one active when the station was
# picked, or for a save load, the one the game set from the save before switching.
CHECK_DELAY = 1.0   # backup check: seconds after the player has control
CHECK_GIVE_UP = 10.0
TRAVEL_MAX = 60.0   # a trip that takes longer than this is ignored
_travel: dict[str, Any] = {}
_entered_dlcs: set[str] = set()   # DLCs arrived in since the save was loaded
_DLC_RE = re.compile(r"^dlc(\d)", re.I)


def _dlc_of(name: str) -> str | None:
    """'dlc1'/'dlc3'/'dlc4' from a map or mission package name, or None for the main game."""
    m = _DLC_RE.match(name)
    return f"dlc{m.group(1)}" if m else None


def _current_map(pc: UObject) -> str:
    """The map the player is in. The world itself lives in a "Loader" package, so this
    goes by the map the loaded New-U stations belong to. Read-only."""
    counts: dict[str, int] = {}
    try:
        for obj in unrealsdk.find_all("EmergencyTeleportOutpost", exact=False):
            name = _map_of(obj._path_name())
            if name.startswith(("default__", "menumap", "loader", "transient")) or "default__" in str(obj).lower():
                continue
            counts[name] = counts.get(name, 0) + 1
    except Exception:
        pass
    if not counts:
        return ""
    return max(counts, key=lambda k: counts[k])


def _mission_status(pc: UObject, mdef: UObject) -> int:
    """A mission's status in the current playthrough, or -1. Read-only."""
    try:
        path = mdef._path_name()
        for entry in pc.MissionPlaythroughData[pc.GetCurrentPlaythrough()].MissionList:
            if entry.MissionDef is not None and entry.MissionDef._path_name() == path:
                return int(entry.Status)
    except Exception:
        pass
    return -1


def _remember_active(pc: UObject | None, why: str = "station picked") -> None:
    """At the moment a station is picked, or a save's missions are applied: which mission
    is active. Read-only."""
    _stop_mission_check()
    _travel.clear()
    if pc is None:
        return
    mdef, status = _active_mission(pc)
    if not (DLCFastTravel.value and DLCQuestMarkers.value):
        return
    if mdef is not None and status in (1, 2, 3):
        _travel.update(mission=mdef, path=mdef._path_name(), name=str(mdef.MissionName),
                       picked=time.monotonic(), why=why)
        _log(f"[mission] remembered {mdef.MissionName} ({why})")


_load_capture = False   # a save is being loaded: the next active mission set is the save's own


@hook("WillowGame.WillowPlayerController:ApplyMissionProfileData", Type.PRE)
def _on_missions_applied(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    """A save's missions are being put on the player. Right after this the game sets the
    save's active mission, and only later any DLC switch. The main menu's character
    preview does this too: skip it."""
    global _load_capture
    try:
        if obj._path_name().lower().startswith("menumap"):
            return
    except Exception:
        return
    _stop_mission_check()
    _travel.clear()
    _entered_dlcs.clear()
    _touched.clear()
    _load_capture = True


@hook("WillowGame.WillowPlayerController:SetActiveMission", Type.PRE)
def _on_set_active(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    """During a save load, the first mission the game makes active is the one in the save.
    It is only read here: the call goes ahead as normal."""
    global _load_capture
    if not _load_capture:
        return
    _load_capture = False
    if not (DLCFastTravel.value and DLCQuestMarkers.value):
        return
    try:
        mdef = args.InMission
        if mdef is None:
            return
        _travel.update(mission=mdef, path=mdef._path_name(), name=str(mdef.MissionName),
                       picked=time.monotonic(), why="save loaded")
        _log(f"[mission] remembered {mdef.MissionName} (save loaded)")
    except Exception as ex:
        _log(f"[mission] couldn't read the save's mission: {ex}")


def _note_arrival(pc: UObject) -> None:
    """Called once per map load: was this the first arrival in its DLC since the save loaded?"""
    if not (DLCFastTravel.value and DLCQuestMarkers.value):
        return
    if _travel.get("first_in_dlc") is not None and _travel.get("map_noted"):
        return  # the game reports each load twice; the second report needs nothing
    current = _current_map(pc)
    dlc = _dlc_of(current)
    if _travel and "first_in_dlc" not in _travel:
        _travel["map"] = current
        _travel["map_noted"] = True
        _travel["first_in_dlc"] = dlc is not None and dlc not in _entered_dlcs
    if dlc is not None:
        _entered_dlcs.add(dlc)


def _start_mission_check(pc: UObject | None = None) -> None:
    """The new map has loaded. The game makes its DLC switch before this point, so if it
    already happened, deal with it now, behind the loading screen. Otherwise check again
    once the player has control, in case the game switches later."""
    if not _travel or _travel.get("checking") or _travel.get("done"):
        return
    if time.monotonic() - _travel["picked"] > TRAVEL_MAX:
        _travel.clear()
        return
    if pc is not None:
        current, status = _active_mission(pc)
        if current is not None and current._path_name() != _travel["path"] and status == 4:
            _travel["done"] = True
            _log("[mission] checked while the map loaded")
            _check_active_after_travel(pc)
            return
    if not _travel.get("first_in_dlc"):
        _travel["done"] = True  # nothing can be switched back on this trip
        return
    _travel.update(checking=True, loaded=time.monotonic(), ready=None)
    for path in TICK_FUNCS:
        try:
            add_hook(path, Type.POST, "FTA_MissionCheck", _mission_check_tick)
        except Exception:
            pass


def _stop_mission_check() -> None:
    for path in TICK_FUNCS:
        try:
            remove_hook(path, Type.POST, "FTA_MissionCheck")
        except Exception:
            pass
    if _travel:
        _travel["checking"] = False


def _mission_check_tick(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    now = time.monotonic()
    if not _travel.get("checking"):
        _stop_mission_check()
        return
    if now - _travel["loaded"] > CHECK_GIVE_UP:
        _log("[mission] gave up waiting for the player to have control")
        _travel["done"] = True
        _stop_mission_check()
        return
    pc = get_pc()
    try:
        in_control = pc is not None and pc.Pawn is not None and not pc.bCinematicMode and _saving == 0
    except Exception:
        in_control = False
    if not in_control:
        _travel["ready"] = None
        return
    if _travel.get("ready") is None:
        _travel["ready"] = now
    if now - _travel["ready"] < CHECK_DELAY:
        return
    _travel["done"] = True
    _stop_mission_check()
    _check_active_after_travel(pc)


def _check_active_after_travel(pc: UObject) -> None:
    original = _travel.get("mission")
    current, status = _active_mission(pc)
    if original is None or current is None:
        return
    if current._path_name() == _travel["path"] or status != 4:
        return  # unchanged, or changed to something unfinished: leave it alone
    old_status = _mission_status(pc, original)
    if old_status not in (1, 2, 3):
        _log(f"[mission] the game switched to the finished {current.MissionName}, but "
             f"{_travel['name']} has status {old_status}, so it was left as is")
        return  # the old mission isn't unfinished any more
    if not (DLCFastTravel.value and DLCQuestMarkers.value):
        return
    name = _travel["name"]
    _log(f"[mission] the game switched the active mission from {name} to the finished {current.MissionName}")
    map_dlc = _dlc_of(_travel.get("map", ""))
    mission_dlc = _dlc_of(current._path_name())
    plot = bool(getattr(current, "bPlotCritical", False))
    _log(f"[mission] map {_travel.get('map')} ({map_dlc}), first arrival in it: {_travel.get('first_in_dlc')}, "
         f"switched-to mission from {mission_dlc}, story mission: {plot}")
    if not _travel.get("first_in_dlc"):
        _log("[mission] not the first arrival in this DLC; leaving the active mission as is")
        return
    if map_dlc is None or mission_dlc != map_dlc or not plot:
        _log("[mission] not this DLC's story mission; leaving the active mission as is")
        return
    if not _can_restore(pc):
        _log("[mission] not the host; leaving the active mission as is")
        return
    _restore_active(pc, original)


def _can_restore(pc: UObject) -> bool:
    """Single player or the co-op host only."""
    try:
        return int(pc.WorldInfo.NetMode) in (0, 2)  # standalone, listen server
    except Exception:
        return False


def _restore_active(pc: UObject, original: UObject) -> bool:
    """Put back the player's own mission through the game's own step, then check it."""
    trackers = [t for t in unrealsdk.find_all("MissionTracker", exact=False)
                if "Default__" not in str(t) and not str(t).startswith("menumap")]
    try:
        if len(trackers) == 1:
            trackers[0].ServerSetActiveMission(original)
        else:
            pc.SetActiveMission(original)
    except Exception as ex:
        _log(f"[mission] couldn't restore {_travel['name']}: {ex}")
        return False
    current, _status = _active_mission(pc)
    if current is not None and current._path_name() == _travel["path"]:
        _log(f"[mission] restored {_travel['name']} as the active mission")
        return True
    _log(f"[mission] restoring {_travel['name']} didn't take")
    return False


def _undo_diamond() -> None:
    global _diamond_for
    _diamond_for = None
    while _diamond_changed:
        mdef, target, turnin = _diamond_changed.pop()
        try:
            mdef.TargetFastTravelStation = target
            mdef.TurnInFastTravelStation = turnin
        except Exception as ex:
            _log(f"Couldn't put back the mission's stations: {ex}")


def _point_diamond(helper: UObject) -> None:
    """The game updates the menu many times while it's open. The diamond is worked out on
    the first update only; later updates with the same active mission do nothing."""
    global _diamond_for
    if not DLCFastTravel.value or not DLCQuestMarkers.value:
        _undo_diamond()
        return
    pc = get_pc()
    if pc is None:
        return
    try:
        active = pc.MissionPlaythroughData[pc.GetCurrentPlaythrough()].ActiveMission
        key = active._path_name() if active is not None else ""
    except Exception:
        key = None
    if key is not None and key == _diamond_for:
        return
    _undo_diamond()
    _diamond_for = key
    mdef, status = _active_mission(pc)
    try:
        if mdef is None or not mdef.bIsDlcMissionDefinition or status not in (1, 2, 3):
            return
        # 1 = in progress: where the objectives are. 2/3 = done: where it's turned in.
        wp = mdef.TargetWaypointDefinition if status == 1 else mdef.TurnInWaypointDefinition
        if wp is None:
            return
        where = str(wp.PersistentLevelName).lower()
        maps = _station_maps()
        locations = helper.Locations
        station = next((str(locations[i].OutpostName) for i in range(len(locations))
                        if maps.get(str(locations[i].OutpostName)) == where), None)
        current = str(mdef.TargetFastTravelStation) if status == 1 else str(mdef.TurnInFastTravelStation)
        if station is None or station == current:
            return
        _diamond_changed.append((mdef, str(mdef.TargetFastTravelStation), str(mdef.TurnInFastTravelStation)))
        mdef.TargetFastTravelStation = station
        mdef.TurnInFastTravelStation = station
        _log(f"Quest diamond: {mdef.MissionName} ({where}) on {station}")
    except Exception as ex:
        _log(f"Couldn't place the quest diamond: {ex}")


# Travelling to Arid Badlands (Claptrap) from another map loads the map but never moves
# the player from the off-map holding area to the station. Asking for the same travel
# again once the map is loaded works, so the mod does that automatically.
RETRY_AREAS = {"FTA_AridBadlands"}
# After arriving, move the player to where the map's own entrance puts them.
ARRIVAL_POINTS = {"FTA_AridBadlands": "DLC4_Arid_Badlands_p.TheWorld:PersistentLevel.TeleporterDestination_2"}
RELOCATE_DELAY = 1.0      # quiet time after the game's last teleport before moving
RELOCATE_WINDOW = 5.0     # keep checking this long after a move in case the game moves the player back
RELOCATE_MAX = 4
RETRY_DELAY = 1.5
RETRY_GIVE_UP = 60.0
RETRY_MAX = 3
STUCK_FALLBACK = 8.0      # retry even without the usual "map loaded" sign after this long stuck
_watch: dict[str, Any] = {}


@hook("WillowGame.WillowPlayerController:ServerTeleportPlayerToOutpost", Type.PRE)
def _on_travel_request(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    """Runs when a station is picked in the menu, not during loading."""
    _undo_diamond()
    if not _watch.get("retrying"):
        _remember_active(obj)
    try:
        name = str(args.OutpostName)
    except Exception:
        return
    _note_target(name)
    if not _watch.get("retrying"):
        _want_turn(name)
    _log_active("before travel")
    if _watch.get("retrying"):
        return
    if name in RETRY_AREAS or name in ARRIVAL_POINTS:
        _watch.clear()
        _watch.update(name=name, resets=0, loaded_at=None, arrived_at=None, started=time.monotonic())
        _start_watch()
    else:
        _stop_watch()


@hook("WillowGame.WillowPlayerController:ResetMapChangeTeleportFlags", Type.POST)
def _on_map_change_step(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    if _watch.get("name"):
        _watch["resets"] = _watch.get("resets", 0) + 1
        if _watch["resets"] >= 2 and _watch.get("loaded_at") is None:
            _watch["loaded_at"] = time.monotonic()


@hook("WillowGame.WillowPlayerController:TeleportPlayerToOutpost", Type.PRE)
def _on_arrival(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    """The game is moving the player to the station. Nothing is read here."""
    _arm_turn()
    name = _watch.get("name")
    if not name:
        return
    if name in ARRIVAL_POINTS:
        _watch["arriving"] = True
        _watch["finishes"] = 0
        _watch["retrying"] = False
    else:
        _stop_watch()


@hook("WillowGame.WillowPlayerController:SetMapChangeCinematicMode", Type.PRE)
def _on_leaving_map(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    """A new map change has started after we arrived (another fast travel, or walking
    through a zone exit). Stop watching so the arrival move can't follow the player
    into the next map. Nothing is read here."""
    if _watch.get("arrived_at") is not None:
        _stop_watch()


def _note_teleport() -> None:
    if _turn.get("armed"):
        _turn["last_tp"] = time.monotonic()
    if _watch.get("name"):
        _watch["last_tp"] = time.monotonic()


@hook("WillowGame.WillowPlayerController:TeleportPlayer", Type.POST)
def _on_teleport_player(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    """The game moved the player. Only the time is noted; nothing is read."""
    _note_teleport()


@hook("WillowGame.WillowPlayerController:OnTeleport", Type.POST)
def _on_teleport_event(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    _note_teleport()


@hook("WillowGame.WillowPlayerController:FinishTransitionEntryVisibilityCheck", Type.PRE)
def _before_visibility_done(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> Any:
    """Just before the loading screen would end at the station, run the map's own arrival
    teleport instead, the way the Wayward Pass entrance does. The game then keeps the
    loading screen up through its own check, so there's no flicker at the station."""
    name = _watch.get("name")
    if not _watch.get("arriving") or name not in ARRIVAL_ACTION or _watch.get("finishes", 0) != 1:
        return None
    try:
        act = _find_action(name)
        if act is None:
            return None
        obj.OnTeleport(act)
    except Exception as ex:
        _log(f"[travel] early arrival teleport failed: {ex}")
        return None
    now = time.monotonic()
    _watch.update(arriving=False, finishes=2, arrived_at=now, moved_at=now, moves=1, report_at=now + 2.0,
                  face_pending=True)
    _log(f"[travel] ran the map's arrival teleport behind the loading screen for {name}")
    return Block


@hook("WillowGame.WillowPlayerController:FinishTransitionEntryVisibilityCheck", Type.POST)
def _on_visibility_done(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    """The game places the player at the station when its second visibility check ends.
    Move them only after that, or the game puts them back. Nothing is read here."""
    global _load_capture
    _load_capture = False
    _turn_on_visibility_done(obj)
    _log_active("map loaded")
    _note_arrival(obj)
    _start_mission_check(obj)
    if _watch.get("arriving"):
        _watch["finishes"] = _watch.get("finishes", 0) + 1
        if _watch["finishes"] >= 2:
            _watch["arriving"] = False
            _watch["arrived_at"] = time.monotonic()


TICK_FUNCS = ("Engine.PlayerController:PlayerTick", "WillowGame.WillowPlayerController:PlayerTick")


def _start_watch() -> None:
    for path in TICK_FUNCS:
        try:
            add_hook(path, Type.POST, "FTA_TravelWatch", _watch_tick)
        except Exception:
            pass


def _stop_watch() -> None:
    _watch.clear()
    for path in TICK_FUNCS:
        try:
            remove_hook(path, Type.POST, "FTA_TravelWatch")
        except Exception:
            pass


def _watch_tick(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    name = _watch.get("name")
    if not name:
        return
    now = time.monotonic()
    if now - _watch.get("started", now) > RETRY_GIVE_UP:
        _log("[travel] gave up watching")
        _stop_watch()
        return
    arrived_at = _watch.get("arrived_at")
    if arrived_at is not None:
        last_tp = _watch.get("last_tp") or 0.0
        moved_at = _watch.get("moved_at")
        report_at = _watch.get("report_at")
        if report_at is not None and now >= report_at:
            _watch["report_at"] = None
            _report_trigger(name)
        if _watch.get("face_pending") and now - max(last_tp, moved_at or 0.0) >= 0.5:
            pc = get_pc()
            try:
                ready = pc is not None and not pc.bCinematicMode
            except Exception:
                ready = False
            if ready:
                _watch["face_pending"] = False
                _face_arrival(name)
        if moved_at is not None:
            # Already moved once. The game sometimes finishes a second teleport afterwards
            # and puts the player back on the station; move them again if so.
            if now - moved_at > RELOCATE_WINDOW or _watch.get("moves", 0) >= RELOCATE_MAX:
                _stop_watch()
                return
            if last_tp <= moved_at:
                return
        if now - max(arrived_at, last_tp) >= RELOCATE_DELAY:
            _relocate(name)
        return
    if name not in RETRY_AREAS:
        return
    # Keep watching until the player actually reaches the station (the arrival hook takes
    # over then). Retry whenever they've sat in the off-map holding area for a while, rather
    # than checking once: how long the map takes to load varies.
    pc = get_pc()
    try:
        stuck = pc is not None and pc.bCinematicMode and pc.Pawn is not None and pc.Pawn.Location.Z < -100000
    except Exception:
        stuck = False
    if not stuck:
        _watch["stuck_since"] = None
        return
    if _watch.get("stuck_since") is None:
        _watch["stuck_since"] = now
    stuck_for = now - _watch["stuck_since"]
    loaded_at = _watch.get("loaded_at")
    map_loaded = loaded_at is not None and now - loaded_at >= RETRY_DELAY
    if not (map_loaded and stuck_for >= RETRY_DELAY) and stuck_for < STUCK_FALLBACK:
        return
    if _watch.get("retries", 0) >= RETRY_MAX:
        _log(f"[travel] still stuck after {RETRY_MAX} retries, giving up")
        _stop_watch()
        return
    _watch["retries"] = _watch.get("retries", 0) + 1
    _log(f"[travel] stuck in the holding area, asking again for {name} (try {_watch['retries']})")
    _watch["retrying"] = True
    _watch["stuck_since"] = None
    _watch["loaded_at"] = now  # the map is loaded by now; wait RETRY_DELAY before checking again
    try:
        pc.ServerTeleportPlayerToOutpost(OutpostName=name)
    except Exception as ex:
        _log(f"[travel] retry failed: {ex}")
        _stop_watch()


# Where the Wayward Pass exit puts the player, and the direction they walk from there
# (down the road into the map), in Unreal rotation units (65536 = a full turn).
ARRIVAL_SPOT = {"FTA_AridBadlands": (2221.0, 42678.0, 150.0)}
ARRIVAL_YAW = {"FTA_AridBadlands": 32112}
# The trigger the player lands in when coming from Wayward Pass. Touching it is what
# arms the Claptrap boss fight, so the mod reports whether it fired.
ARRIVAL_TRIGGER = {"FTA_AridBadlands": "DLC4_Arid_Badlands_p.TheWorld:PersistentLevel.Main_Sequence.MINAC_Fight.SeqEvent_Touch_0"}
BOSS_START = {"FTA_AridBadlands": "DLC4_Arid_Badlands_p.TheWorld:PersistentLevel.Main_Sequence.MINAC_Fight.SeqEvent_Touch_35"}


def _dist2d(a: Any, x: float, y: float) -> float:
    return ((a.X - x) ** 2 + (a.Y - y) ** 2) ** 0.5


# The map's own teleport action that the Wayward Pass entrance runs on arrival.
ARRIVAL_ACTION = {"FTA_AridBadlands": ("DLC4_Arid_Badlands", "Main_Sequence", "SeqAct_Teleport_0")}


def _near(pawn: Any, spots: list) -> bool:
    here = pawn.Location
    return any(_dist2d(here, x, y) < 300 for x, y, _ in spots)


def _find_action(name: str) -> Any:
    level, seq, obj_name = ARRIVAL_ACTION[name]
    for act in unrealsdk.find_all("SeqAct_Teleport", exact=False):
        try:
            if act.Name == obj_name and act.Outer.Name == seq and act._path_name().startswith(level):
                return act
        except Exception:
            continue
    return None


def _relocate(name: str) -> None:
    """Backup for when the early arrival teleport didn't run: run the map's own arrival
    teleport now that the player is standing in the map."""
    pc = get_pc()
    try:
        pawn = pc.Pawn
        if pawn is None or pc.bCinematicMode or pawn.Location.Z < -100000:
            return  # not in the map yet; try again next tick
        dest = unrealsdk.find_object("Actor", ARRIVAL_POINTS[name])
        d = dest.Location
        spots = [(d.X, d.Y, d.Z), ARRIVAL_SPOT.get(name, (d.X, d.Y, d.Z))]
        if _watch.get("moves") and _near(pawn, spots):
            _watch["moved_at"] = time.monotonic()  # still where we put them; nothing to do
            return
        act = _find_action(name)
        if act is None:
            _log("[travel] map's arrival teleport action not found")
            _stop_watch()
            return
        pc.OnTeleport(act)
        _log(f"[travel] ran the map's arrival teleport after arriving for {name}: moved={_near(pawn, spots)}")
        now = time.monotonic()
        _watch["moves"] = _watch.get("moves", 0) + 1
        _watch.update(moved_at=now, report_at=now + 2.0, face_pending=True)
    except Exception as ex:
        _log(f"[travel] couldn't move to the arrival point: {ex}")
        _stop_watch()


def _face_arrival(name: str) -> None:
    """Point the player down the road into the map, the way you'd be walking after the
    Wayward Pass exit."""
    yaw = ARRIVAL_YAW.get(name)
    pc = get_pc()
    if yaw is None or pc is None:
        return
    rot = unrealsdk.make_struct("Rotator", Pitch=0, Yaw=yaw, Roll=0)
    try:
        pc.ClientSetRotation(rot)
    except Exception:
        try:
            pc.SetRotation(rot)
        except Exception as ex:
            _log(f"[travel] couldn't set the facing: {ex}")
            return
    _log(f"[travel] facing set for {name}")


def _report_trigger(name: str) -> None:
    """Debug log only: say whether the arrival trigger fired and the boss start is armed. Read only."""
    if not DebugLog.value:
        return
    for label, table in (("arrival trigger fired", ARRIVAL_TRIGGER), ("boss start enabled", BOSS_START)):
        if name not in table:
            continue
        try:
            ev = unrealsdk.find_object("SequenceEvent", table[name])
            _log(f"[travel] {label}: TriggerCount={ev.TriggerCount} bEnabled={ev.bEnabled}")
        except Exception as ex:
            _log(f"[travel] {label}: <{ex}>")


# ---------------------------------------------------------------- arrival setup (loaded map only)

# When a map with one of our stations loads, a few of its objects are adjusted in game
# memory (from RedxYeti's DLC Fast Travel mod). These are the loaded map's own objects,
# which the game builds afresh on every load; the save is never touched.

# Which way you face when you arrive at the extra stations (Unreal yaw, 65536 = a full
# turn). The other areas keep the game's own placement; Arid Badlands has its own arrival
# handling below.
ARRIVAL_FACING: dict[str, int] = {
    "FTA_RidgewayMidpoint": -23871,
    "FTA_TartarusTown": 59428,
    "FTA_HallowsEndTown": -11327,
    "FTA_LumberYardBridge": -15423,
}
# Turns applied to the player once they've arrived and have control, on top of the way
# the game faces them (positive turns right; 16384 = 90 degrees). Turning the station
# itself doesn't change the arrival facing at these stations.
ARRIVAL_TURN: dict[str, int] = {
    "FTA_Ridgeway": 19114,  # about 105 degrees to the right
}
# Stations that put you somewhere other than at the station: once you've arrived and have
# control, you're moved to this spot and faced this way (x, y, z), yaw. Only the player
# is moved; the station stays where it is.
ARRIVAL_MOVE: dict[str, tuple[tuple[float, float, float], int]] = {
    "FTA_ArmoryVault": ((3827.6, 11468.6, -428.9), 15544),
}
TURN_QUIET = 0.3      # seconds with no teleport, and the player in control, before checking
TURN_GIVE_UP = 30.0
_turn: dict[str, Any] = {}
# Stations moved into a better spot, with the points the game places you on when you
# arrive there: station -> (location, {exit point: (location, yaw)}).
_TARTARUS = "DLC4_Tartarus_Station_p.TheWorld:PersistentLevel.Note_"
MOVED_STATIONS: dict[str, tuple[tuple[float, float, float], dict[str, tuple[tuple[float, float, float], int]]]] = {
    "FTA_TartarusTown": ((3668.6, -1869.5, 2122.8), {
        _TARTARUS + "32": ((3628.0, -714.0, 2208.8), 40580),
        _TARTARUS + "35": ((3831.7, -928.9, 2208.8), 40682),
        _TARTARUS + "34": ((4022.7, -1130.5, 2211.6), 40682),
        _TARTARUS + "33": ((4090.9, -1544.3, 2208.8), 40989),
    }),
}
OUTPOST_DEFINITION = "gd_emergencyteleportoutpost.OutpostDefinition"

# The station of ours picked in the menu, so the next map load can tell the game exactly
# which station to place you at. Cleared once used or when another station is picked,
# and ignored if it's older than a minute. A trip can pass through more than one map
# commit (such as a transition map), so a load into a different map leaves it alone.
_arrival_target: str | None = None
_arrival_picked = 0.0


def _note_target(name: str) -> None:
    global _arrival_target, _arrival_picked
    _arrival_target = name if name.startswith(PREFIX) else None
    _arrival_picked = time.monotonic()


def _set_vector(vec: Any, xyz: tuple[float, float, float]) -> None:
    vec.X, vec.Y, vec.Z = xyz


def _setup_map(map_name: str) -> None:
    """Face, move and (if needed) enable our stations in the map that's loading."""
    for area in AREAS:
        name, path = area[1], area[3]
        if _map_of(path) != map_name:
            continue
        yaw, moved = ARRIVAL_FACING.get(name), MOVED_STATIONS.get(name)
        if yaw is None and moved is None:
            continue
        try:
            actor = unrealsdk.find_object("EmergencyTeleportOutpost", path)
        except Exception:
            actor = None
        if actor is None:
            _log(f"[arrival] station for {name} not found in {map_name}")
            continue
        try:
            if actor.InteractiveObjectDefinition is None:
                actor.InteractiveObjectDefinition = unrealsdk.find_object(
                    "EmergencyTeleportOutpostDefinition", OUTPOST_DEFINITION)
                _log(f"[arrival] gave {name} a New-U station definition")
            if moved is not None:
                _set_vector(actor.Location, moved[0])
                for note_path, (xyz, note_yaw) in moved[1].items():
                    note = unrealsdk.find_object("Note", note_path)
                    _set_vector(note.Location, xyz)
                    note.Rotation.Yaw = note_yaw
            if yaw is not None:
                actor.Rotation.Yaw = yaw
            if yaw is not None or moved is not None:
                _log(f"[arrival] set up {name}: facing={yaw is not None}, moved={moved is not None}")
        except Exception as ex:
            _log(f"[arrival] couldn't set up {name}: {ex}")


def _set_arrival(game: UObject, map_name: str) -> None:
    """Tell the game which of our stations to place you at in the map that's loading."""
    global _arrival_target
    name = _arrival_target
    if name is None:
        return
    if time.monotonic() - _arrival_picked > TRAVEL_MAX:
        _arrival_target = None
        return
    area = next((a for a in AREAS if a[1] == name), None)
    if area is None:
        _arrival_target = None
        return
    if _map_of(area[3]) != map_name:
        _log(f"[arrival] map {map_name} loading, waiting for {_map_of(area[3])} for {name}")
        return
    _arrival_target = None
    try:
        game.TeleporterDestinationString = area[3]
        _log(f"[arrival] arrival station set for {name}")
    except Exception as ex:
        _log(f"[arrival] couldn't set the arrival station for {name}: {ex}")


@hook("WillowGame.WillowGameInfo:TravelToOutpost", Type.PRE)
def _on_travel_to_outpost(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    """The host's side of a fast travel. Only the station name is noted."""
    try:
        _note_target(str(args.OutpostName))
    except Exception:
        pass


@hook("WillowGame.WillowGameInfo:PreCommitMapChange", Type.POST)
def _on_map_commit(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    """The next map is loaded and about to start (host only)."""
    if not DLCFastTravel.value:
        return
    try:
        map_name = str(args.NextMapName).lower()
    except Exception:
        return
    _setup_map(map_name)
    _set_arrival(obj, map_name)


def _want_turn(name: str) -> None:
    """A station was picked: remember the turn, but wait for the arrival to start it."""
    _stop_turn()
    if (name in ARRIVAL_TURN or name in ARRIVAL_MOVE) and DLCFastTravel.value:
        _turn.update(name=name, picked=time.monotonic())


def _arm_turn() -> None:
    """The game is placing the player at the station."""
    if _turn.get("name") and not _turn.get("armed"):
        now = time.monotonic()
        _turn.update(armed=now, last_tp=now, finishes=0)
        for path in TICK_FUNCS:
            try:
                add_hook(path, Type.POST, "FTA_TurnWatch", _turn_tick)
            except Exception:
                pass


def _stop_turn() -> None:
    _turn.clear()
    for path in TICK_FUNCS:
        try:
            remove_hook(path, Type.POST, "FTA_TurnWatch")
        except Exception:
            pass


def _turn_tick(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    name = _turn.get("name")
    if not name:
        _stop_turn()
        return
    if not _turn.get("armed"):
        return  # picked, but the player hasn't reached the station yet
    now = time.monotonic()
    if now - _turn["picked"] > TURN_GIVE_UP:
        _log(f"[arrival] gave up turning for {name}")
        _stop_turn()
        return
    pc = get_pc()
    try:
        ready = (pc is not None and pc.Pawn is not None and not pc.bCinematicMode
                 and pc.Pawn.Location.Z > -100000)
    except Exception:
        ready = False
    if not ready:
        _turn["last_tp"] = now  # still loading: start the quiet time once in control
        return
    if now - _turn["last_tp"] < TURN_QUIET:
        return
    if _turn.get("target") is None:
        _apply_turn(pc, name, "once in control")   # same-map trip, or the early step didn't run
    elif name in ARRIVAL_MOVE:
        (x, y, z), _yaw = ARRIVAL_MOVE[name]
        try:
            loc = pc.Pawn.Location
            off = ((loc.X - x) ** 2 + (loc.Y - y) ** 2) ** 0.5
        except Exception:
            off = 0.0
        if off > 200:
            _log(f"[arrival] the game moved the player back at {name}; moving again")
            _apply_turn(pc, name, "again")
    elif name in ARRIVAL_TURN:
        try:
            yaw = int(pc.Rotation.Yaw)
        except Exception:
            yaw = _turn["target"]
        if (yaw - _turn["target"]) % 65536 != 0:
            _log(f"[arrival] the game reset the facing at {name} ({yaw}); turning again")
            _set_yaw(pc, _turn["target"])
    _stop_turn()


def _set_yaw(pc: UObject, yaw: int) -> None:
    rot = unrealsdk.make_struct("Rotator", Pitch=int(pc.Rotation.Pitch), Yaw=yaw, Roll=0)
    try:
        pc.ClientSetRotation(rot)
    except Exception:
        pc.SetRotation(rot)


def _apply_turn(pc: UObject, name: str, when: str) -> None:
    """Turn (or move) the player for this station, once."""
    if name in ARRIVAL_MOVE:
        (x, y, z), yaw = ARRIVAL_MOVE[name]
        try:
            pc.NoFailSetPawnLocation(pc.Pawn, unrealsdk.make_struct("Vector", X=x, Y=y, Z=z))
            rot = unrealsdk.make_struct("Rotator", Pitch=0, Yaw=yaw, Roll=0)
            try:
                pc.ClientSetRotation(rot)
            except Exception:
                pc.SetRotation(rot)
            loc = pc.Pawn.Location
            _turn["target"] = yaw
            _log(f"[arrival] moved the player for {name} to ({loc.X:.0f}, {loc.Y:.0f}, {loc.Z:.0f}) ({when})")
        except Exception as ex:
            _log(f"[arrival] couldn't move the player for {name}: {ex}")
        return
    try:
        before = int(pc.Rotation.Yaw)
        target = before + ARRIVAL_TURN[name]
        _set_yaw(pc, target)
        _turn["target"] = target
        _log(f"[arrival] turned the player at {name}: yaw {before} -> {target} ({when})")
    except Exception as ex:
        _log(f"[arrival] couldn't turn the player at {name}: {ex}")


def _turn_on_visibility_done(pc: UObject) -> None:
    """The game places the player at the station when its second visibility check ends,
    still behind the loading screen. Turn them right then, so the turn isn't seen."""
    if not _turn.get("armed") or _turn.get("target") is not None:
        return
    _turn["finishes"] = _turn.get("finishes", 0) + 1
    if _turn["finishes"] >= 2:
        _apply_turn(pc, _turn["name"], "behind the loading screen")
        _turn["last_tp"] = time.monotonic()


# The New-U menu asks IsFastTravelEnabled to choose between the Fast Travel and the
# character tab. Opened away from a station, some maps (such as The Bunker) answer no
# even though their own station allows travel, so the menu is stuck on the character
# tab. For the hotkey, answer yes unless the game has restricted travel right now.
_hotkey_menu = False


@hook("WillowGame.FastTravelGFxHelper:IsFastTravelEnabled", Type.PRE)
def _hotkey_fast_travel_enabled(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> Any:
    if not _hotkey_menu:
        return None
    pc = get_pc()
    try:
        if pc is None or pc.bTeleporterRestricted or pc.bCinematicMode:
            return None
    except Exception:
        return None
    return Block, True


@hook("WillowGame.RegistrationStationGFxMovie:OnClose", Type.PRE)
def _on_menu_close(obj: UObject, args: WrappedStruct, ret: Any, func: BoundFunction) -> None:
    global _hotkey_menu
    _hotkey_menu = False
    _undo_diamond()


# ---------------------------------------------------------------- keybind

@keybind(
    identifier="Open Fast Travel Menu/Respec",
    key=None,
    event_filter=EInputEvent.IE_Pressed,
    description="Opens the New-U fast travel / respec station menu from anywhere",
)
def doFastTravel() -> None:
    pc = get_pc()
    if pc is None or pc.Pawn is None:
        return
    global _hotkey_menu
    _hotkey_menu = True
    pc.PlayGfxMovieDefinition("ui_registration_station.Definitions.registration_station_def")


def _enable() -> None:
    _log("=== Fast Travel Anywhere enabled ===")
    _log(f"Settings: DLC Fast Travel={DLCFastTravel.value}, DLC Quest Markers={DLCQuestMarkers.value}")
    if DLCFastTravel.value:
        _load_postcards()
        try:
            unrealsdk.load_package("dlc1_registrationstationlist")
        except Exception as ex:
            _log(f"Couldn't load dlc1_registrationstationlist: {ex}")
        _ned_postcards()
    _refresh(get_pc())


def _disable() -> None:
    _stop_turn()
    _stop_mission_check()
    _travel.clear()
    _revert()


build_mod(options=[DLCFastTravel, DLCQuestMarkers, DebugLog], on_enable=_enable, on_disable=_disable)
