"""Automatic check for the CRS_Cushion add-on (real mesh + physics + embroidery).

Run:
  blender -b --factory-startup --python-exit-code 1 --python pruebas/comprobar.py

Checks creation (without simulating physics), geometric invariants and rejection of
patterns below the minimum stitch size. Also exposes helpers used by render_prueba.py.
"""
import math
import os
import sys

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import CRS_Cushion as cp

TEAL = (0.10, 0.42, 0.45)
MUSTARD = (0.80, 0.55, 0.10)
NAVY = (0.05, 0.20, 0.30)

WIDTH, HEIGHT, THICKNESS = 0.40, 0.40, 0.18


def test_pattern(w, h):
    """Opaque pixels (i, j, r, g, b) of a w × h pattern; j counts from the bottom."""
    pixels = []
    radius = 0.18 * h
    cx, cy = 0.25 * w, 0.72 * h
    for j in range(h):
        for i in range(w):
            x, y = i + 0.5, j + 0.5
            if (x - cx) ** 2 + (y - cy) ** 2 <= radius ** 2:
                pixels.append((i, j, *TEAL))
            elif 0.55 * w <= x <= 0.90 * w and 0.10 * h <= y <= 0.40 * h:
                pixels.append((i, j, *MUSTARD))
            elif abs(y - x * h / w) < 0.04 * h:
                pixels.append((i, j, *NAVY))
    return pixels


def save_pattern(pixels, w, h, path):
    """Save the pattern as a PNG and return it loaded from disk."""
    img = bpy.data.images.new("pattern", w, h, alpha=True)
    data = [0.0] * (w * h * 4)
    for i, j, r, g, b in pixels:
        k = (j * w + i) * 4
        data[k:k + 4] = (r, g, b, 1.0)
    img.pixels = data
    img.filepath_raw = path
    img.file_format = 'PNG'
    img.save()
    bpy.data.images.remove(img)
    return bpy.data.images.load(path)


def _expect_cancelled():
    """The operator returns CANCELLED (and reports ERROR); bpy.ops raises RuntimeError."""
    before = len(bpy.data.objects)
    try:
        result = bpy.ops.cushion.create()
    except RuntimeError:
        result = {'CANCELLED'}
    assert result == {'CANCELLED'}, result
    assert len(bpy.data.objects) == before, "an object was created despite the rejection"


def _instances(ob):
    deps = bpy.context.evaluated_depsgraph_get()
    return [i for i in deps.object_instances if i.is_instance and i.parent.original == ob]


def check():
    cp.register()
    settings = bpy.context.scene.cushion
    settings.width, settings.height = WIDTH * 100, HEIGHT * 100
    settings.thickness = THICKNESS * 100
    settings.seam_radius = 0.0

    assert abs(cp.stitch_size_mm(40, 40, 40, 40) - 10.0) < 0.01

    # No image -> rejected.
    settings.image = None
    _expect_cancelled()

    # Too-dense pattern (< 1.5 mm minimum stitch) -> rejected.
    path = os.path.join(ROOT, "pruebas", "patron_denso.png")
    settings.image = save_pattern([(i, j, 0.6, 0.4, 0.2) for j in range(300) for i in range(300)],
                                  300, 300, path)
    _expect_cancelled()

    # Valid pattern: 40 × 40 opaque on 40 cm -> 10 mm stitch.
    w = h = 40
    path = os.path.join(ROOT, "pruebas", "patron_smoke.png")
    settings.image = save_pattern([(i, j, 0.6, 0.4, 0.2) for j in range(h) for i in range(w)],
                                  w, h, path)
    assert bpy.ops.cushion.create() == {'FINISHED'}
    ob = bpy.context.view_layer.objects.active
    assert ob is not None and ob.name == cp.OBJECT_NAME, ob

    # Detail mesh: proxy deform (Surface Deform) -> embroidery (GN); the proxy holds the Cloth.
    assert [m.name for m in ob.modifiers] == [cp.MOD_DEFORM, cp.MOD_EMBROIDERY], \
        [(m.name, m.type) for m in ob.modifiers]
    assert [m.type for m in ob.modifiers] == ['SURFACE_DEFORM', 'NODES'], \
        [(m.name, m.type) for m in ob.modifiers]
    _, proxy = cp._resolve_cushion_and_proxy(ob)
    assert proxy is not None and cp.MOD_PHYSICS in proxy.modifiers, proxy

    # Materials: body with canvas and backing; thread exists for the instances.
    used = {m.name for m in bpy.data.materials
            if m.name in ("Canvas", "Backing Fabric", "Cross-Stitch Thread")}
    assert used == {"Canvas", "Backing Fabric", "Cross-Stitch Thread"}, used

    me = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    assert all(math.isfinite(c) for v in me.vertices for c in v.co), "NaN found"
    for name in (cp.ATTR_FRONT, cp.ATTR_UV, cp.ATTR_FABRIC):
        assert me.attributes.get(name) is not None, name

    xs = [v.co.x for v in me.vertices]
    zs = [v.co.z for v in me.vertices]
    ys = [v.co.y for v in me.vertices]
    width_measured = max(xs) - min(xs)
    height_measured = max(zs) - min(zs)
    thickness_measured = max(ys) - min(ys)
    # The quilted silhouette tucks the corners a little; check a sensible range.
    assert 0.88 * WIDTH <= width_measured <= 1.02 * WIDTH, width_measured
    assert 0.88 * HEIGHT <= height_measured <= 1.02 * HEIGHT, height_measured
    assert 0.80 * THICKNESS <= thickness_measured <= 1.02 * THICKNESS, thickness_measured

    # One cross per opaque pixel (fully opaque pattern -> W·H).
    assert len(_instances(ob)) == w * h, (len(_instances(ob)), w * h)

    # The wool radius must scale the swept tube (Curve to Mesh "Scale" in Blender 5.3).
    # Without it every stitch is a full cell wide and the wool type changes nothing.
    extent = 0.0
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for inst in depsgraph.object_instances:
        if inst.is_instance and inst.parent.original == ob:
            for v in inst.object.data.vertices:
                extent = max(extent, abs(v.co.x), abs(v.co.y))
    assert 0.45 < extent < 0.90, f"wool radius not applied to the stitch (extent {extent:.3f})"

    print("OK")


if __name__ == "__main__":
    check()
