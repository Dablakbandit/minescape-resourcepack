"""Fails the pack's build on an item model that draws a texture clients don't load, or that would break its
whole item from 26.1.

From 1.19.3 a client loads only the textures its atlases name: textures/block and textures/item of any
namespace, a few single ones of the game's own, and what an atlas file of the pack's (atlases/blocks.json)
adds. A model naming a picture anywhere else (ms:capes/attack, in textures/capes) draws as the magenta and
black missing texture, although the file is there. Worn armour and capes aren't models: their pictures are
in the armour sheets, which load from elsewhere, so a cape can look right worn and wrong as an item.

From 26.1 item models draw from their own texture atlas (textures/item/...), and a model must take all
its textures from one atlas. A texture that is missing (or a face naming a texture variable the model
never sets), or lives outside textures/item, comes from the
block atlas instead, so a model mixing it with item textures fails to bake - and takes every model of
its item definition down with it: one missing chicken texture turned every apple-headed mob into a
missing-texture square. Older clients show only that one texture missing.

    python .github/scripts/check_item_atlases.py [pack folder]

It reads the items as the folder has them: 1.21.4's item definitions (assets/<namespace>/items) after the
upgrade, and the item models' overrides (assets/minecraft/models/item) before it, in the repository and in
the packs for older clients. There the mixing isn't looked at, as the upgrade moves block textures to item/.
Each set of overlays in pack.mcmeta that holds models, textures or atlases is checked as its clients see it.

Models with only missing textures just lose those, and are listed as warnings. Vanilla parents and textures
are taken as present.
"""
import functools, glob, json, os, sys

ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", ".."))
# what the game's own atlases/blocks.json loads besides textures/block and textures/item
VANILLA_SOURCES = ("entity/conduit/", "entity/bell/bell_body", "entity/decorated_pot/decorated_pot_side", "entity/enchanting_table_book")


def split(ref):
    namespace, _, path = ref.partition(":") if ":" in ref else ("minecraft", "", ref)
    return namespace, path


@functools.lru_cache(maxsize=None)
def held(path, layer):
    file = os.path.join(ROOT, layer, "assets", *path.split("/"))
    return file if os.path.isfile(file) else None


def find(path, layers):
    """The file a client with these overlays (the last one first) reads, or None."""
    return next((file for layer in reversed(layers) if (file := held(path, layer))), None)


@functools.lru_cache(maxsize=None)
def read(file):
    with open(file, encoding="utf-8-sig") as f:
        return json.load(f)


def model(ref, layers):
    namespace, path = split(ref)
    file = find("%s/models/%s.json" % (namespace, path), layers)
    return read(file) if file else None


def layer_sets():
    """Every different set of folders a client can read models from: the base and the overlays of its format."""
    file = os.path.join(ROOT, "pack.mcmeta")
    entries = (read(file).get("overlays") or {}).get("entries", []) if os.path.exists(file) else []
    overlays = []
    for entry in entries:
        files = [f for kind in ("models", "items", "atlases", "textures/item", "textures/block")
                 for f in glob.glob(os.path.join(ROOT, entry["directory"], "assets", "*", *kind.split("/")))]
        if files:
            formats = entry["formats"]
            if isinstance(formats, dict):
                formats = (formats["min_inclusive"], formats["max_inclusive"])
            elif isinstance(formats, int):
                formats = (formats, formats)
            overlays.append((entry["directory"], formats[0], formats[1]))
    sets = {("",): None}
    for start in sorted({low for _, low, _ in overlays} | {high + 1 for _, _, high in overlays}):
        active = [name for name, low, high in overlays if low <= start <= high]
        sets.setdefault(("",) + tuple(active), start)
    return sets


def sources(layers):
    """What the pack's own atlases/blocks.json adds, as (namespace or None, start of the path)."""
    out = []
    for layer in layers:
        file = os.path.join(ROOT, layer, "assets", "minecraft", "atlases", "blocks.json")
        for source in read(file).get("sources", []) if os.path.exists(file) else []:
            kind = source.get("type", "").split(":")[-1]
            if kind == "directory":
                out.append((None, source["source"].rstrip("/") + "/"))
            elif kind == "single":
                out.append(split(source["resource"]))
    return out


def loaded(namespace, path, added):
    """Whether clients from 1.19.3 put this texture in an atlas that models draw from."""
    if path.startswith(("item/", "block/")):
        return True
    if namespace == "minecraft" and path.startswith(VANILLA_SOURCES):
        return True
    return any((space is None and path.startswith(at)) or (space == namespace and path == at) for space, at in added)


