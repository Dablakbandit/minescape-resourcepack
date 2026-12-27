# MineScape armour: how to edit and add armour

Every MineScape body armour piece (platebodies, robes, dragonhide, plateskirts, boots and so on) is
defined in this folder. You edit Blockbench models and a small JSON file; the pack's build does the
rest: it paints each item in its colour onto the armour players wear, and makes its inventory icon (with
stack counts and the selection frame) to match.

You never touch the generated textures. Everything you need is in `armour/`:

```
armour/
  chest.json        every chestplate item: its look, colour, icon and shape
  legs.json         every leggings item
  boots.json        every boots item
  gloves.json       every gloves item, drawn on the chestplate's arms (4a)
  amulets.json      every amulet, drawn on the leggings' body over any chestplate (4a)
  capes.json        every cape, carried on the boots, hung on the back (4b)
  models/           the looks: one Blockbench model each, models/<piece>/<number>_<name>.bbmodel
  plain/            the plain looks (chest.png, legs.png, boots.png): leather the plugin doesn't define
  unused/           old looks no item wears, kept to build a model from
  layer_1_overlay.png, layer_2_overlay.png    shared overlays (rarely changed)
```

---

## 1. Looks: the models

A look is what a piece looks like worn, drawn in grey so one look can be used in many colours (the
same platebody in bronze, iron, rune...). Each look is a Blockbench model, `armour/models/<piece>/<look>.bbmodel`
(see [models/README.md](models/README.md)), and the model carries the flat look as its texture
`<look>.png`: the armour drawn on Minecraft's own boxes, which the build bakes into the armour sheets and
which players see wherever the model itself can't be drawn. Edit that texture in Blockbench (or export
it, paint it, and load it back); the model's other texture, `<look>_details.png`, is its extra parts.

The flat texture:

- **Size:** 256 x 128, Minecraft's armour layout (64 x 32) at 4 texels per pixel. Start from
  `plain/<piece>.png` or from a similar look.
- **Only your piece's part of the texture is used**; anything painted elsewhere is ignored:

  ![Which part of the 256 x 128 texture each piece uses](readme/layout.png)

  | Folder   | Area used (in the 256 x 128 file)                  | What it covers            |
  |----------|-----------------------------------------------------|---------------------------|
  | `chest/` | x 64-224, y 64-128                                  | body and both arms        |
  | `legs/`  | x 0-160, y 64-128                                   | both legs and the waist   |
  | `boots/` | x 0-64, y 64-128                                    | the bottom of the legs    |

- **Colours:**

  | You paint                                    | In game it is                                  |
  |----------------------------------------------|------------------------------------------------|
  | an exact grey (R = G = B), fully opaque       | dyed in the item's colour (darker grey, darker) |
  | any other colour                              | that colour, as painted (gold trims, gems...)   |
  | an exact grey with alpha 253                  | a light shade of the item's colour (trims)      |
  | anything with alpha 254                       | exactly as painted, even a grey                 |
  | alpha under 128                               | nothing (see-through)                           |

  Watch the greys: 120,120,121 is *not* a grey, so it keeps its own colour instead of being dyed.

  One file, every colour. Above, the gold trim keeps its own colour; below, the trim is a grey with
  alpha 253, a light shade of each colour:

  ![Two platebody looks and the same looks baked in bronze, iron, mithril and rune](readme/colours.png)

- **Name:** the model is `<number>_<name>.bbmodel`, the number unique within its folder (use the next
  free one), the name anything readable: `76_dragon_platebody.bbmodel`, its flat texture
  `76_dragon_platebody.png` inside it. Items point at a look by this name.

Editing a look changes every item that uses it, in every colour.

## 2. Items: chest.json, legs.json, boots.json

Each item is one line in its piece's file:

```json
{"custom_model_data": 10095, "name": "ahrims_robeskirt", "look": "54_ahrims_robeskirt",
 "colour": "#3e3a3e", "icon": "ms:leggings/leather_plateskirt", "shape": "robe"}
```

