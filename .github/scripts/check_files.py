"""Checks the pack's files before they're merged: every .json, .bbmodel and .mcmeta file the repository
tracks reads as JSON, no text file holds a merge's conflict markers (a stash popped over changes, or a
merge, committed as it stood), and every model of the pack's own that an item, block or model names is there, as
is every texture of its own that a named model draws with (a file renamed without what names it). Prints a line a
problem and exits 1 if there are any."""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
JSON_LIKE = (".json", ".bbmodel", ".mcmeta")
# the files whose models are looked up: item definitions, block states and the models themselves
NAMES_MODELS = re.compile(r"assets/[^/]+/(items|blockstates|models)/.+\.json$")
# textures that models already name without there being one: take these out once the textures are in
KNOWN_MISSING = {"minecraft:item/custom/interface/tower_of_life/pipe_%s_%s" % (size, side)
                 for size in ("model", "large_model") for side in ("north", "east", "south", "west")}
MARKER = re.compile(rb"^(<<<<<<< |>>>>>>> |=======\r?$)", re.M)


def tracked():
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


def named(name):
    """A model's or texture's name with its namespace: minecraft when it's left out."""
    return name if ":" in name else "minecraft:" + name


def model_names(node):
    """Every model a file names, as a "model" or "parent", however deep."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ("model", "parent") and isinstance(value, str):
                yield named(value)
            else:
                yield from model_names(value)
    elif isinstance(node, list):
        for value in node:
            yield from model_names(value)


def missing(files, read):
    """A line for each model or texture of the pack's own that's named but isn't there. The game's own aren't in
    the pack, so in its namespace only the textures in item/custom, which are all the pack's, are looked at. A
    model nothing names isn't drawn, so its textures aren't looked at; nor are item/custom/colors/missing_*, which
    are missing on purpose."""
    there = set(files)
    problems, names = [], set()
    for path, node in read.items():
        for name in sorted(set(model_names(node))):
            names.add(name)
            space, _, rest = name.partition(":")
            if space != "minecraft" and "assets/%s/models/%s.json" % (space, rest) not in there:
                problems.append("%s: names the model %s, which isn't there" % (path, name))
    for name in sorted(names):
        path = "assets/%s/models/%s.json" % tuple(name.split(":", 1))
        textures = read[path].get("textures") if path in read else None
        for texture in sorted({named(t) for t in (textures or {}).values() if isinstance(t, str) and t[:1] != "#"}):
            space, _, rest = texture.partition(":")
            own = space != "minecraft" or rest.startswith("item/custom/")
            if not own or rest.startswith("item/custom/colors/missing_") or texture in KNOWN_MISSING:
                continue
            if "assets/%s/textures/%s.png" % (space, rest) not in there:
                problems.append("%s: draws with the texture %s, which isn't there" % (path, texture))
    return problems


def main():
    problems, files, read = [], [], {}
    for path in tracked():
        full = os.path.join(ROOT, path)
        if not os.path.isfile(full):
            continue
        files.append(path)
        data = open(full, "rb").read()
        if b"\0" in data[:8000]:
            continue  # binary: an image, a sound
        marker = MARKER.search(data)
        if marker and (b"<<<<<<< " in data and b">>>>>>> " in data):
            line = data[:marker.start()].count(b"\n") + 1
            problems.append("%s:%d: merge conflict markers (%s)" % (path, line, marker.group(0).decode().strip()))
            continue
        if path.lower().endswith(JSON_LIKE):
            try:
                node = json.loads(data.decode("utf-8-sig"))
                if NAMES_MODELS.match(path):
                    read[path] = node
            except UnicodeDecodeError as e:
                problems.append("%s: not UTF-8 (%s)" % (path, e))
            except json.JSONDecodeError as e:
                problems.append("%s:%d:%d: not valid JSON: %s" % (path, e.lineno, e.colno, e.msg))
    problems += missing(files, read)
    for problem in problems:
        print(problem)
    if problems:
        print("%d file problem%s" % (len(problems), "" if len(problems) == 1 else "s"))
        sys.exit(1)
    print("files ok")


if __name__ == "__main__":
    main()
