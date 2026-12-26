"""
Map Stick Sensitivity - Borderlands GOTY / GOTY Enhanced (willow1-mod-manager)

Slows down the left stick while scrolling around the map, without touching anything else.

How it works
------------
The status menu only sends input to these two functions while its map page is open:

  * StatusMenuExGFxMovie:HandleMapInputAxis  -> analog sticks
  * StatusMenuExGFxMovie:HandleMapInputKey   -> buttons, including the stick's emulated directions

Both of them, as well as dragging with the mouse, then scroll the map using PanMap(X, Y). So we note
when the input being handled came from the left stick, and scale down only the PanMap calls it makes.
"""

from __future__ import annotations

from typing import Any

from unrealsdk import logging
from unrealsdk.hooks import Block, Type, prevent_hooking_direct_calls
from unrealsdk.unreal import BoundFunction, UObject, WrappedStruct

from mods_base import SliderOption, build_mod, hook

AXIS_FUNC = "WillowGame.StatusMenuExGFxMovie:HandleMapInputAxis"
KEY_FUNC = "WillowGame.StatusMenuExGFxMovie:HandleMapInputKey"
PAN_FUNC = "WillowGame.StatusMenuExGFxMovie:PanMap"

LEFT_STICK_KEYS = {
    "XboxTypeS_LeftX",
    "XboxTypeS_LeftY",
    # The game can also turn stick movement into these button presses
    "Gamepad_LeftStick_Up",
    "Gamepad_LeftStick_Down",
    "Gamepad_LeftStick_Left",
    "Gamepad_LeftStick_Right",
}

sensitivity_slider = SliderOption(
    "Left Stick Map Sensitivity",
    10,
    5,
    100,
    5,
    True,
    description=(
        "How fast the left stick scrolls the map, as a percentage of the normal speed."
        " 100 = vanilla."
    ),
)

_is_left_stick: bool = False


@hook(KEY_FUNC, Type.PRE)
@hook(AXIS_FUNC, Type.PRE)
def map_input_pre(_obj: UObject, args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    global _is_left_stick
    _is_left_stick = str(args.ukey) in LEFT_STICK_KEYS


@hook(KEY_FUNC, Type.POST_UNCONDITIONAL)
@hook(AXIS_FUNC, Type.POST_UNCONDITIONAL)
def map_input_post(_obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    global _is_left_stick
    _is_left_stick = False


@hook(PAN_FUNC, Type.PRE)
def pan_map(
    _obj: UObject,
    args: WrappedStruct,
    _ret: Any,
    func: BoundFunction,
) -> tuple[type[Block], bool] | None:
    if not _is_left_stick or sensitivity_slider.value >= 100:  # noqa: PLR2004
        return None

    scale = sensitivity_slider.value / 100
    with prevent_hooking_direct_calls():
        return Block, func(args.X * scale, args.Y * scale)


def on_disable() -> None:
    global _is_left_stick
    _is_left_stick = False


mod = build_mod(
    options=[sensitivity_slider],
    hooks=[map_input_pre, map_input_post, pan_map],
    on_disable=on_disable,
)

logging.info(f"{mod.name} {mod.version} loaded")
