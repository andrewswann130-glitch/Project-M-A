"""Tests for tools/flybox/flybox.scad — the Sept 17 physical-product build.

Run:  python3 tools/tests/test_flybox.py          (no pytest needed)
      python3 -m pytest tools/tests -q

Two of these tests are regressions on real defects (see docs/build-notes/2026-09-17-flybox.md):
  * test 2 — every part must be ONE watertight shell. The first render had the five ribs as
    separate floating solids, sharing a face with the floor but not a volume.
  * test 5 — the snap lip on the -y side of the lid was pushed AWAY from the wall by the
    same epsilon meant to fuse it, after the first fix. A sign error, invisible in preview.

If `openscad` is not on PATH the tests fall back to the committed STL files, and the
parametric test (which needs a fresh render) is skipped with a message.
"""
from __future__ import annotations

import collections
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCAD = ROOT / "tools" / "flybox" / "flybox.scad"
OPENSCAD = shutil.which("openscad")

# Defaults in flybox.scad. Keep these in sync if you change the file's defaults.
P = dict(inner_len=100, inner_wid=60, inner_depth=22, wall=2.0, floor_t=1.6,
         rib_count=5, rib_h=8, rib_w=3.2, clearance=0.25, lid_t=1.6, skirt_h=8)


# ---------------------------------------------------------------- STL helpers
def read_stl(path: Path):
    """ASCII STL (what OpenSCAD writes) -> list of triangles, each 3 (x,y,z) tuples."""
    text = path.read_text(errors="ignore")
    tris = []
    pat = re.compile(r"outer loop\s+vertex\s+(\S+)\s+(\S+)\s+(\S+)\s+vertex\s+(\S+)\s+(\S+)\s+(\S+)"
                     r"\s+vertex\s+(\S+)\s+(\S+)\s+(\S+)")
    for m in pat.finditer(text):
        v = [round(float(x), 4) for x in m.groups()]
        tris.append(((v[0], v[1], v[2]), (v[3], v[4], v[5]), (v[6], v[7], v[8])))
    assert tris, f"no triangles read from {path}"
    return tris


def components(tris):
    """Number of connected shells, joining triangles that share a vertex."""
    parent = {}

    def find(a):
        while parent.setdefault(a, a) != a:
            a = parent[a]
        return a

    for t in tris:
        parent[find(t[0])] = find(t[1])
        parent[find(t[1])] = find(t[2])
    return len({find(v) for t in tris for v in t})


def open_edges(tris):
    """Edges not shared by exactly two triangles. Zero means watertight."""
    count = collections.Counter()
    for t in tris:
        for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            count[frozenset((a, b))] += 1
    return sum(1 for e, n in count.items() if n != 2)


def bbox(tris):
    xs = [v[0] for t in tris for v in t]
    ys = [v[1] for t in tris for v in t]
    zs = [v[2] for t in tris for v in t]
    return (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))


def rib_rows(tris, z_top, rib_w):
    """Count rib rows: cluster the y of vertices lying on the rib-top plane."""
    ys = sorted({v[1] for t in tris for v in t if abs(v[2] - z_top) < 1e-3})
    rows, last = 0, None
    for y in ys:
        if last is None or y - last > rib_w:
            rows += 1
        last = y
    return rows


def render(part: str, out: Path, **overrides) -> Path:
    args = [OPENSCAD, "-o", str(out), "-D", f'part="{part}"']
    for k, v in overrides.items():
        args += ["-D", f"{k}={v}"]
    args.append(str(SCAD))
    r = subprocess.run(args, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-800:]
    return out


def parts(tmp: Path, **overrides):
    if OPENSCAD:
        return (read_stl(render("base", tmp / "base.stl", **overrides)),
                read_stl(render("lid", tmp / "lid.stl", **overrides)))
    assert not overrides, "needs openscad on PATH"
    return (read_stl(SCAD.parent / "flybox_base.stl"),
            read_stl(SCAD.parent / "flybox_lid.stl"))


# ---------------------------------------------------------------- tests
def test_1_renders_and_is_sized_by_parameters():
    with tempfile.TemporaryDirectory() as d:
        base, lid = parts(Path(d))
    x0, x1, y0, y1, z0, z1 = bbox(base)
    assert abs((x1 - x0) - (P["inner_len"] + 2 * P["wall"])) < 1e-3
    assert abs((y1 - y0) - (P["inner_wid"] + 2 * P["wall"])) < 1e-3
    assert abs((z1 - z0) - (P["floor_t"] + P["inner_depth"])) < 1e-3
    x0, x1, y0, y1, z0, z1 = bbox(lid)
    assert abs((z1 - z0) - (P["lid_t"] + P["skirt_h"])) < 1e-3


def test_2_each_part_is_one_shell():
    # REGRESSION: first render produced 6 shells for the base — the box plus five ribs that
    # touched the floor on a face but shared no volume. Slicers may or may not fuse that.
    with tempfile.TemporaryDirectory() as d:
        base, lid = parts(Path(d))
    assert components(base) == 1, f"base is {components(base)} shells, expected 1"
    assert components(lid) == 1, f"lid is {components(lid)} shells, expected 1"


def test_3_watertight():
    with tempfile.TemporaryDirectory() as d:
        base, lid = parts(Path(d))
    assert open_edges(base) == 0
    assert open_edges(lid) == 0


def test_4_rib_count_matches_parameter():
    with tempfile.TemporaryDirectory() as d:
        base, _ = parts(Path(d))
    top = P["floor_t"] + P["rib_h"]
    assert rib_rows(base, top, P["rib_w"]) == P["rib_count"]


def test_5_lid_fits_over_base_with_clearance():
    # REGRESSION: after the epsilon fix the -y snap lip moved away from the skirt wall and
    # became its own shell (sign error). Caught by the shell count; pinned here by geometry.
    with tempfile.TemporaryDirectory() as d:
        base, lid = parts(Path(d))
    bx0, bx1, by0, by1, *_ = bbox(base)
    lx0, lx1, ly0, ly1, *_ = bbox(lid)
    grow = 2 * (P["clearance"] + P["wall"])
    assert abs((lx1 - lx0) - ((bx1 - bx0) + grow)) < 1e-3
    assert abs((ly1 - ly0) - ((by1 - by0) + grow)) < 1e-3
    assert components(lid) == 1


def test_6_changing_parameters_changes_the_part():
    if not OPENSCAD:
        print("  (skipped: openscad not on PATH — install it to run the parametric test)")
        return
    with tempfile.TemporaryDirectory() as d:
        base, lid = parts(Path(d), rib_count=7, inner_len=120, clearance=0.4)
    x0, x1, *_ = bbox(base)
    assert abs((x1 - x0) - (120 + 2 * P["wall"])) < 1e-3
    assert rib_rows(base, P["floor_t"] + P["rib_h"], P["rib_w"]) == 7
    assert components(base) == 1 and components(lid) == 1
    lx0, lx1, *_ = bbox(lid)
    assert abs((lx1 - lx0) - ((x1 - x0) + 2 * (0.4 + P["wall"]))) < 1e-3


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS  {name}")
        except AssertionError as e:
            failed += 1
            print(f"FAIL  {name}: {e}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed" + ("" if OPENSCAD else "  (openscad not found; used committed STLs)"))
    sys.exit(1 if failed else 0)
