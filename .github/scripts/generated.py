"""What build_armour.py and build_mobs.py read and write, so CI builds each only when something it reads has
changed (.github/actions/generated, which every job that needs them runs) and takes it from the cache otherwise.

    python .github/scripts/generated.py key armour|mobs      the cache key and the paths it keeps, as step outputs
    python .github/scripts/generated.py build armour|mobs    runs the build, watching the files it touches
    python .github/scripts/generated.py reads armour|mobs    the same, listing every file it read

The key is a hash of every input listed here, so an input missing from it would ship a stale pack. A build is
therefore watched: every file of the pack it opens, folder it lists and path it looks for must be one of the
inputs (or its own output), every script it imports too, and every file it writes one of the outputs. If not the
build fails, naming what to add here, and nothing is cached.
"""
import glob
import hashlib
import json
import os
import platform
import re
import runpy
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SCRIPTS = ".github/scripts/"
# the folder a watched build's processes write what they touch to, a file each
LOG = "GENERATED_READS"

# Paths from the pack's root: a folder is everything under it, a * anything within one folder's names. The outputs
# are actions/cache's paths as they stand, so no file the repository tracks may be among them.
BUILDS = {
    "armour": {
        "script": "build_armour.py",
        "inputs": ["armour", SCRIPTS + "glsl"]
        + [SCRIPTS + s for s in ("generated.py", "build_armour.py", "armour_looks.py", "armour_models.py", "armour_stitch.py",
                                 "amulet_flat.py", "poses.py")],
        "outputs": ["assets/minecraft/textures/models/armor/leather_layer_*.png",
                    "assets/minecraft/textures/entity/equipment/humanoid/leather*.png",
                    "assets/minecraft/textures/entity/equipment/humanoid/minescape_model_*.png",
                    "assets/minecraft/textures/entity/equipment/humanoid_leggings/leather*.png",
                    "assets/minecraft/textures/entity/equipment/humanoid_leggings/minescape_model_*.png",
                    "assets/minecraft/optifine/cit/minescape",
                    "assets/minescape/stitches/armour.*",
                    "assets/minescape/stitches/armour_posed.*",
                    "armour_models_1_21_2", "armour_models_1_21_4", "armour_models_1_21_11", "armour_models_26_1",
                    "cit_1_20_5", "cit_1_21_2", "cit_1_21_4",
                    "cache/armour_looks"],
    },
    "mobs": {
        "script": "build_mobs.py",
        # and the models and textures mobs/animated.json names, which are mostly in assets/ (mob_files)
        "inputs": ["mobs", SCRIPTS + "generated.py", SCRIPTS + "build_mobs.py"],
        "outputs": ["assets/ms/textures/item/mobs",
                    "assets/ms/models/mobs/animated",
                    "assets/ms/models/mobs/animated_gui",
                    "mobs_26_3",
                    "run/mobs.json"],
    },
}


def mob_files():
    """The models and swapped textures mobs/animated.json names (paths from mobs/models/), from the pack's root."""
    with open(os.path.join(ROOT, "mobs", "animated.json"), encoding="utf-8") as f:
        mobs = json.load(f)["mobs"]
    named = {m["model"] for m in mobs if "model" in m} | {t for m in mobs for t in m.get("textures", {}).values()}
    return sorted(os.path.normpath(os.path.join("mobs", "models", n)).replace(os.sep, "/") for n in named)


def inputs(what):
    return BUILDS[what]["inputs"] + (mob_files() if what == "mobs" else [])


def matcher(patterns):
    """Whether a path is one of the patterns, or under one."""
    exact = {p for p in patterns if "*" not in p}
    globs = [re.compile(re.escape(p).replace(r"\*", "[^/]*") + "(/.*)?") for p in patterns if "*" in p]

    def match(path):
        parts = path.split("/")
        return any("/".join(parts[:i]) in exact for i in range(1, len(parts) + 1)) or any(g.fullmatch(path) for g in globs)
    return match


def files(patterns):
    """Every file the patterns take in, from the pack's root; one that isn't there is left in, to be hashed so."""
    found = set()
    for pattern in patterns:
        for path in glob.glob(os.path.join(ROOT, pattern)) if "*" in pattern else [os.path.join(ROOT, pattern)]:
            if os.path.isdir(path):
                found.update(os.path.join(d, name) for d, _, names in os.walk(path) for name in names if "__pycache__" not in d)
            else:
                found.add(path)
    return sorted(os.path.relpath(p, ROOT).replace(os.sep, "/") for p in found)


def key(what):
    import numpy
    import PIL
    outputs = BUILDS[what]["outputs"]
    # the libraries too: another Pillow may write other PNGs, another numpy round otherwise
    digest = hashlib.sha256(json.dumps([outputs, platform.system(), platform.machine(), "%d.%d" % sys.version_info[:2],
                                        numpy.__version__, PIL.__version__]).encode())
    for path in files(inputs(what)):
        full = os.path.join(ROOT, path)
        state = "missing"
        if os.path.isfile(full):
            with open(full, "rb") as f:
                state = hashlib.sha256(f.read()).hexdigest()
        digest.update(("\n%s %s" % (path, state)).encode("utf-8"))
    return "generated-%s-%s" % (what, digest.hexdigest())


