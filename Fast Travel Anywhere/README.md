# Fast Travel Anywhere

A **Borderlands GOTY / GOTY Enhanced** mod for the [willow1-mod-manager](https://github.com/bl-sdk/willow1-mod-manager) that adds a keybind to open the Fast Travel / Respec menu from anywhere, without walking to a New-U station. It also adds the DLC areas to the fast travel menu.

## Features

- **Open Fast Travel Menu/Respec keybind:** brings up the same New-U station screen you get at a fast travel point. From it you can:
  - fast travel to any location you've already unlocked
  - respec your skill points
- **DLC fast travel:** normally the fast travel menu only offers each DLC's hub (Jakobs Cove, The Underdome, T-Bone Junction and Tartarus Station). This mod adds one station per DLC area, listed under its DLC, with the area's own name, description and postcard:
  - **The Zombie Island of Dr. Ned:** Dead Haven, Hallow's End, Hallow's End Town, The Lumber Yard, Lumber Yard Bridge, The Mill, Generally Hospital
  - **The Secret Armory of General Knoxx:** The Crimson Tollway, Deep Fathoms, Moxxi's Red Light, The Ridgeway, Ridgeway Midpoint, Sunken Sea, Lockdown Palace, Road's End, Crimson Armory, Crimson Armory (Vault), Circle of Duty, Crawmerax's Lair
  - **Claptrap's New Robot Revolution:** Tartarus Town, Hyperion Dump, Sanders Gorge, Dividing Faults, Scorched Snake Canyon, Wayward Pass, Arid Badlands (Claptrap)
- **Extra stations:** Hallow's End Town, Lumber Yard Bridge, Ridgeway Midpoint and Tartarus Town are second stops inside an area that already has one, taken from RedxYeti's DLC Fast Travel mod.
- **Crimson Armory (Vault):** takes you straight into the Armory's locked loot room. See [Crimson Armory (Vault)](#crimson-armory-vault) below.
- **"You are here" arrow:** the menu marks your current location, including when you open it with the keybind and in the added DLC areas.
- **DLC quest markers:** the menu's quest diamond shows the DLC area where your active mission actually is, instead of always showing the DLC's hub. It also keeps your active mission when the game swaps it for a finished DLC story mission. See [DLC Quest Markers](#dlc-quest-markers) below.
- Pressing the key on the main menu or a loading screen does nothing (no errors).

## Your save is never changed

This mod never adds anything to your save. It only reads what the game has already loaded from it:

- The added stations exist only in game memory. Every time the game saves, the mod takes them out of the station list first and puts them back afterwards, so the saved list is exactly what the unmodded game would save.
- If you save while you're at one of the added stations, your saved location is the DLC's hub station, so the save loads normally without the mod.
- No mission's progress or status is ever changed.

You can remove the mod at any time and your saves will work in the unmodded game.

The one thing the mod can set is **which mission is active**, and only to put back the mission you had already chosen. See [DLC Quest Markers](#dlc-quest-markers).

## DLC Quest Markers

This option is **on by default**. You can turn it off in the mod's options.

**What it does:**

- **Quest diamond:** for an active DLC mission, the fast travel menu's quest diamond goes on the area where the mission is. Once it's ready to turn in, the diamond moves to where you turn it in, the same as the Mission Log. Missions from the main game aren't changed. The mod only changes this in game memory, and only while the menu is open. It puts the game's own value back when the menu closes or you travel.
- **Keeps your active mission:** the first time you enter each DLC after loading a save, the game itself makes that DLC's story mission active (for example *Operation Trap Claptrap Trap, Phase Four: Reboot* or *Hitching A Ride*), even if you finished it long ago. This happens without the mod too, whether you arrive by fast travel, by walking in, or by loading a save that's inside the DLC. With this option on, the mod switches back to the mission you had selected.

**How it keeps your save safe:** your active mission is part of your save, so this is the one value the mod can change. It only ever sets it back to the mission you chose yourself, which is a normal, vanilla value, and only when all of these are true:

- the game switched your mission during your first arrival in that DLC since the save was loaded. Later trips are left alone, because the game doesn't switch then.
- the mission the game switched to is a finished story mission from the same DLC you just entered.
- the mission you had is still unfinished.
- you're playing single player or are the co-op host.

It uses the game's own step for selecting a mission, the same one the Mission Log uses. Nothing else in your save is touched: no mission is added, removed, started or finished, so nothing is locked out and 100% completion isn't affected. A save made with this option on loads exactly the same in the unmodded game.

With the option off, the quest diamond stays on the DLC's hub as in the unmodded game. If the game switches your active mission, you can pick yours again in the Mission Log.

## Where you arrive

- Most stations put you at the same spot, facing the same way, as in earlier versions.
- The four extra stations face the way RedxYeti's mod sets them.
- At The Ridgeway you're turned about 105° to the right, behind the loading screen.
- Tartarus Town's station is moved next to the town for the session. Like any station in that map, if you die there before using another one, you may respawn at it.

## Crimson Armory (Vault)

After you finish the Armory missions, the room with the Armory's best loot is locked. This station takes you inside it.

- It appears once **It's Like Christmas!** is done **in the playthrough you're playing**. Finishing it in the other playthrough doesn't count. That mission can be locked out by going into the room before it's done, so the station waits until it's finished.
- The Armory has only one New-U station, so you arrive there first. Behind the loading screen, the mod then moves you into the room, using the same move as Bonk Utilities' *Load Location*. Nothing in the map is changed.
- Reaching the Armory's New-U station doesn't unlock it, since both entries share that station.
- If you save inside the room, the save loads at T-Bone Junction, like the other added stations.

## Arid Badlands (Claptrap)

Fast travelling to Arid Badlands puts you at the Wayward Pass entrance, the same spot and the same way the game does when you walk in from Wayward Pass. The Claptrap boss fight is set up just as it would be from the entrance.

## Options

- **DLC Fast Travel** (on by default): turns the added DLC stations on or off.
- **DLC Quest Markers** (on by default): places the quest diamond on the DLC area where your active mission is, and switches your active mission back if the game changes it to a finished DLC story mission when you first enter that DLC. Needs DLC Fast Travel. See [DLC Quest Markers](#dlc-quest-markers).

## Troubleshooting

If you run into a problem and want to report it, you can turn on a debug log. With the game closed, open `sdk_mods/settings/FastTravelAnywhere.json` and set `"Debug Log": true`. The mod then writes `FastTravelAnywhere_Debug.txt` in the same folder. Set it back to `false` when you're done.

## Requirements

- Borderlands GOTY or Borderlands GOTY Enhanced
- [willow1-mod-manager](https://github.com/bl-sdk/willow1-mod-manager) (the Python SDK)
- The DLC you want to fast travel within

## Installation

1. Download [`FastTravelAnywhere.sdkmod`](https://github.com/OngoGablogian/OngoBL1Mods/raw/refs/heads/main/Fast%20Travel%20Anywhere/FastTravelAnywhere.sdkmod) from this repository.
2. Copy it into your `sdk_mods` folder, inside your Borderlands install's `Binaries` folder.
3. Start the game and open **Mods** from the main menu.
4. Choose **Fast Travel Anywhere** and make sure it's enabled.
5. Open **Keybinds** and assign a key to **Open Fast Travel Menu/Respec**. No key is bound by default.

## Usage

When you're in the game, press your bound key to open the Fast Travel / Respec menu. The added DLC areas also show up when you use a New-U station normally.

## Compatibility note

This keybind was taken from **Bonk Utilities**. If you also run Bonk Utilities, unbind its *Open Fast Travel Menu/Respec* key (or disable that mod) so the menu isn't opened twice by the same key.

## Credits

- **Pyrex** for the original feature in [Bonk Utilities](https://github.com/PyrexBLJ/BL1-SDK-Mods/tree/main/BonkUtilities), and its *Load Location* move used for the Vault station.
- **RedxYeti** for the extra station positions and facing from [DLC Fast Travel](https://github.com/RedxYeti/Yeti-BL1-SDK-Mods/tree/main/DLCFastTravelSDK).
