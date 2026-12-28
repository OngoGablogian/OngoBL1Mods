"""
SDU Guaranteed - Borderlands 1 GOTY / GOTY Enhanced (willow1-mod-manager)

Guarantees the Backpack SDU from every Claptrap mission that can give one in the
unmodded game, without adding any SDUs the game wouldn't normally give.

Based on "SDU Guaranteed" by Miner Of Worlds (MOW531), GPL-3.0.

How the game decides:
- Every base game Claptrap Rescue (and Lockdown Palace) rewards the same balance,
  gd_itemgrades...ItemGrade_SDU_InventorySlots. Below game stage 33 it's always a
  Backpack SDU; from 33 up it's always a grenade mod. So whether a mission gives an
  SDU depends only on its game stage.
- The Zombie Island and Claptrap's New Robot Revolution Claptraps each have their own
  balance, used by that one mission only.

What this mod does:
- The shared base game balance is left alone. A guaranteed copy of it is made, and
  missions are pointed at the copy only where the unmodded game can give an SDU:
  - Safe House, The Lost Cave, New Haven, Tetanus Warren and Scrapyard: both
    playthroughs.
  - Krom's Canyon, Trash Coast, Old Haven, The Salt Flats, Crimson Fastness and
    Lockdown Palace: Playthrough 1 only. On Playthrough 2 they keep their normal
    grenade mod reward. Lockdown Palace can always be done on Playthrough 1, so it
    can't be missed.
- The two DLC balances are patched directly, since each is used by one mission.
"""

from __future__ import annotations

import argparse
from typing import Any

import unrealsdk
from unrealsdk import logging
from unrealsdk.hooks import Type
from unrealsdk.unreal import BoundFunction, UObject, WrappedStruct

from mods_base import build_mod, command, get_pc, hook

# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #

BALANCE_CLASS = "InventoryBalanceDefinition"
MISSION_CLASS = "MissionDefinition"

# Shared by every base game Claptrap Rescue. Never patched: only copied.
BASE_BALANCE = "gd_itemgrades.StorageDeckUpgrades.ItemGrade_SDU_InventorySlots"

# Each used by a single DLC Claptrap, so they're patched directly.
DLC_BALANCES: tuple[str, ...] = (
    # Claptrap Rescue: The Lumber Yard (The Zombie Island of Dr. Ned)
    "dlc1_gd_itemgrades.StorageDeckUpgrades.dlc1_ItemGrade_SDU_InventorySlots",
    # It's a Trap... Clap (Claptrap's New Robot Revolution)
    "DLC4_Itemgrades.StorageDeckUpgrades.ItemGrade_SDU_InventorySlots",
)

# Base game Claptraps which can give an SDU on Playthrough 2. Guaranteed on both.
ALWAYS_MISSIONS: tuple[str, ...] = (
    "Z0_Missions.Missions.M_ClaptrapRescueSafehouse",  # Safe House
    "Z0_Missions.Missions.M_ClaptrapRescueLostCave",  # The Lost Cave
    "Z1_Missions.Missions.M_ClaptrapRescueNewHaven",  # New Haven
    "Z1_Missions.Missions.M_ClaptrapRescueTrashCave",  # Tetanus Warren
    "Z1_Missions.Missions.M_ClaptrapRescueScrapyard",  # Scrapyard
)

# Claptraps which always give an SDU on Playthrough 1 but never on Playthrough 2,
# plus Lockdown Palace, which can be a grenade mod even on Playthrough 1. Guaranteed
# on Playthrough 1 only, so a high level character can't miss one there, and
# Playthrough 2 keeps its normal (grenade mod) rewards.
PT1_ONLY_MISSIONS: tuple[str, ...] = (
    "Z1_Missions.Missions.M_ClaptrapRescueCanyon",  # Krom's Canyon
    "Z1_Missions.Missions.M_ClaptrapRescueTrashCoast",  # Trash Coast
    "Z1_Missions.Missions.M_ClaptrapRescueOldHaven",  # Old Haven
    "Z2_Missions.Missions.M_ClaptrapRescueSanctuary",  # The Salt Flats
    "Z2_Missions.Missions.M_ClaptrapRescueLanceBunker",  # Crimson Fastness
    "dlc3_SideMissions.SideMissions.M_dlc3_ClaptrapRescue",  # Lockdown Palace (Knoxx)
)