def tracked_outputs(what):
    """Files the repository tracks among the outputs, which a cache would put back as they were: there are none."""
    tracked = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout.decode("utf-8")
    match = matcher(BUILDS[what]["outputs"])
    return [p for p in tracked.split("\0") if p and match(p)]


def watch():
    """Writes every path of the pack this process opens, lists, looks for or removes to a log. A build's own worker
    processes call it as they start (build_mobs.py)."""
    log = os.open(os.path.join(os.environ[LOG], str(os.getpid())), os.O_WRONLY | os.O_APPEND | os.O_CREAT)
    seen = set()
    removing = []

    def note(kind, path):
        if path is None:
            path = "."
        if isinstance(path, int) or removing:
            return
        path = os.path.abspath(os.fsdecode(path))
        if (kind, path) in seen:
            return
        seen.add((kind, path))
        if path.startswith(ROOT + os.sep) and "__pycache__" not in path:
            os.write(log, ("%s %s\n" % (kind, path[len(ROOT) + 1:].replace(os.sep, "/"))).encode("utf-8"))

    def audit(event, args):
        if event == "open":
            path, mode, flags = args
            writes = any(c in mode for c in "wax+") if mode else flags & (os.O_WRONLY | os.O_RDWR)
            note("write" if writes else "read", path)
        elif event in ("os.listdir", "os.scandir"):
            note("list", args[0])
        elif event == "os.remove":
            note("write", args[0])
        elif event == "os.rename":
            note("write", args[0])
            note("write", args[1])
        elif event == "subprocess.Popen":
            raise RuntimeError("a watched build ran %s, whose files can't be seen" % (args[1],))

    # a path looked for and not there changes a build once it is: no audit event tells of these
    for name in ("exists", "isfile", "isdir"):
        def looked(path, was=getattr(os.path, name)):
            note("look", path)
            return was(path)
        setattr(os.path, name, looked)

    # what it removes on the way, on Linux, is named from the folder it is in: only the whole folder is told of
    def rmtree(path, *args, was=shutil.rmtree, **kwargs):
        note("write", path)
        removing.append(path)
        try:
            was(path, *args, **kwargs)
        finally:
            removing.pop()
    shutil.rmtree = rmtree
    sys.addaudithook(audit)


def build(what, listing=False):
    script = os.path.join(ROOT, SCRIPTS, BUILDS[what]["script"])
    declared, made = matcher(inputs(what)), matcher(BUILDS[what]["outputs"])
    logs = os.environ[LOG] = tempfile.mkdtemp()
    watch()
    sys.path.insert(0, os.path.dirname(script))
    sys.argv = [script]
    runpy.run_path(script, run_name="__main__")
    touched = set()
    for log in glob.glob(os.path.join(logs, "*")):
        with open(log, encoding="utf-8") as f:
            touched.update(tuple(line.rstrip("\n").split(" ", 1)) for line in f)
    # a script Python had already compiled is never opened, only its module loaded
    for module in list(sys.modules.values()):
        path = os.path.abspath(getattr(module, "__file__", None) or os.sep)
        if path.startswith(ROOT + os.sep):
            touched.add(("read", os.path.relpath(path, ROOT).replace(os.sep, "/")))
    # what isn't an input: the scripts' folder, which Python lists for its modules; the folders on the way to an
    # output, looked for before they are made; and the folder of an output named with a *, listed to clear old ones
    outputs = BUILDS[what]["outputs"]
    allowed = {("list", SCRIPTS.rstrip("/"))} | {("list", os.path.dirname(p)) for p in outputs if "*" in p}
    allowed |= {("look", "/".join(p.split("/")[:i])) for p in outputs for i in range(1, p.count("/") + 1)}
    wrong = sorted((kind, path) for kind, path in touched
                   if not made(path) and (kind, path) not in allowed and (kind == "write" or not declared(path)))
    if listing:
        for kind, path in sorted(touched):
            if not made(path):
                print("%-5s %s" % (kind, path))
    if wrong:
        raise SystemExit("%s touches files generated.py doesn't list as its %s build's inputs or outputs, so its cache "
                         "could go stale; add them there:\n  %s" % (BUILDS[what]["script"], what, "\n  ".join("%s %s" % w for w in wrong)))
    print("generated: %d files read, each one in the key" % len({p for k, p in touched if k == "read" and not made(p)}))


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in ("key", "build", "reads") or sys.argv[2] not in BUILDS:
        raise SystemExit(__doc__)
    command, what = sys.argv[1:]
    if command == "key":
        tracked = tracked_outputs(what)
        if tracked:
            raise SystemExit("the repository tracks files the %s build's cache would overwrite:\n  %s" % (what, "\n  ".join(tracked)))
        print("key=%s\npaths<<END\n%s\nEND" % (key(what), "\n".join(BUILDS[what]["outputs"])))
    else:
        build(what, command == "reads")


if __name__ == "__main__":
    main()
