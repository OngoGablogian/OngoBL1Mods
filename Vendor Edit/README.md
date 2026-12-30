# Vendor Edit

A **Borderlands GOTY Enhanced** mod for the [willow1-mod-manager](https://github.com/bl-sdk/willow1-mod-manager) that lets you edit your gear in game, using the vending machine menu.

This is a port of apple1417's Borderlands 2 mod [Vendor Edit](https://github.com/apple1417/willow2-sdk-mods/tree/master/vendor_edit).

## Features

### Editing
- Highlight a weapon, shield, grenade mod, class mod or elemental artifact in your inventory and press the edit key. The vending machine menu opens, showing your item with every part it can use.
- Switch tabs to change which part you're editing. The corner of the menu shows which tab you're on, and the text above your current item names the highlighted part.
- Pick an item to swap to that part. It's free, and the menu stays open so you can keep editing.
- Your real item isn't touched while you edit. When you leave the menu, it lists what you changed and asks what to do: apply it, save it as a copy, discard it, or keep editing.
- If the game would delete the edited item the next time you load your save, you're warned first.
- **Save as Copy** adds the edited version to your backpack as a new item and leaves your original alone. It needs a free backpack slot.
- Every part the tab can use is always listed in the same order, including the one you have now, which is marked *(Current)*. The part you started with is marked *(Original)*. This replaces the menu's normal sorting.
- Compare works as normal. Compare from your current item to see exactly what each part changes.
- Only parts the game itself allows on that item are offered.

### Tabs
- **Weapons**: Body, Grip, Magazine, Barrel, Sight, Stock, Action, Accessory, Material, Prefix and Title.
- **Gear**: Body, Left Side, Right Side, Material, Prefix and Title.
- **Artifacts**: Element (Corrosive, Explosive, Incendiary or Shock), Artifact Level (1 to 6) and Character (Brick, Lilith, Mordecai or Roland). The name updates to match the element.
- **Manufacturer**: parts the new manufacturer can't use are swapped for ones it can. Some uniques can only be from one manufacturer, so they don't have this tab.
- **Quality**: 0 to 5, the same number as in WillowTree. Your item's level stays the same. It doesn't seem to change any stats. A few items, like the Mug Shot, only have quality 0, so they don't have this tab.
- **Level**: the level needed to use the item. Pick your level, or 1, 5 or 10 levels up or down. If you raise equipped gear above your level, it moves to your backpack. An equipped weapon can show a lower level than the one you picked, since the game lowers it based on your weapon proficiency (by 1 for every 4 ranks).
- Parts and manufacturers the game would delete the item for are hidden, and so are tabs with nothing to choose from.
- When you exit the menu, you get a list of your changes to confirm. If it doesn't fit, scroll it with the right stick or the mouse wheel.

### Item Codes
- **Copy Code**: copies the highlighted item's code to your clipboard.
- **Paste Code**: creates a new item in your backpack from the code in your clipboard. It never changes an item you already have.
- Works with weapons, shields, grenade mods, class mods, elemental artifacts and Backpack SDUs. Backpack SDUs can only be copied and pasted, not edited.
- Uses the same codes as WillowTree and [Pandora's Workshop](https://github.com/OngoGablogian/OngoBL1Mods/tree/main/Pandora%27s%20Workshop), so you can share them between all three.
- If a code has parts the game doesn't list for that item, you're asked before it's created. You're also warned if the game would delete the item the next time you load your save.

### Names
- The prefix and title update to match the parts when you change a part or the manufacturer, like the game does. Unique names, and any you pick yourself, are kept.
- Changing the level or quality never changes the name.

### Legit Mode
**Legit Mode** only shows the parts, manufacturers and names the piece of gear you're editing can drop with naturally. It's on by default. Turn it off in the mod's options to pick anything in the game's part lists for it.
- **Parts**: the ones which can drop on it, at its level and from its manufacturer. Rare parts are included.
- **Manufacturer**: the ones which can drop it. Parts the new manufacturer can't drop with are swapped for ones it can.
- **Level and Quality**: not limited, you can still pick any of them. If you lower the level, the item keeps any parts which need a higher one.
- **Prefix and Title**: only shown if the game would pick a different one for its current parts.
- You can always go back to anything the item had when you started editing it, even if it can't drop.
- It checks each part on its own, so it can't tell you how likely a drop is. Item codes aren't affected.

## Controls
- **Edit Item**: default F9.
- **Edit Item (Controller)**: Left Stick Click, Left Trigger, Right Trigger or None (default Left Stick Click).
- **Copy Code**: default F10.
- **Paste Code**: default F11.
- **Reopen Inventory After Editing**: go back to your inventory when you close the menu (on by default).
- **Legit Mode**: only show parts, manufacturers and names the item can drop with naturally (on by default).

## Changes From the Original
- Part types are tabs in one menu, instead of a separate menu you pick from first.
- Changes are only applied once you confirm them.
- Item codes use the WillowTree format, instead of the original's own.

## Requirements

- Borderlands GOTY Enhanced
- [willow1-mod-manager](https://github.com/bl-sdk/willow1-mod-manager) (the Python SDK)

## Installation

1. Download [`VendorEdit.sdkmod`](https://github.com/OngoGablogian/OngoBL1Mods/raw/refs/heads/main/Vendor%20Edit/VendorEdit.sdkmod) from this repository.
2. Copy it into your `sdk_mods` folder, inside your Borderlands install's `Binaries` folder.
3. Start the game and open **Mods** from the main menu.
4. Choose **Vendor Edit** and make sure it's enabled.

## Co-op
- Untested. Only the host can edit items or paste codes.

## Credits
- **apple1417** for the original [Vendor Edit](https://github.com/apple1417/willow2-sdk-mods/tree/master/vendor_edit) (GPL-3.0 License).
- **Tisrok** for [Pandora's Workshop](https://github.com/OngoGablogian/OngoBL1Mods/tree/main/Pandora%27s%20Workshop), which the list of renamed parts is from (MIT License).