# What GetCurrentPlaythrough() returns on Playthrough 1.
PLAYTHROUGH_1 = 0

GUARANTEED_COPY_NAME = "SDUGuaranteed_GuaranteedSDU"

SDU_ITEM = "gd_StorageDeckUpgrade.INV_InventorySpace.INV_InventorySpace"
FALLBACK_MANUFACTURER = "gd_manufacturers.Manufacturers.Dahl"

MIN_STAGE = 1
MAX_STAGE = 999

# balance path -> standalone copies of its original Manufacturers entries
_originals: dict[str, list[WrappedStruct]] = {}

# mission path -> its original ItemRewards
_mission_originals: dict[str, list[UObject | None]] = {}

# Path of the guaranteed copy, once made. Looked up by path each time rather than
# holding the object, since the game may clean it up between maps.
_copy_path: str | None = None

# Packages which failed to load, e.g. from a DLC which isn't installed. Not retried.
_missing: set[str] = set()


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _find(cls: str, path: str, load: bool = True) -> UObject | None:
    """
    Find an object, loading its package only if the object isn't in memory already.
    A package that fails to load is remembered and not tried again. Never raises.
    """
    try:
        found = unrealsdk.find_object(cls, path)
        if found is not None:
            return found
    except Exception:  # noqa: BLE001 - not loaded
        pass

    package = path.split(".", 1)[0]
    if not load or package in _missing:
        return None
    try:
        unrealsdk.load_package(package)
        found = unrealsdk.find_object(cls, path)
    except Exception:  # noqa: BLE001 - package may not exist (DLC not owned)
        found = None
    if found is None:
        _missing.add(package)
    return found


def _copy_struct(src: WrappedStruct) -> WrappedStruct:
    """Make a standalone copy of a struct (arrays/sub-structs copied by value)."""
    dst = unrealsdk.make_struct(src._type.Name)  # noqa: SLF001
    for prop in src._type._properties():  # noqa: SLF001
        try:
            setattr(dst, prop.Name, getattr(src, prop.Name))
        except Exception:  # noqa: BLE001 - e.g. unusual fixed arrays; leave default
            pass
    return dst


def _playthrough() -> int | None:
    """The current playthrough index, or None if it can't be read yet."""
    try:
        pc = get_pc()
        if pc is None:
            return None
        return int(pc.GetCurrentPlaythrough())
    except Exception:  # noqa: BLE001
        return None


# --------------------------------------------------------------------------- #
# Balances
# --------------------------------------------------------------------------- #


def _is_patched(bal: UObject, sdu: UObject) -> bool:
    try:
        mfrs = bal.Manufacturers
        if len(mfrs) != 1 or len(mfrs[0].Grades) != 1:
            return False
        grade = mfrs[0].Grades[0]
        return (
            grade.GradeModifiers.CustomInventoryDefinition == sdu
            and grade.GameStageRequirement.MinGameStage == MIN_STAGE
            and grade.GameStageRequirement.MaxGameStage == MAX_STAGE
            and grade.MinSpawnProbabilityModifier.BaseValueConstant == 1
            and grade.MaxSpawnProbabilityModifier.BaseValueConstant == 1
        )
    except Exception:  # noqa: BLE001
        return False