def textures(ref, layers, depth=0):
    """The model's texture variables with its parents', or None if it isn't in the pack."""
    data = model(ref, layers)
    if data is None or depth > 20:
        return None
    out = {}
    if data.get("parent"):
        out.update(textures(data["parent"], layers, depth + 1) or {})
    out.update(data.get("textures") or {})
    return out


def faces(ref, layers, depth=0):
    """What each face of the model's elements draws (its own elements, or its nearest parent's)."""
    data = model(ref, layers)
    if data is None or depth > 20:
        return []
    if "elements" in data:
        return [face["texture"] for element in data["elements"] for face in (element.get("faces") or {}).values() if "texture" in face]
    return faces(data["parent"], layers, depth + 1) if data.get("parent") else []


def resolve(value, variables):
    for _ in range(10):
        if not value.startswith("#"):
            return value
        value = variables.get(value[1:], value)
    return None


def models_in(node):
    if isinstance(node, dict):
        if node.get("type") in ("model", "minecraft:model") and isinstance(node.get("model"), str):
            yield node["model"]
        for value in node.values():
            yield from models_in(value)
    elif isinstance(node, list):
        for value in node:
            yield from models_in(value)


def items_in(layers):
    """(item, models it draws) for every item, and whether they are item definitions."""
    def files(folder):
        found = {}
        for layer in layers:
            for file in glob.glob(os.path.join(ROOT, layer, "assets", *folder, "*.json")):
                found[os.path.basename(file)[:-5]] = file
        return sorted(found.items())
    definitions = files(("*", "items"))
    if definitions:
        return [(name, sorted(set(models_in(read(file))))) for name, file in definitions], True
    return [(name, sorted({"item/" + name} | {o["model"] for o in read(file).get("overrides", []) if "model" in o}))
            for name, file in files(("minecraft", "models", "item"))], False


def main():
    fatal, lost, warned, checked = {}, {}, {}, set()
    for layers, start in layer_sets().items():
        items, definitions = items_in(layers)
        added, where = sources(layers), "" if start is None else " (pack format %d)" % start
        seen = set()
        for name, refs in items:
            for ref in refs:
                if ref in seen:
                    continue
                seen.add(ref)
                variables = textures(ref, layers)
                if variables is None:
                    continue
                in_items, other, unloaded = [], [], []
                for value in variables.values():
                    texture = resolve(value, variables)
                    if texture is None or texture == "missingno":
                        continue
                    namespace, path = split(texture)
                    exists = find("%s/textures/%s.png" % (namespace, path), layers) is not None
                    # a vanilla texture the pack doesn't override; vanilla has no custom/ folders
                    vanilla = namespace == "minecraft" and not exists and "custom/" not in path
                    if (exists or vanilla) and not loaded(namespace, path, added):
                        unloaded.append(texture)
                    if path.startswith("item/") and (exists or vanilla):
                        in_items.append(texture)
                    elif not (vanilla and not path.startswith("item/")):
                        other.append(texture + ("" if exists else " (missing)"))
                # a face naming a variable the model never sets draws the missing texture, from the block atlas
                for value in faces(ref, layers):
                    if resolve(value, variables) is None:
                        other.append(value + " (missing)")
                if unloaded:
                    lost.setdefault((name, ref, tuple(sorted(set(unloaded)))), where)
                if definitions and in_items and other:
                    fatal.setdefault((name, ref, tuple(sorted(set(other)))), where)
                elif any(o.endswith("(missing)") for o in other):
                    warned.setdefault((name, ref, tuple(sorted(o for o in set(other) if o.endswith("(missing)")))), where)
        checked |= seen
    for (item, ref, other), where in warned.items():
        print("warning: %s: %s draws %s%s" % (item, ref, ", ".join(other), where))
    for (item, ref, other), where in lost.items():
        print("ERROR: %s: %s draws %s, which clients from 1.19.3 don't load: an item's textures go in textures/item%s" % (item, ref, ", ".join(other), where))
    for (item, ref, other), where in fatal.items():
        print("ERROR: %s: %s mixes item textures with %s - from 26.1 the whole %s item fails%s" % (item, ref, ", ".join(other), item, where))
    print("%d models checked, %d that draw a texture clients don't load, %d that break their item from 26.1, %d with textures missing"
          % (len(checked), len(lost), len(fatal), len(warned)))
    return 1 if fatal or lost else 0


if __name__ == "__main__":
    sys.exit(main())
