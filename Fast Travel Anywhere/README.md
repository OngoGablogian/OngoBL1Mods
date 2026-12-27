# Fast Travel Anywhere

A **Borderlands GOTY / GOTY Enhanced** mod for the [willow1-mod-manager](https://github.com/bl-sdk/willow1-mod-manager) that adds a keybind to open the Fast Travel / Respec menu from anywhere, without walking to a New-U station. It also adds the DLC areas to the fast travel menu.

## Features

- **Open Fast Travel Menu/Respec keybind:** brings up the same New-U station screen you get at a fast travel point. From it you can:
  - fast travel to any location you've already unlocked
  - respec your skill points
- **DLC fast travel:** normally the fast travel menu only offers each DLC's hub (Jakobs Cove, The Underdome, T-Bone Junction and Tartarus Station). This mod adds one station per DLC area, listed under its DLC, with the area's own name, description and postcard:
  - **The Zombie Island of Dr. Ned:** Dead Haven, Hallow's End, The Lumber Yard, The Mill, Generally Hospital
  - **The Secret Armory of General Knoxx:** The Ridgeway, Sunken Sea, Lockdown Palace, The Crimson Tollway, Deep Fathoms, Moxxi's Red Light, Road's End, Crimson Armory, Circle of Duty, Crawmerax's Lair
  - **Claptrap's New Robot Revolution:** Hyperion Dump, Sanders Gorge, Dividing Faults, Scorched Snake Canyon, Wayward Pass, Arid Badlands (Claptrap)
- **"You are here" arrow:** the menu marks your current location, including when you open it with the keybind and in the added DLC areas.
- Pressing the key on the main menu or a loading screen does nothing.

## Your save is never changed

This mod never writes to your save. It only reads what the game has already loaded from it:

- The added stations exist only in game memory. Every time the game saves, the mod takes them out of the station list first and puts them back afterwards, so the saved list is exactly what the unmodded game would save.
- If you save while you're at one of the added stations, your saved location is the DLC's hub station, so the save loads normally without the mod.

You can remove the mod at any time and your saves will work in the unmodded game.

## Arid Badlands (Claptrap)

Fast travelling to Arid Badlands puts you at the Wayward Pass entrance, the same spot and the same way the game does when you walk in from Wayward Pass. The Claptrap boss fight is set up just as it would be from the entrance.

## Options

- **DLC Fast Travel** (on by default): turns the added DLC stations on or off.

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

- **Pyrex** for the original feature in [Bonk Utilities](https://github.com/PyrexBLJ/BL1-SDK-Mods/tree/main/BonkUtilities).