def _patch_one(bal: UObject, sdu: UObject, backup: bool = True) -> bool:
    """Make a balance always give a Backpack SDU. Returns True if it changed it."""
    if _is_patched(bal, sdu):
        return False

    path = bal._path_name()  # noqa: SLF001

    # This is a freshly (re)loaded, unpatched object: remember its original values.
    if backup:
        try:
            _originals[path] = [_copy_struct(m) for m in bal.Manufacturers]
        except Exception as ex:  # noqa: BLE001
            logging.warning(f"[SDU Guaranteed] Couldn't back up {path}: {ex}")

    # Keep the balance's own manufacturer if it has one (Dahl base, Hyperion DLC4...).
    manufacturer = None
    try:
        if len(bal.Manufacturers) > 0:
            manufacturer = bal.Manufacturers[0].Manufacturer
    except Exception:  # noqa: BLE001
        pass
    if manufacturer is None:
        manufacturer = _find("ManufacturerDefinition", FALLBACK_MANUFACTURER)

    bal.Manufacturers = [
        unrealsdk.make_struct(
            "InventoryManufacturerBalanceData",
            Manufacturer=manufacturer,
            Grades=[
                unrealsdk.make_struct(
                    "InventoryGameStageGradeWeightData",
                    GradeModifiers=unrealsdk.make_struct(
                        "InventoryGradeModifierData",
                        ExpLevel=1,
                        CustomInventoryDefinition=sdu,
                    ),
                ),
            ],
        ),
    ]

    grade = bal.Manufacturers[0].Grades[0]
    grade.GameStageRequirement.MinGameStage = MIN_STAGE
    grade.GameStageRequirement.MaxGameStage = MAX_STAGE
    grade.MinSpawnProbabilityModifier.BaseValueConstant = 1
    grade.MinSpawnProbabilityModifier.BaseValueScaleConstant = 1
    grade.MaxSpawnProbabilityModifier.BaseValueConstant = 1
    grade.MaxSpawnProbabilityModifier.BaseValueScaleConstant = 1
    return True


def _guaranteed_copy(sdu: UObject) -> UObject | None:
    """
    The guaranteed copy of the shared base game balance, making it if it doesn't
    exist (yet, or any more). The original is never changed.
    """
    global _copy_path

    if _copy_path is not None:
        existing = _find(BALANCE_CLASS, _copy_path, load=False)
        if existing is not None:
            _patch_one(existing, sdu, backup=False)
            return existing

    base = _find(BALANCE_CLASS, BASE_BALANCE)
    if base is None:
        logging.warning(f"[SDU Guaranteed] Couldn't find {BASE_BALANCE}")
        return None
    # The game crashes if an object is made without an outer, so put the copy next to
    # the original (gd_itemgrades.StorageDeckUpgrades), or in the transient package.
    outer = None
    try:
        outer = base.Outer
    except Exception:  # noqa: BLE001
        pass
    if outer is None:
        outer = _find("Package", "Transient", load=False)
    if outer is None:
        logging.warning("[SDU Guaranteed] No outer for the guaranteed SDU reward; not made.")
        return None

    logging.dev_warning(f"[SDU Guaranteed] Making guaranteed copy in {outer._path_name()}")  # noqa: SLF001
    try:
        copy = unrealsdk.construct_object(
            base.Class,
            outer,
            GUARANTEED_COPY_NAME,
            0,
            base,
        )
    except Exception as ex:  # noqa: BLE001
        logging.warning(f"[SDU Guaranteed] Couldn't make the guaranteed SDU reward: {ex}")
        return None

    _patch_one(copy, sdu, backup=False)
    _copy_path = copy._path_name()  # noqa: SLF001
    logging.dev_warning(f"[SDU Guaranteed] Made {_copy_path}")
    return copy


# --------------------------------------------------------------------------- #
# Missions
# --------------------------------------------------------------------------- #


def _get_rewards(mission: UObject) -> list[UObject | None]:
    return list(mission.ItemRewards)


def _set_rewards(mission: UObject, rewards: list[UObject | None]) -> None:
    try:
        mission.ItemRewards = rewards
    except Exception:  # noqa: BLE001 - fall back to setting entries one by one
        arr = mission.ItemRewards
        for i, value in enumerate(rewards):
            arr[i] = value


def _point_at(mission: UObject, target: UObject) -> bool:
    """Make a mission reward `target` in place of the base game SDU. True if changed."""
    path = mission._path_name()  # noqa: SLF001
    rewards = _get_rewards(mission)
    if not rewards:
        return False
    if rewards[0] is not None and rewards[0]._path_name() == target._path_name():  # noqa: SLF001
        return False
    if rewards[0] is None or rewards[0]._path_name() != BASE_BALANCE:  # noqa: SLF001
        # Not the reward we expect (another mod, or a game change): leave it alone.
        logging.warning(f"[SDU Guaranteed] {path} has an unexpected reward, not changed")
        return False

    _mission_originals[path] = rewards
    _set_rewards(mission, [target, *rewards[1:]])
    return True


