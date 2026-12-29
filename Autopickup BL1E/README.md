# Autopickup BL1E

A **Borderlands GOTY / GOTY Enhanced** mod for the [willow1-mod-manager](https://github.com/bl-sdk/willow1-mod-manager) that automatically picks up ammo, money, health and quest collectibles, from the ground or straight out of chests and lockers.

This is a modified version of galqawala's [AutopickupBL1E](https://github.com/galqawala/AutopickupBL1E), fixing a bug where chests, lockers and characters could only show "Full".

## Features

### Pickups
- **Pickup Ammo**: ammo from the ground or a container (on by default).
- **Pickup Currency & Valuables**: money, Bobbleheads and Skag Pearls (on by default).
- **Pickup Health Vials**: Insta-Health Vials and Healing Kits (on by default).
- **Pickup Quest Collectibles**: mission tally pickups, such as Bottles of Booze (on by default). Unique quest items are never picked up automatically.

### How It Picks Things Up
- Loot from a chest, locker or enemy is collected as soon as it spawns, without having to walk into it.
- Anything you walk into, or aim at from normal pickup range, such as items on a ledge or altar, is collected too.
- Only pickups within normal pickup range are collected, so nothing is pulled in from across the map.
- Anything you can't carry, such as ammo you're full on, is left where it is and collected later, once you have room and walk into it or aim at it again.

## Changes From the Original
- **"Full" bug fixed**: when the mod collected something the instant you touched it, such as the cash from a strongbox, the game kept treating that already-collected pickup as the one you were touching. Every press of Use then tried to pick it up again and only showed "Full", so you couldn't open chests or lockers, or talk to characters, until you reloaded. This version clears it as soon as it's collected.

## Requirements

- Borderlands GOTY or Borderlands GOTY Enhanced
- [willow1-mod-manager](https://github.com/bl-sdk/willow1-mod-manager) (the Python SDK)

## Installation

1. Download [`AutopickupBL1E.sdkmod`](https://github.com/OngoGablogian/OngoBL1Mods/raw/refs/heads/main/Autopickup%20BL1E/AutopickupBL1E.sdkmod) from this repository.
2. If you have galqawala's original `AutopickupBL1E.sdkmod`, replace it. Both use the same name, so only keep one.
3. Copy it into your `sdk_mods` folder, inside your Borderlands install's `Binaries` folder.
4. Start the game and open **Mods** from the main menu.
5. Choose **Autopickup BL1E** and make sure it's enabled.

The game itself still picks up money and ammo you walk over, even with this mod off.

## Co-op
- Automatic pickup only works for the host. Clients pick things up by hand as normal.

## Credits
- **Miner Of Worlds (MOW531) and RedxYeti** for the original BL1 [Auto-Pickup SDK](https://github.com/MOW531/MOW531-BL1-SDK-Mods/tree/main/Autopickup%20SDK) (GPL-3.0 License).
- **galqawala** for [AutopickupBL1E](https://github.com/galqawala/AutopickupBL1E), the GOTY Enhanced rewrite this is based on (GPL-3.0 License). All features apart from the "Full" fix are their work.
