"""Comprobación automática del add-on Cojín punto cruz (arquitectura base + física + bordado).

Ejecutar:
  blender -b --factory-startup --python-exit-code 1 --python pruebas/comprobar.py

Comprueba la creación (sin simular la física), las invariantes geométricas y el rechazo
de patrones por debajo de la puntada mínima. También expone helpers que usa render_prueba.py.
"""
import math
import os
import sys

import bpy

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)

import cojin_punto_cruz as cp

TEAL = (0.10, 0.42, 0.45)
MOSTAZA = (0.80, 0.55, 0.10)
AZUL = (0.05, 0.20, 0.30)

ANCHO, ALTO, GROSOR = 0.40, 0.40, 0.18


def patron_prueba(w, h):
    """Píxeles opacos (i, j, r, g, b) de un patrón de w × h; j se cuenta desde abajo."""
    pixeles = []
    radio = 0.18 * h
    cx, cy = 0.25 * w, 0.72 * h
    for j in range(h):
        for i in range(w):
            x, y = i + 0.5, j + 0.5
            if (x - cx) ** 2 + (y - cy) ** 2 <= radio ** 2:
                pixeles.append((i, j, *TEAL))
            elif 0.55 * w <= x <= 0.90 * w and 0.10 * h <= y <= 0.40 * h:
                pixeles.append((i, j, *MOSTAZA))
            elif abs(y - x * h / w) < 0.04 * h:
                pixeles.append((i, j, *AZUL))
    return pixeles


def guardar_patron(pixeles, w, h, ruta):
    """Guarda el patrón como PNG y lo devuelve cargado desde disco."""
    img = bpy.data.images.new("patron", w, h, alpha=True)
    datos = [0.0] * (w * h * 4)
    for i, j, r, g, b in pixeles:
        k = (j * w + i) * 4
        datos[k:k + 4] = (r, g, b, 1.0)
    img.pixels = datos
    img.filepath_raw = ruta
    img.file_format = 'PNG'
    img.save()
    bpy.data.images.remove(img)
    return bpy.data.images.load(ruta)


def _crear_cancelado():
    """El operador devuelve CANCELLED (y reporta ERROR). bpy.ops lo convierte en RuntimeError."""
    antes = len(bpy.data.objects)
    try:
        resultado = bpy.ops.cojin.crear()
    except RuntimeError:
        resultado = {'CANCELLED'}
    assert resultado == {'CANCELLED'}, resultado
    assert len(bpy.data.objects) == antes, "se creó un objeto pese al rechazo"


def _instancias(ob):
    deps = bpy.context.evaluated_depsgraph_get()
    return [i for i in deps.object_instances if i.is_instance and i.parent.original == ob]


def comprobar():
    cp.register()
    ajustes = bpy.context.scene.cojin_punto_cruz
    ajustes.ancho, ajustes.alto = ANCHO * 100, ALTO * 100
    ajustes.grosor = GROSOR * 100
    ajustes.grosor_costura = 0.0

    assert abs(cp.tamano_puntada_mm(40, 40, 40, 40) - 10.0) < 0.01

    # Sin imagen -> rechazo.
    ajustes.imagen = None
    _crear_cancelado()

    # Patrón demasiado denso (< puntada mínima de 1,5 mm) -> rechazo.
    ruta = os.path.join(RAIZ, "pruebas", "patron_denso.png")
    ajustes.imagen = guardar_patron([(i, j, 0.6, 0.4, 0.2) for j in range(300) for i in range(300)],
                                    300, 300, ruta)
    _crear_cancelado()

    # Patrón válido: 40 × 40 opaco sobre 40 cm -> cruz de 10 mm.
    w = h = 40
    ruta = os.path.join(RAIZ, "pruebas", "patron_smoke.png")
    ajustes.imagen = guardar_patron([(i, j, 0.6, 0.4, 0.2) for j in range(h) for i in range(w)],
                                    w, h, ruta)
    assert bpy.ops.cojin.crear() == {'FINISHED'}
    ob = bpy.context.view_layer.objects.active
    assert ob is not None and ob.name == cp.OBJETO, ob

    # Pila de tres modificadores: base (GN) -> física (Cloth) -> bordado (GN).
    assert [m.name for m in ob.modifiers] == [cp.MOD_BASE, cp.MOD_FISICA, cp.MOD_BORDADO], \
        [(m.name, m.type) for m in ob.modifiers]
    assert [m.type for m in ob.modifiers] == ['NODES', 'CLOTH', 'NODES'], \
        [(m.name, m.type) for m in ob.modifiers]

    # Materiales: cuerpo con esterilla y funda; el hilo existe para las instancias.
    usados = {m.name for m in bpy.data.materials if m.name in ("Esterilla", "Tela funda", "Hilo punto cruz")}
    assert usados == {"Esterilla", "Tela funda", "Hilo punto cruz"}, usados

    me = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    assert all(math.isfinite(c) for v in me.vertices for c in v.co), "hay NaN"
    for nombre in (cp.ATTR_FRENTE, cp.ATTR_UV, cp.ATTR_TELA):
        assert me.attributes.get(nombre) is not None, nombre

    xs = [v.co.x for v in me.vertices]
    zs = [v.co.z for v in me.vertices]
    ys = [v.co.y for v in me.vertices]
    ancho_med, alto_med, grosor_med = max(xs) - min(xs), max(zs) - min(zs), max(ys) - min(ys)
    # La silueta acolchada recoge un poco las esquinas; comprobamos un rango razonable.
    assert 0.88 * ANCHO <= ancho_med <= 1.02 * ANCHO, ancho_med
    assert 0.88 * ALTO <= alto_med <= 1.02 * ALTO, alto_med
    assert 0.80 * GROSOR <= grosor_med <= 1.02 * GROSOR, grosor_med

    # Una cruz por píxel opaco (patrón totalmente opaco -> W·H).
    assert len(_instancias(ob)) == w * h, (len(_instancias(ob)), w * h)

    print("OK")


if __name__ == "__main__":
    comprobar()