def _unpoint(mission: UObject) -> bool:
    """Give a mission back its original reward. True if changed."""
    path = mission._path_name()  # noqa: SLF001
    original = _mission_originals.get(path)
    if original is None:
        return False
    rewards = _get_rewards(mission)
    if rewards and rewards[0] is not None and rewards[0]._path_name() == BASE_BALANCE:  # noqa: SLF001
        return False  # already original (e.g. reloaded from disk)
    _set_rewards(mission, original)
    return True


def _wanted_missions(playthrough: int | None) -> tuple[list[str], list[str]]:
    """(missions to guarantee, missions to leave as normal) for this playthrough."""
    guarantee = list(ALWAYS_MISSIONS)
    normal: list[str] = []
    if playthrough == PLAYTHROUGH_1:
        guarantee += PT1_ONLY_MISSIONS
    else:
        # Playthrough 2, or not known yet: never guarantee more than normal.
        normal += PT1_ONLY_MISSIONS
    return guarantee, normal


# --------------------------------------------------------------------------- #
# Apply / restore
# --------------------------------------------------------------------------- #


def apply_patch() -> None:
    sdu = _find("ItemDefinition", SDU_ITEM)
    if sdu is None:
        logging.warning(f"[SDU Guaranteed] Couldn't find {SDU_ITEM}; nothing patched.")
        return

    for path in DLC_BALANCES:
        bal = _find(BALANCE_CLASS, path)
        if bal is None:
            continue
        try:
            if _patch_one(bal, sdu):
                logging.dev_warning(f"[SDU Guaranteed] Patched {path}")
        except Exception as ex:  # noqa: BLE001
            logging.warning(f"[SDU Guaranteed] Failed to patch {path}: {ex}")

    copy = _guaranteed_copy(sdu)
    if copy is None:
        return

    guarantee, normal = _wanted_missions(_playthrough())
    for path in guarantee:
        mission = _find(MISSION_CLASS, path, load=False)
        if mission is None:
            continue
        try:
            if _point_at(mission, copy):
                logging.dev_warning(f"[SDU Guaranteed] Guaranteed {path}")
        except Exception as ex:  # noqa: BLE001
            logging.warning(f"[SDU Guaranteed] Failed to change {path}: {ex}")
    for path in normal:
        mission = _find(MISSION_CLASS, path, load=False)
        if mission is None:
            continue
        try:
            if _unpoint(mission):
                logging.dev_warning(f"[SDU Guaranteed] Set {path} back to normal")
        except Exception as ex:  # noqa: BLE001
            logging.warning(f"[SDU Guaranteed] Failed to restore {path}: {ex}")


def restore_patch() -> None:
    for path, saved in _originals.items():
        bal = _find(BALANCE_CLASS, path, load=False)
        if bal is None:
            # Package already unloaded - it'll come back from disk unpatched.
            logging.dev_warning(f"[SDU Guaranteed] {path} isn't loaded, nothing to restore")
            continue
        try:
            bal.Manufacturers = saved
            logging.dev_warning(f"[SDU Guaranteed] Restored {path}")
        except Exception as ex:  # noqa: BLE001
            logging.warning(f"[SDU Guaranteed] Failed to restore {path}: {ex}")

    for path in _mission_originals:
        mission = _find(MISSION_CLASS, path, load=False)
        if mission is None:
            continue
        try:
            if _unpoint(mission):
                logging.dev_warning(f"[SDU Guaranteed] Restored {path}")
        except Exception as ex:  # noqa: BLE001
            logging.warning(f"[SDU Guaranteed] Failed to restore {path}: {ex}")


# --------------------------------------------------------------------------- #
# Hooks / lifecycle
# --------------------------------------------------------------------------- #


@hook("Engine.WorldInfo:PostBeginPlay", Type.POST)
def on_world_begin_play(
    _obj: UObject,
    _args: WrappedStruct,
    _ret: Any,
    _func: BoundFunction,
) -> None:
    # Packages are reloaded from disk on map changes, which undoes the changes, so
    # this checks every time. It's only direct lookups, and anything already done
    # is skipped.
    apply_patch()


