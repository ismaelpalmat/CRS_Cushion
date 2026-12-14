"""Test render of the cross-stitch cushion: full shot and close-up.

Run:
  blender -b --factory-startup --python-exit-code 1 --python pruebas/render_prueba.py
"""
import math
import os
import sys

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cojin_punto_cruz as cp
from comprobar import save_pattern, test_pattern


def filled_pattern(w, h):
    """Full coverage: white background (also stitched) with the test shapes on top."""
    pixels = [(i, j, 1.0, 1.0, 1.0) for j in range(h) for i in range(w)]
    for i, j, r, g, b in test_pattern(w, h):
        pixels[j * w + i] = (i, j, r, g, b)
    return pixels


def render():
    cp.register()
    scene = bpy.context.scene
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    settings = scene.cushion
    path = os.path.join(ROOT, "pruebas", "patron_prueba.png")
    settings.image = save_pattern(filled_pattern(72, 72), 72, 72, path)
    bpy.ops.cushion.create()

    camera = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
    camera.rotation_euler = (math.pi / 2, 0.0, 0.0)
    scene.collection.objects.link(camera)
    scene.camera = camera

    area = bpy.data.objects.new("Area Light", bpy.data.lights.new("Area Light", 'AREA'))
    area.data.energy = 6
    area.data.size = 0.5
    area.location = (-0.35, -0.45, 0.45)
    area.rotation_euler = (math.radians(50), 0.0, math.radians(-35))
    scene.collection.objects.link(area)

    sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", 'SUN'))
    sun.data.energy = 1.0
    sun.rotation_euler = (math.radians(55), 0.0, math.radians(-25))
    scene.collection.objects.link(sun)

    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 64
    scene.view_settings.view_transform = 'Standard'
    scene.render.resolution_x = 1200
    scene.render.resolution_y = 900
    for name, distance in (("render_prueba_completo.png", 1.0), ("render_prueba.png", 0.25)):
        camera.location = (0.0, -distance, 0.0)
        scene.render.filepath = os.path.join(ROOT, "pruebas", name)
        bpy.ops.render.render(write_still=True)
    print("OK")


if __name__ == "__main__":
    render()