| Field               | What it is                                                                                   |
|---------------------|----------------------------------------------------------------------------------------------|
| `custom_model_data` | The item's number: 10000 + 1 to 511, unique within the file. The server uses the same number. |
| `name`              | A label for people (the item's name in the plugin). Not used by the game.                     |
| `look`              | The look's model in `models/<piece>/`, without `.bbmodel`; or `plain`.                        |
| `textures`          | Optional: images of the item's own in place of its model's textures, `{"<texture in the model>": "<image from models/<piece>/>"}` (see [models/README.md](models/README.md)). |
| `colour`            | `#rrggbb`: the dye for the look's greys and for the icon.                                     |
| `icon`              | The inventory icon's item model (see 3).                                                      |
| `icon_colour`       | Optional `#rrggbb`: paints the icon in place of `colour`. `#ffffff` keeps a full-colour icon as painted while the look is still dyed. |
| `shape`             | How it sits on the body (legs and chest only, see below). Leave it out for `legs` / `none`.   |

Shapes:

- **legs.json:** `legs` (ordinary leggings), `skirt` (a plateskirt to below the knee, legs hidden),
  `robe` (to the ankle), `skirt_over_legs` (a skirt over visible legs, like Karil's or Guthan's).
- **chest.json:** `none`, `fauld` (plate below the waist, Dharok's), `jerkin`, `tunic` (to the thigh).

![Armour stands wearing each shape](readme/shapes.png)

## 3. Icons

`icon` is the model the inventory icon is built from, usually a leather piece's model in
`assets/ms/models/` such as `ms:leggings/leather_plateskirt`. Its first layer (`layer0`, the grey
leather shape) is painted in the item's `colour`; any other layer (trims, overlays) keeps its own
colours. So a new icon is a grey base texture plus, if it needs one, a coloured overlay texture, in a
normal flat item model.

![An icon's grey layer0 and its trim layer, and the icon in four colours](readme/icons.png)

Several items can share one icon model, each in its own colour. An icon painted in full colour in
`layer0` (some boots are) is multiplied by the colour too: give such an item `#ffffff` to keep it as
painted.

## 4. Adding a new armour item

1. **Look:** reuse an existing look, or add `armour/models/<piece>/<next number>_<name>.bbmodel`
   (section 1): copy a similar look's model and change its textures and cubes.
2. **Icon:** reuse an icon model, or add a texture and a flat item model in `assets/ms/models/`.
3. **Entry:** add a line to `armour/<piece>.json` with the **next free `custom_model_data`** in that
   file, the look, colour, icon and shape.
4. **Tell the developer** the item's name and number. They add it in the plugin with that number,
   for example `new NormalLeatherArmorItems(Material.LEATHER_LEGGINGS, 10116, ...)`; it shows nothing in
   game until they do.

Changing an existing item (colour, look, icon, shape) needs only the JSON line; no developer, and
existing items in players' banks change with it.

`bare_arms` (chest 10094), `bare_legs` (legs 10115) and `bare_feet` (boots 10048) are not items: their
looks draw nothing, and the plugin sends them in place of armour that isn't worn, to carry gloves, an
amulet or a cape. Leave them be.

## 4a. Gloves and amulets

Gloves and amulets are ordinary items with their own numbers (1 to 4095, not 10000 +), worn in the
hands and neck slots. Minecraft has no such slots to draw, so they're drawn on the armour worn with
them: **gloves on the chestplate's arms, an amulet on the leggings' body**, over any chestplate. With no
chestplate or leggings worn, the plugin sends the bare ones (`bare_arms`, `bare_legs`) to carry them.

![Gloves and amulets worn over different armour, and the inventory's preview](readme/worn.png)

### The lists: gloves.json, amulets.json

One line an item, keyed by the item's own number:

```json
{"custom_model_data": 3814, "name": "graceful_gloves", "look": "gloves", "colour": "#6b7d5c"}
{"custom_model_data": 1046, "name": "dragonstone_amulet", "look": "16_gold_amulet_gem", "colour": "#823abe"}
```

| Field               | What it is                                                                          |
|---------------------|-------------------------------------------------------------------------------------|
| `custom_model_data` | The item's own number in the plugin (its `leather_horse_armor` model), 1 to 4095.    |
| `name`              | A label for people. Not used by the game.                                           |
| `look`              | The look's model, in `models/gloves/` or `models/amulets/`, without `.bbmodel`.      |
| `textures`          | Optional: images of the item's own in place of its model's textures (section 1's `textures`). |
| `colour`            | Optional `#rrggbb`: dyes the look's exact greys. Without it they stay grey.          |

Many items share a look, each in its own colour: the gloves share `gloves`, which the vambraces
and bracelets wear with their own flat looks in its `textures`. Amulets and necklaces that differ only in their gem share one look by their setting
(`16_gold_amulet_gem`, `40_silver_amulet_gem`, `27_gold_necklace_gem`, ...): its gold or silver is
painted as it is (alpha 254), its gem in exact greys, and each item's `colour` is its gem's, so the
sapphire, ruby, emerald and dragonstone amulets are one model. A new gem in an existing setting is
one line here. An item not listed draws nothing worn. New ones need nothing from the developer: the
plugin already sends every hands and neck item's number.

### What each texture covers

Both are 256 x 128 like any look, and only their own part is read:

![Which part of the 256 x 128 texture gloves and amulets use](readme/worn_layout.png)

| Folder             | Area used (in the 256 x 128 file) | What it covers                                        |
|--------------------|-----------------------------------|-------------------------------------------------------|
| `models/gloves/`   | x 160-224, y 64-128               | both arms (paint the hands and wrists, leave the rest clear) |
| `models/amulets/`  | x 80-112, y 80-128                | the body's front: the amulet's flat look              |

Colours follow the table in section 1: exact greys are dyed in the item's `colour`, alpha 254 keeps
its own colour (gold, gems), alpha under 128 draws nothing.

### Gloves

A glove look is flat: its texture `<look>.png`, painted on the arms. Open the model in Blockbench: the
`gloves` folder's `look right_arm` and `look left_arm` boxes show the texture on the reference player's
arms, so you can paint where the hands are. Paint it in Blockbench's Paint mode, or export the texture,
paint it elsewhere and load it back into the same texture, then save the project: the build reads the
texture stored inside the `.bbmodel`. Gloves draw over the chestplate's arms, its models too.
Blockbench shows the greys undyed: each item's `colour` dyes them in game.

![gloves.bbmodel in Blockbench: the look boxes on the reference player's arms, the outliner and the textures](readme/gloves_blockbench.png)

### Amulets

An amulet look is a 3D model with a flat look for where the model can't be drawn.

- **The model:** its cubes go in the `amulet` folder's `body` group (pivot `0 24 0`, the neck), at most
  32 of them, each within 32 pixels of the pivot. **Build it on the bare body**, as it hangs on the
  player: the body's front is Blockbench z -2, the pendant about z -2.6, the chain round the neck. A
  part behind the neck is fine: the head and body hide it. The game sets everything in front of the
  body 1.5 pixels further out, so the amulet lies on any chestplate from every side; don't add that
  yourself.

  ![16_gold_amulet_gem.bbmodel in Blockbench, on the reference player and from the side](readme/amulet_model.png)

- **Its colours:** the cubes' faces use `<look>_details.png`: alpha 254 for its own colours (most
  amulets), or exact greys to dye with the item's `colour`.
- **Its flat look, `<look>.png`:** the body's front (x 80-112, y 80-128), made from the model. It is
  what's in front of the body seen from the front, so the chain behind the neck isn't painted over the
  chest. Players see it in the inventory's preview, and wherever the model can't be drawn. **After
  changing the cubes or their colours, draw it again:**

  ```
  python .github/scripts/amulet_flat.py 16_gold_amulet_gem
  ```

  It writes the new image into the `.bbmodel` (reopen the model in Blockbench to see it). The build
  warns, naming them, about any amulet whose flat look doesn't match its model; `amulet_flat.py
  --check` lists them, and with no names it draws every one again.

  ![The model alone in Blockbench from the front, the strap behind the neck showing, and its flat look without it](readme/amulet_flat.png)

- **An amulet with no cubes** is drawn flat everywhere: paint its `<look>.png` by hand, as for gloves.

Where it shows: the model in the world on every version (with the Stitch mod under shader packs),
over any chestplate, hidden from behind by the body and never in first person; the flat look in the
inventory's preview, where it's drawn over the chestplate too.

### Adding gloves or an amulet

1. **Look:** reuse one, or copy a similar look's `.bbmodel` in `models/gloves/` or `models/amulets/`
   to `<next number>_<name>.bbmodel`, and rename its two textures to match (`<look>.png`,
   `<look>_details.png`). A new glove look, or a new setting for the gem amulet or necklace, is its own images on that model
   instead, in its `textures` ([models/README.md](models/README.md)).
2. **Edit it** in Blockbench: gloves, paint `<look>.png`; an amulet, its cubes and
   `<look>_details.png`, then `python .github/scripts/amulet_flat.py <look>`.
3. **Entry:** a line in `gloves.json` or `amulets.json` with the item's own number from the plugin.
4. **Check it** (section 5).

## 4b. Capes

Capes are worn in the cape slot and carried in the worn boots' dye, as gloves are in the chestplate's;
with no boots worn, the plugin sends `bare_feet` boots to carry it. They're drawn on the back
over any armour, hidden in first person, and move as you walk.

### The list: capes.json

One line a cape, keyed by the item's own number, as for gloves and amulets:

```json
{"custom_model_data": 2874, "name": "firecape", "look": "3_firecape"}
```

The same fields as `gloves.json` (`colour` is optional and dyes exact greys). Many items can share a
look.

### The model

Each look is `armour/models/capes/<number>_<name>.bbmodel`, made cube for cube from the cape's item
model (`ms:capes/...`) and placed where that model used to hang. The skill capes all wear
`skill_cape.bbmodel`, each with its own `skill_cape/<look>_details.png` in its `textures`; likewise the
basic capes wear `basic_cape`, the wings `wings`, the jester capes `jester_cape` and the team capes one
model a pattern (`team_cape_circle`, `team_cape_x`, ...)
([models/README.md](models/README.md)). Open it in Blockbench: the outliner
has a **`cape`** folder with up to three groups, and the locked **player (reference)** to build round.

| Group | Its pivot | In game |
|---|---|---|
| `shoulders` | `0 24 0` | fixed to the body: the yoke and top of a cape, a bag, a pack |
| `swing` | the hinge, where it meets the shoulders | turns back about the hinge, about 4° standing and up to about 43° at full stride, back to rest as the legs cross (and sitting) but kept out between steps by a walking or sprinting player, and sways a few degrees side to side with each step, with a faint breeze standing still |
| `flap` | on the spine, at the wings' root | wings: each side turns back about the upright through the pivot, the sides opposite, about 14° standing and up to about 32° walking, about once every 1.6 s. Never forward into the body |

![Capes in Blockbench: the fire cape, the cooking cape (t) and wings](readme/capes_blockbench.png)

- **Build it on the back**, as it hangs: everything at Blockbench z 3.3 or more (a chestplate's back
  is z 3, its models a little further), from the shoulders (y about 25.5) down to the back of the
  knee (y about 6). Wings and packs can stand further out.
- **Pivots matter:** move a group's pivot and you move what it turns about. A `swing` pivot should sit
  on the cloth's top edge, on the side next to the body: cloth above it turns into the back as the rest
  swings out. A `flap` pivot goes on the spine (x 0), at the height the wings join the back.
- **All of the cloth in `swing`:** a piece of a flat cape's pattern left in `shoulders` stays on the back,
  a hole in the cloth, when the rest swings. `shoulders` is for what doesn't hang: a yoke, a clasp, pads.
- **Textures:** `<look>_details.png` holds the faces' texels, in their own colours (alpha 254), or
  exact greys to dye with the item's `colour`. An animated texture, Blockbench's (its frames one under
  another, with its frame time and interpolation), animates in game too: the fire cape's lava is
  `3_firecape_animated.png`. `<look>.png` is left clear; a cape has no flat look.
- **Limits:** up to 200 cubes in all, any angle. Cubes as thin as a hundredth of a pixel are fine
  (a skill cape's emblem sits that far over its backing).
- **Where it shows:** wherever the tracer runs, on every release, and with the Stitch mod under shader
  packs. Not in the inventory's preview, and not for OptiFine without Stitch.

How far each part moves is a constant in `.github/scripts/armour_stitch.py`: `CAPE_REST`,
`CAPE_SWING`, `CAPE_SWING_MOST`, `CAPE_SPRINT_DIP`, `CAPE_SWAY` and `CAPE_BREEZE` for swinging, `CAPE_FLAP`, `CAPE_FLAP_WALK` and
`CAPE_FLAP_SECONDS` for flapping.

### Adding a cape

1. **Look:** reuse one, or copy a similar cape's `.bbmodel` to `<next number>_<name>.bbmodel` and
   rename its textures to match (`<look>.png`, `<look>_details.png`, and `<look>_animated.png` if it
   has one). A new skill cape is an image in `models/capes/skill_cape/` and a line wearing
   `skill_cape` with it in its `textures`.
2. **Edit it** in Blockbench: its cubes in `shoulders`, `swing` or `flap`, each group's pivot where
   that part turns.
3. **Entry:** a line in `capes.json` with the item's own number from the plugin.
4. **Check it** (section 5): walk, and turn round it.

## 4c. Poses: poses.json

A posed NPC (sitting, kneeling, on a chair) is a player NPC riding an invisible armour stand (the plugin's
sitting trait) whose skin carries a pose's id in its top-left corner: pixel (0,0) is 80, 79, 83 and pixel (1,0)
is 2 (the marker's version), the kind (0 wide arms, 1 slim) and the pose's id, all opaque. Any other skin draws
as Minecraft draws it. Its worn armour carries the same id in its dye (`poses.py`'s `dye()`, layout 3: the item's
tile, 0 to 255, and what it carries by its place in the gloves', amulets' or capes' list, 255 for none). A posed
NPC always wears all three leather pieces (a bare tile, chest 94, legs 115, boots 48, where it wears none): the
gloves ride on the chestplate, the amulet on the leggings, the cape on the boots.

Its armour is drawn posed by a second stitch, `armour_posed` (`poses.py` writes it, `armour_stitch.py` puts it
beside the armour stitch): one side face of each piece's part becomes a card, and the card traces that part's
armour (its model, or a flat look on the box, the gloves on the forearms, the amulet on the chest) through both
halves of a bent limb, as the skin is traced. A cape hangs from the shoulders as a standing wearer's does and stops
at the ground. A chestplate's model is cut off at the waist (so a fauld doesn't cut into seated thighs), and flat
looks are drawn without their skirt flare or longer torso. A model's faces are drawn (in depth) 0.3 pixels further
out than modelled: many looks lie closer to the body than the skin's outer layer (0.25 out), which would otherwise
show through them wherever it is opaque, a coloured sleeve over a platebody's arm. Wherever the skin isn't traced (a shader pack, an
inventory's preview, a device without quad corners, a pose this pack doesn't define) the pieces draw as ordinary
worn armour, sitting as Minecraft sits a rider.

Its head item (a hood, hat or helm: any item in `run/helmet.txt` with a model of its own elements) can't be traced
like armour, so Minecraft draws it posed itself: a second invisible armour stand, a marker at the NPC's location and
yaw, wears a copy of the item whose head display puts it where the pose puts the head, turned with it
(`.github/scripts/posed_heads.py`). The NPC wears another copy, every face tinted so the dye reaches it. Both are dyed
with what they are and the pose (white but for a few low bits); where the skin is traced the item shader shows the
stand's copy and hides the NPC's, anywhere else the other way round, so the stand's copy's textures are dormant (all
but clear) for any renderer without the pack's shaders. An item that isn't in the list, or whose model is a flat
icon (bunny ears, a chicken head, a mime mask, the real Robin hood hat), sits where Minecraft puts a rider's head.

`poses.json` lists the poses. Each has an `id` (0 to 63: what the skin carries, so never renumber or reuse one;
add a new pose with a new id), a `name` and a `description`, and for any of the six parts (`head`, `body`,
`right_arm`, `left_arm`, `right_leg`, `left_leg`) a `rotation` in degrees (x, y, z, as Blockbench and Minecraft
turn a part: z, then y, then x; y runs down, the front is -z) and an `offset` in pixels from where the part
stands. Arms and legs bend at the elbow and knee: `bend` in degrees (knees positive, elbows negative, at most
140) and `twist`, which turns the limb about its own length first, and so the way its joint bends. A part left
out stands. Offsets are from a player standing on the NPC's block: a part 10 pixels down sits on the ground.

`chair` sits on a seat half a block high (a stair's step or a bottom slab) on the NPC's block, at its front edge:
Minecraft's legs are too short to rest level on a seat that high with the feet on the floor, so the thighs slope down
from the seat's edge (half a block up, 0.06 block in front of the NPC's position) to the knees, and the feet stand on
the NPC's block. Place a chair NPC 0.06 block behind the seat's front face, facing out over it.

The build puts the poses into the entity shaders of every release (`build_shaders.py`, which traces the posed
model in the fragment shader, and marks the shaders the armour may be posed in), into the `armour_posed` stitch
(`build_armour.py`), the head items' copies (`posed_heads.py`, which `count_icons.py` lists on leather horse armour),
and writes `run/poses.json` for the plugin (the poses' ids and names, the marker, the dye's layout, the order of the
gloves', amulets' and capes' lists, which a posed piece's dye counts by, and each head item's copies by its number). To stamp a
pose into a 64x64 skin, and to check everything offline:

```
python .github/scripts/poses.py --skin in.png out.png --pose seated [--kind wide|slim]
python .github/scripts/check_poses.py          the file, the marker, the dye, the skin's tracer and the posed
                                               armour's (every armour vertex, cards, rays), offline
```

The posed armour's GLSL is in `.github/scripts/glsl/armour_posed_*.glsl`; its tables come from `poses.py`.

## 5. Seeing it

Pushing to the pack's `master` builds and releases it; reload the resource pack in game.

To build the generated files locally (Python with Pillow and NumPy):

```
python .github/scripts/amulet_flat.py         the amulets' flat looks, from their models (4a)
python .github/scripts/build_armour.py        the worn armour
python .github/scripts/count_icons.py         the icons
python .github/scripts/count_icons.py --restore
```

The build stops with a message naming the item if something is wrong: a look or icon file that
doesn't exist (or a model without its flat texture), a colour that isn't `#rrggbb`, a number used twice or outside 10001-10511, a shape
that isn't one of the above.

## Do not edit

These are made by the build and overwritten every time:

- `assets/minecraft/textures/models/armor/leather_layer_1.png`, `leather_layer_2.png`
- `assets/minecraft/textures/entity/equipment/humanoid*/leather*.png`
- anything in `assets/ms/models/count/` and `assets/minecraft/textures/item/custom/count/`
- `assets/minecraft/optifine/cit/minescape/` and the `cit_*` folders: each item's look as its own
  texture for OptiFine, so players using shader packs see the right armour too
- `assets/minescape/stitches/`: the armour for the Stitch mod, which keeps the looks and shapes under
  Iris shader packs
- the `custom_model_data` overrides the build adds to `leather_chestplate.json`, `leather_leggings.json`
  and `leather_boots.json` (the committed files keep only their old ones; run `--restore` after a
  local build)
