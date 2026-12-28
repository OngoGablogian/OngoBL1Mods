# SDU Guaranteed

A **Borderlands GOTY / GOTY Enhanced** mod for the [willow1-mod-manager](https://github.com/bl-sdk/willow1-mod-manager) that makes Backpack SDU mission rewards guaranteed, without giving you any more SDUs than the unmodded game.

This is an updated version of Miner Of Worlds' (MOW531) [SDU Guaranteed](https://github.com/MOW531/MOW531-BL1-SDK-Mods/tree/main/SDU%20Guaranteed).

## Features

### Guaranteed Backpack SDUs
- Every Claptrap mission that can give a Backpack SDU in the unmodded game now always gives one, so you never have to redo a mission for it or get locked out of one.
- **Both playthroughs**: Safe House, The Lost Cave, New Haven, Tetanus Warren, Scrapyard, The Lumber Yard (The Zombie Island of Dr. Ned) and It's a Trap... Clap (Claptrap's New Robot Revolution).
- **Playthrough 1 only**: Krom's Canyon, Trash Coast, Old Haven, The Salt Flats, Crimson Fastness and Lockdown Palace (The Secret Armory of General Knoxx). On Playthrough 2 these keep their normal grenade mod reward, the same as the unmodded game. Lockdown Palace can always be done on Playthrough 1, so it can't be missed.
- Works at any level and with any amount of free backpack space.
- No options to configure. Enable the mod and it works.

### Status Command
- **`sdu_guaranteed_status`**: type this in the console to see the current playthrough, whether the DLC rewards are patched, and which Claptrap missions are guaranteed.

## Changes From the Original
- **Reliable patching**: the original only patched on every third world load event, so some map loads could miss the patch and leave the reward random. This version checks on every map load and skips anything already patched.
- **Works as soon as it's enabled**: the original waited for a map change. This version patches immediately when you enable it mid-game.
- **Clean disable**: the original left the rewards patched until the game reloaded them. This version saves the original values and restores them when you disable it.
- **No extra SDUs**: the original made every Claptrap give an SDU at any level, so on Playthrough 2 the five Claptraps that normally give a grenade mod gave SDUs too, about 15 more backpack slots than the game allows. This version only guarantees the missions that can give an SDU in the unmodded game.
- **Lockdown Palace covered**: it can give a grenade mod even on Playthrough 1, and is now guaranteed there.
- **Keeps each reward's own manufacturer**: the original made every Backpack SDU reward a Dahl item. This version keeps the manufacturer each one already had.
- **`sdu_guaranteed_status` console command** added for checking which rewards are guaranteed in-game.

## Requirements

- Borderlands GOTY or Borderlands GOTY Enhanced
- [willow1-mod-manager](https://github.com/bl-sdk/willow1-mod-manager) (the Python SDK)

## Installation

1. Download [`SDUGuaranteed.sdkmod`](https://github.com/OngoGablogian/OngoBL1Mods/raw/refs/heads/main/SDU%20Guaranteed/SDUGuaranteed.sdkmod) from this repository.
2. Copy it into your `sdk_mods` folder, inside your Borderlands install's `Binaries` folder.
3. Start the game and open **Mods** from the main menu.
4. Choose **SDU Guaranteed** and make sure it's enabled.

## Co-op
- Untested. Mission rewards are rolled by the host, so the host most likely needs the mod installed and enabled.

## Credits
- **Miner Of Worlds (MOW531)** for the original [SDU Guaranteed](https://github.com/MOW531/MOW531-BL1-SDK-Mods/tree/main/SDU%20Guaranteed) (GPL-3.0 License).
