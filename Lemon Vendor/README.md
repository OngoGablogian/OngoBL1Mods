# Lemon Vendor

A **Borderlands GOTY Enhanced** mod for the [willow1-mod-manager](https://github.com/bl-sdk/willow1-mod-manager) that adds a vending machine menu with every weapon, shield, grenade mod and class mod listed on [Lootlemon](https://www.lootlemon.com/db/borderlands-1/weapons), all for free.

Based on [Vendor Edit](https://github.com/OngoGablogian/OngoBL1Mods/tree/main/Vendor%20Edit).

## Features

- Press the assigned hotkey while playing to open the vending machine menu from anywhere, except in a vehicle.
- Pick an item to add it to your backpack. It's free, and the menu stays open so you can keep selecting items.
- The items are from Lootlemon's item codes, so the cards show their actual stats. You can compare them with anything else in the same tab, or with what you have equipped or in your backpack.
- Switch tabs to change category: Assault Rifle, Eridian, Launcher, Repeater, Revolver, Shotgun, SMG, Sniper, Shields, Grenades and Class Mods.
- Items are listed alphabetically, and class mods by character.
- A random item from the tab is featured in the item of the day slot, with its name above it.
- Add your own items in a Custom tab, see below.
- Items use the level in Lootlemon's code. If you need to change the level or any other aspect of the item, you can use [Vendor Edit](https://github.com/OngoGablogian/OngoBL1Mods/tree/main/Vendor%20Edit) after adding it to your backpack.
- Every item code is included in the mod. It never uses the internet.
- Items from a DLC you don't have are left out.
- If the game would delete an item the next time you load your save, you're warned first.

## Controls
- **Open Lemon Vendor**: default F8. Close it with Esc, or B on a controller.

## Custom Items
Paste item codes into `LemonVendorCustom.txt`, in your `sdk_mods/settings` folder, to show them in a Custom tab after Class Mods. The mod creates this file for you.

- Use the same codes [Vendor Edit](https://github.com/OngoGablogian/OngoBL1Mods/tree/main/Vendor%20Edit) copies, for weapons, shields, grenade mods, class mods, elemental artifacts and Backpack SDUs. Leave a blank line between items.
- **Names**: you can put a name on the line above a code. Without one, the item's own name is used.
- Items are grouped by type (weapons, shields, grenade mods, class mods, artifacts, then upgrades), and listed in the same order as the file within each type. Lines starting with `#` are ignored.
- Changes show up the next time you open the Lemon Vendor, without restarting the game.
- If there's a problem with a code, you're told which line it's on.
- The tab only shows up once there's valid item in the file.

```
My Favorite Shield
dlc3_gd_customitems.Items.CustomItem_Shield_Atlas_Omega
gd_shields.A_Item.Item_Shield
dlc3_gd_item_UniqueParts.Shield.body4_Atlas_Omega
gd_shields.LeftSide.leftside4
gd_shields.RightSide.rightside4
gd_shields.ManufacturerMaterials.Material_Atlas_3
gd_manufacturers.Manufacturers.Atlas
gd_shields.Prefix.Prefix_Speed4_Alacritous
dlc3_gd_item_UniqueParts.Title.Title_U_Atlas_Omega
1
5
0
70
```

## Requirements

- Borderlands GOTY Enhanced
- [willow1-mod-manager](https://github.com/bl-sdk/willow1-mod-manager) (the Python SDK)

## Installation

1. Download [`LemonVendor.sdkmod`](https://github.com/OngoGablogian/OngoBL1Mods/raw/refs/heads/main/Lemon%20Vendor/LemonVendor.sdkmod) from this repository.
2. Copy it into your `sdk_mods` folder, inside your Borderlands install's `Binaries` folder.
3. Start the game and open **Mods** from the main menu.
4. Choose **Lemon Vendor** and make sure it's enabled.

## Updating the Item List
`Build Database.py` collects the item codes from Lootlemon and rebuilds `LemonVendor.sdkmod`. You only need it if Lootlemon adds or changes something. It needs Python 3.10 or later.

## Co-op
- Untested. Only the host can open the Lemon Vendor.

## Credits
- **[Lootlemon](https://www.lootlemon.com)** for the item list and item codes.
- **apple1417** for the original [Vendor Edit](https://github.com/apple1417/willow2-sdk-mods/tree/master/vendor_edit) (GPL-3.0 License).
- **Tisrok** for [Pandora's Workshop](https://github.com/OngoGablogian/OngoBL1Mods/tree/main/Pandora%27s%20Workshop), which the list of renamed parts is from (MIT License).