@hook("WillowGame.WillowPlayerController:SetPlaythrough", Type.POST)
def on_set_playthrough(
    _obj: UObject,
    _args: WrappedStruct,
    _ret: Any,
    _func: BoundFunction,
) -> None:
    # Lockdown Palace depends on the playthrough, so re-check when it changes.
    apply_patch()


# While a save loads, GetCurrentPlaythrough() can briefly read the wrong value, so the
# map load checks above can be wrong for a moment. Check again right before a mission
# reward is given, when the playthrough is settled. (SetMissionStatus is not hooked:
# the game calls it for every mission whenever a save loads.)
_REWARD_HOOK_FUNCS: tuple[str, ...] = (
    "WillowGame.WillowPlayerController:GrantMissionRewards",
    "WillowGame.WillowPlayerController:ConditionalGrantRewardsAndCompleteMission",
    "WillowGame.MissionTracker:GrantMissionRewards",
)


def _make_reward_hook(func_name: str) -> Any:
    # A separate function per hook, so each one is registered on its own.
    short_name = func_name.rsplit(":", 1)[-1]

    def _before_mission_change(
        _obj: UObject,
        _args: WrappedStruct,
        _ret: Any,
        _func: BoundFunction,
    ) -> None:
        apply_patch()

    _before_mission_change.__name__ = f"before_{short_name}"
    _before_mission_change.__qualname__ = f"before_{short_name}"
    return hook(func_name, Type.PRE)(_before_mission_change)


_reward_hooks = [_make_reward_hook(name) for name in _REWARD_HOOK_FUNCS]


def on_enable() -> None:
    apply_patch()


def on_disable() -> None:
    restore_patch()


def _describe_mission(path: str, copy_path: str | None) -> str:
    mission = _find(MISSION_CLASS, path, load=False)
    if mission is None:
        return "not loaded"
    try:
        first = mission.ItemRewards[0]
    except Exception:  # noqa: BLE001
        return "unreadable"
    if first is None:
        return "no reward"
    first_path = first._path_name()  # noqa: SLF001
    if copy_path is not None and first_path == copy_path:
        return "guaranteed"
    if first_path == BASE_BALANCE:
        return "normal"
    return f"other reward ({first_path})"


@command("sdu_guaranteed_status", description="Show which SDU rewards are guaranteed.")
def sdu_status(_args: argparse.Namespace) -> None:
    sdu = _find("ItemDefinition", SDU_ITEM, load=False)
    playthrough = _playthrough()
    print(f"[SDU Guaranteed] GetCurrentPlaythrough() = {playthrough}")

    for path in DLC_BALANCES:
        bal = _find(BALANCE_CLASS, path, load=False)
        if bal is None:
            state = "not loaded"
        elif sdu is not None and _is_patched(bal, sdu):
            state = "patched"
        else:
            state = "NOT patched"
        print(f"[SDU Guaranteed] {path}: {state}")

    copy = _find(BALANCE_CLASS, _copy_path, load=False) if _copy_path else None
    if copy is None:
        print("[SDU Guaranteed] Guaranteed copy: not made")
    else:
        state = "patched" if sdu is not None and _is_patched(copy, sdu) else "NOT patched"
        print(f"[SDU Guaranteed] Guaranteed copy {_copy_path}: {state}")

    base = _find(BALANCE_CLASS, BASE_BALANCE, load=False)
    if base is not None and sdu is not None:
        state = "PATCHED (shouldn't be)" if _is_patched(base, sdu) else "unchanged"
        print(f"[SDU Guaranteed] {BASE_BALANCE}: {state}")

    for path in (*ALWAYS_MISSIONS, *PT1_ONLY_MISSIONS):
        print(f"[SDU Guaranteed] {path}: {_describe_mission(path, _copy_path)}")


# --------------------------------------------------------------------------- #

__version__: str
__version_info__: tuple[int, ...]

build_mod(
    hooks=[on_world_begin_play, on_set_playthrough, *_reward_hooks],
    commands=[sdu_status],
    on_enable=on_enable,
    on_disable=on_disable,
)
