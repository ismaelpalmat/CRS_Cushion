"""Cojín punto cruz: add-on para Blender 5.3.

Genera cojines bordados en punto cruz, a medida, con malla física real,
separación pura de islas de color, bordado realista en lana y física acolchada.
"""
import math

import bmesh
import bpy
import numpy as np
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    FloatVectorProperty,
    IntProperty,
    PointerProperty,
)
from bpy.types import Image, Operator, Panel, PropertyGroup
from bpy_extras.io_utils import ImportHelper

bl_info = {
    "name": "Cojín punto cruz",
    "author": "Ismael Palma",
    "version": (1, 20, 0),
    "blender": (5, 3, 0),
    "location": "Vista 3D > Barra lateral > Cojín",
    "description": "Genera cojines de punto cruz a medida con bordado realista en lana y física de tela",
    "category": "Add Mesh",
}

GRUPO_BORDADO = "Cojín bordado"
MOD_FISICA = "Física Tela"
MOD_BORDADO = "Cojín Bordado"
OBJETO = "Cojín punto cruz"

ATTR_UV = "uv_puntada"
ATTR_FRENTE = "es_frente"
ATTR_TELA = "color_tela"
ATTR_HILO = "color_hilo"
ATTR_NORMAL = "normal_cara"
ATTR_TANGENTE = "tangente_u"
ATTR_CELDA = "tam_celda"

HUESO = (0.85, 0.77, 0.60, 1.0)
ESTERILLA = (0.92, 0.92, 0.87, 1.0)

PUNTADA_MINIMA_MM = 1.5
PUNTADA_EXTRA_FINA_MM = 2.0
PUNTADA_FINA_MM = 3.0
PUNTADA_GRUESA_MM = 5.0

RADIO_LANA_EXTRA_FINA = 0.32
RADIO_LANA_FINA = 0.34
RADIO_LANA_GRUESA = 0.39


def _mm(valor):
    return f"{valor:.1f}".replace(".", ",")


def _cm(valor_mm):
    return f"{valor_mm / 10.0:.2f}".replace(".", ",")


def _objetivo_mm(tipo_lana):
    if tipo_lana == 'EXTRA_FINA':
        return PUNTADA_EXTRA_FINA_MM
    if tipo_lana == 'GRUESA':
        return PUNTADA_GRUESA_MM
    return PUNTADA_FINA_MM


def _radio_lana(tipo_lana):
    if tipo_lana == 'EXTRA_FINA':
        return RADIO_LANA_EXTRA_FINA
    if tipo_lana == 'GRUESA':
        return RADIO_LANA_GRUESA
    return RADIO_LANA_FINA


def _limpiar_patron(imagen, max_colores=16):
    """Extrae colores puros del núcleo de cada isla y elimina transiciones suavizadas en 2D."""
    w, h = imagen.size[0], imagen.size[1]
    if w < 5 or h < 5:
        return imagen

    if len(imagen.pixels) == 0:
        imagen.reload()
    if len(imagen.pixels) == 0:
        return imagen

    datos = np.array(imagen.pixels[:], dtype=np.float32).reshape((h, w, 4))
    rgb = datos[:, :, :3].copy()
    alpha = datos[:, :, 3]
    opaco = alpha > 0.5
    if not np.any(opaco):
        return imagen

    # 1. Detectar píxeles interiores uniformes (3x3 plano) para extraer solo los tonos puros de lana.
    pad_rgb = np.pad(rgb, ((1, 1), (1, 1), (0, 0)), mode='edge')
    pad_op = np.pad(opaco, 1, constant_values=False)
    bloques_rgb = [pad_rgb[dy:dy + h, dx:dx + w] for dy in range(3) for dx in range(3)]
    bloques_op = [pad_op[dy:dy + h, dx:dx + w] for dy in range(3) for dx in range(3)]
    todo_opaco_3x3 = np.all(bloques_op, axis=0)
    rango_3x3 = np.max(bloques_rgb, axis=0) - np.min(bloques_rgb, axis=0)
    es_interior = todo_opaco_3x3 & (np.max(rango_3x3, axis=-1) < 0.045)

    muestras = rgb[es_interior] if np.count_nonzero(es_interior) >= 8 else rgb[opaco]

    # 2. Agrupamiento por moda de islas interiores (de mayor a menor área) sin inventar tonos intermedios.
    cubetas_int = np.round(muestras * 44.0).astype(np.int32)
    _, inv, conteos_cubeta = np.unique(cubetas_int, axis=0, return_inverse=True, return_counts=True)
    orden = np.argsort(-conteos_cubeta)

    centros = []
    for idx_cubeta in orden:
        color_cubeta = muestras[inv == idx_cubeta].mean(axis=0)
        if not centros:
            centros.append(color_cubeta)
            continue
        dists = np.sqrt(np.sum((np.array(centros) - color_cubeta) ** 2, axis=-1))
        if np.min(dists) > 0.07 and len(centros) < max_colores:
            centros.append(color_cubeta)

    paleta = np.array(centros, dtype=np.float32)

    # Ajustar cada color a la mediana exacta de los píxeles interiores de su isla.
    d2_int = np.sum((muestras[:, None, :] - paleta[None, :, :]) ** 2, axis=-1)
    etiq_int = np.argmin(d2_int, axis=-1)
    for k in range(paleta.shape[0]):
        grupo = muestras[etiq_int == k]
        if grupo.shape[0] > 0:
            paleta[k] = np.median(grupo, axis=0)

    labels = np.full((h, w), -1, dtype=np.int32)
    d2_todo = np.sum((rgb[opaco][:, None, :] - paleta[None, :, :]) ** 2, axis=-1)
    labels[opaco] = np.argmin(d2_todo, axis=-1)

    k_total = paleta.shape[0]
    yy, xx = np.indices((h, w))

    # 3. Eliminar franjas de transición de 1, 2 y 3 píxeles entre islas usando vecindad 5x5.
    for _ in range(6):
        pad5 = np.pad(labels, 2, constant_values=-1)
        vecinos5 = np.stack([
            pad5[dy:dy + h, dx:dx + w]
            for dy in range(5)
            for dx in range(5)
            if not (dy == 2 and dx == 2)
        ], axis=-1)

        conteos5 = np.zeros((h, w, k_total), dtype=np.int16)
        for k in range(k_total):
            conteos5[:, :, k] = np.sum(vecinos5 == k, axis=-1)

        lbl_seguro = np.maximum(labels, 0)
        own5 = 1 + conteos5[yy, xx, lbl_seguro]

        conteos_otros = conteos5.copy()
        conteos_otros[opaco, lbl_seguro[opaco]] = -1
        a = np.argmax(conteos_otros, axis=-1)
        count_a = conteos_otros[yy, xx, a]

        conteos_otros[yy, xx, a] = -1
        b = np.argmax(conteos_otros, axis=-1)
        count_b = conteos_otros[yy, xx, b]

        es_cinta = opaco & (own5 <= 11) & (count_a >= 3) & (count_b >= 3)
        col_c = paleta[lbl_seguro]
        col_a = paleta[a]
        col_b = paleta[b]
        ab = col_b - col_a
        len2 = np.sum(ab * ab, axis=-1)
        t = np.sum((col_c - col_a) * ab, axis=-1) / np.maximum(len2, 1e-6)
        proy = col_a + t[..., None] * ab
        dist_recta = np.sqrt(np.sum((col_c - proy) ** 2, axis=-1))

        es_mezcla = es_cinta & (len2 > 1e-4) & (t > 0.03) & (t < 0.97) & (dist_recta < 0.22)
        gana_a = (count_a > count_b) | ((count_a == count_b) & (t < 0.5))
        reemplazo = np.where(gana_a, a, b)

        nuevos = np.where(es_mezcla, reemplazo, labels)
        if np.array_equal(nuevos, labels):
            break
        labels = nuevos

    # 4. Limpiar motas sueltas de 1 píxel en vecindad 3x3.
    for _ in range(2):
        pad3 = np.pad(labels, 1, constant_values=-1)
        vecinos3 = np.stack([
            pad3[:-2, :-2], pad3[:-2, 1:-1], pad3[:-2, 2:],
            pad3[1:-1, :-2],                  pad3[1:-1, 2:],
            pad3[2:, :-2],  pad3[2:, 1:-1],  pad3[2:, 2:],
        ], axis=-1)
        conteos3 = np.zeros((h, w, k_total), dtype=np.int16)
        for k in range(k_total):
            conteos3[:, :, k] = np.sum(vecinos3 == k, axis=-1)
        lbl_seguro = np.maximum(labels, 0)
        own3 = 1 + conteos3[yy, xx, lbl_seguro]
        conteos3[opaco, lbl_seguro[opaco]] = -1
        a3 = np.argmax(conteos3, axis=-1)
        count_a3 = conteos3[yy, xx, a3]
        es_mota = opaco & (own3 == 1) & (count_a3 >= 5)
        if not np.any(es_mota):
            break
        labels = np.where(es_mota, a3, labels)

    rgb[opaco] = paleta[labels[opaco]]

    nombre_limpio = f"{imagen.name} [limpio]"
    limpia = bpy.data.images.get(nombre_limpio)
    if limpia is None or limpia.size[0] != w or limpia.size[1] != h:
        if limpia is not None:
            bpy.data.images.remove(limpia)
        limpia = bpy.data.images.new(nombre_limpio, width=w, height=h, alpha=True)
    limpia.colorspace_settings.name = imagen.colorspace_settings.name

    salida = np.concatenate([rgb, alpha[:, :, None]], axis=-1)
    limpia.pixels.foreach_set(salida.ravel())
    limpia.update()
    limpia.pack()
    return limpia


def _patron_activo(ajustes):
    imagen = ajustes.imagen
    if imagen is None:
        return None
    if ajustes.limpiar_bordes:
        return _limpiar_patron(imagen, ajustes.max_colores)
    return imagen


def _valor(sockets, nombre):
    """Primer socket habilitado con ese nombre (los nodos polimórficos repiten nombres)."""
    return next(s for s in sockets if s.name == nombre and s.enabled)


def _set_socket(nodo, nombre, valor):
    if nombre in nodo.inputs:
        nodo.inputs[nombre].default_value = valor


def _m(arbol, op, a, b=None, c=None):
    """Nodo Math; devuelve su salida. a, b y c son números o sockets."""
    n = arbol.nodes.new("ShaderNodeMath")
    n.operation = op
    for i, x in enumerate((a, b, c)):
        if x is None:
            continue
        if isinstance(x, (int, float)):
            n.inputs[i].default_value = x
        else:
            arbol.links.new(x, n.inputs[i])
    return n.outputs[0]


def _vm(arbol, op, a, b=None, escala=None):
    """Nodo Vector Math; devuelve su primera salida habilitada."""
    n = arbol.nodes.new("ShaderNodeVectorMath")
    n.operation = op
    if a is not None:
        if isinstance(a, tuple):
            n.inputs[0].default_value = a
        else:
            arbol.links.new(a, n.inputs[0])
    if b is not None:
        if isinstance(b, tuple):
            n.inputs[1].default_value = b
        else:
            arbol.links.new(b, n.inputs[1])
    if escala is not None:
        if isinstance(escala, (int, float)):
            n.inputs["Scale"].default_value = escala
        else:
            arbol.links.new(escala, n.inputs["Scale"])
    return next(s for s in n.outputs if s.enabled)


def _bool(arbol, op, a, b=None):
    n = arbol.nodes.new("FunctionNodeBooleanMath")
    n.operation = op
    arbol.links.new(a, n.inputs[0])
    if b is not None:
        arbol.links.new(b, n.inputs[1])
    return n.outputs[0]


def _cmp(arbol, op, a, b):
    n = arbol.nodes.new("FunctionNodeCompare")
    n.data_type = 'FLOAT'
    n.operation = op
    for socket, x in ((_valor(n.inputs, "A"), a), (_valor(n.inputs, "B"), b)):
        if isinstance(x, (int, float)):
            socket.default_value = x
        else:
            arbol.links.new(x, socket)
    return n.outputs[0]


def _azar(arbol, minimo, maximo, semilla):
    n = arbol.nodes.new("FunctionNodeRandomValue")
    n.data_type = 'FLOAT'
    _valor(n.inputs, "Min").default_value = minimo
    _valor(n.inputs, "Max").default_value = maximo
    if isinstance(semilla, (int, float)):
        n.inputs["Seed"].default_value = int(semilla)
    else:
        arbol.links.new(semilla, n.inputs["Seed"])
    return _valor(n.outputs, "Value")


def _interruptor(arbol, condicion, falso, verdadero, tipo='FLOAT'):
    n = arbol.nodes.new("GeometryNodeSwitch")
    n.input_type = tipo
    arbol.links.new(condicion, n.inputs["Switch"])
    for socket, valor in ((_valor(n.inputs, "False"), falso), (_valor(n.inputs, "True"), verdadero)):
        if valor is None:
            continue
        if isinstance(valor, (int, float)):
            socket.default_value = valor
        else:
            arbol.links.new(valor, socket)
    return _valor(n.outputs, "Output")


def _atributo(arbol, geo, dominio, tipo, nombre, valor):
    n = arbol.nodes.new("GeometryNodeStoreNamedAttribute")
    n.domain = dominio
    n.data_type = tipo
    n.inputs["Name"].default_value = nombre
    arbol.links.new(geo, n.inputs["Geometry"])
    if isinstance(valor, (int, float, bool)):
        _valor(n.inputs, "Value").default_value = valor
    else:
        arbol.links.new(valor, _valor(n.inputs, "Value"))
    return n.outputs[0]


def _leer_atributo(arbol, tipo, nombre):
    n = arbol.nodes.new("GeometryNodeInputNamedAttribute")
    n.data_type = tipo
    n.inputs["Name"].default_value = nombre
    return n.outputs["Attribute"]


def _set_material(arbol, geo, mat):
    n = arbol.nodes.new("GeometryNodeSetMaterial")
    n.inputs["Material"].default_value = mat
    arbol.links.new(geo, n.inputs["Geometry"])
    return n.outputs[0]


def _crear_material(nombre, construir):
    mat = bpy.data.materials.get(nombre)
    if mat is None:
        mat = bpy.data.materials.new(nombre)
        if mat.node_tree is None:
            mat.use_nodes = True
        construir(mat.node_tree)
    return mat


def _base_material(arbol):
    """Principled BSDF conectado a la salida; devuelve el BSDF."""
    arbol.nodes.clear()
    salida = arbol.nodes.new("ShaderNodeOutputMaterial")
    bsdf = arbol.nodes.new("ShaderNodeBsdfPrincipled")
    arbol.links.new(bsdf.outputs["BSDF"], salida.inputs["Surface"])
    return bsdf


def _atributo_material(arbol, nombre, tipo):
    n = arbol.nodes.new("ShaderNodeAttribute")
    n.attribute_type = tipo
    n.attribute_name = nombre
    return n


def _nodos_esterilla(arbol):
    bsdf = _base_material(arbol)
    _set_socket(bsdf, "Roughness", 0.92)
    _set_socket(bsdf, "Sheen Weight", 0.10)
    color_tela = _atributo_material(arbol, ATTR_TELA, 'GEOMETRY').outputs["Color"]
    sombra = _vm(arbol, 'SCALE', color_tela, escala=0.18)
    arbol.links.new(sombra, bsdf.inputs["Base Color"])


def _nodos_funda(arbol):
    bsdf = _base_material(arbol)
    _set_socket(bsdf, "Roughness", 0.85)
    _set_socket(bsdf, "Sheen Weight", 0.35)
    arbol.links.new(_atributo_material(arbol, ATTR_TELA, 'GEOMETRY').outputs["Color"], bsdf.inputs["Base Color"])
    ruido = arbol.nodes.new("ShaderNodeTexNoise")
    ruido.inputs["Scale"].default_value = 900.0
    bump = arbol.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.15
    bump.inputs["Distance"].default_value = 0.0002
    arbol.links.new(ruido.outputs["Factor"], bump.inputs["Height"])
    arbol.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])


def _nodos_hilo(arbol):
    bsdf = _base_material(arbol)
    _set_socket(bsdf, "Sheen Weight", 1.0)
    _set_socket(bsdf, "Sheen Roughness", 0.65)
    _set_socket(bsdf, "Subsurface Weight", 0.16)

    color = _atributo_material(arbol, ATTR_HILO, 'INSTANCER').outputs["Color"]
    azar = arbol.nodes.new("ShaderNodeObjectInfo").outputs["Random"]
    variacion = _vm(arbol, 'SCALE', color, escala=_m(arbol, 'ADD', 0.94, _m(arbol, 'MULTIPLY', azar, 0.12)))

    ao = arbol.nodes.new("ShaderNodeAmbientOcclusion")
    ao.samples = 8
    _valor(ao.inputs, "Distance").default_value = 0.0022
    factor_ao = _m(arbol, 'POWER', _valor(ao.outputs, "AO"), 1.35)
    color_final = _vm(arbol, 'SCALE', variacion, escala=factor_ao)

    arbol.links.new(color_final, bsdf.inputs["Base Color"])
    _set_socket(bsdf, "Sheen Tint", (1.0, 1.0, 1.0, 1.0))
    if "Sheen Tint" in bsdf.inputs:
        arbol.links.new(color, bsdf.inputs["Sheen Tint"])

    coord = arbol.nodes.new("ShaderNodeTexCoord").outputs["Object"]
    ondas = arbol.nodes.new("ShaderNodeTexWave")
    ondas.wave_type = 'BANDS'
    ondas.bands_direction = 'DIAGONAL'
    ondas.wave_profile = 'SIN'
    ondas.inputs["Scale"].default_value = 18.0
    ondas.inputs["Distortion"].default_value = 2.0
    ondas.inputs["Detail"].default_value = 2.0
    arbol.links.new(coord, ondas.inputs["Vector"])

    fibra = arbol.nodes.new("ShaderNodeTexNoise")
    fibra.inputs["Scale"].default_value = 95.0
    fibra.inputs["Detail"].default_value = 5.0
    arbol.links.new(coord, fibra.inputs["Vector"])

    aspereza = _m(arbol, 'MULTIPLY_ADD', fibra.outputs["Fac"], 0.16, 0.78)
    arbol.links.new(aspereza, bsdf.inputs["Roughness"])

    altura = _m(arbol, 'MULTIPLY_ADD', ondas.outputs["Fac"], 0.65, _m(arbol, 'MULTIPLY', fibra.outputs["Fac"], 0.35))
    relieve = arbol.nodes.new("ShaderNodeBump")
    relieve.inputs["Strength"].default_value = 0.62
    relieve.inputs["Distance"].default_value = 0.0002
    arbol.links.new(altura, relieve.inputs["Height"])
    arbol.links.new(relieve.outputs["Normal"], bsdf.inputs["Normal"])


def _pata(arbol, inicio, fin, pico, hundimiento, radio_socket, factor_ancho=1.0):
    """Pata de lana acolchada: se afina al entrar en los agujeros y se ensancha en el centro."""
    linea = arbol.nodes.new("GeometryNodeCurvePrimitiveLine")
    linea.inputs["Start"].default_value = inicio
    linea.inputs["End"].default_value = fin

    remuestreo = arbol.nodes.new("GeometryNodeResampleCurve")
    remuestreo.inputs["Mode"].default_value = 'Count'
    remuestreo.inputs["Count"].default_value = 11
    arbol.links.new(linea.outputs["Curve"], remuestreo.inputs["Curve"])

    t = arbol.nodes.new("GeometryNodeSplineParameter").outputs["Factor"]
    centrado = _m(arbol, 'SUBTRACT', _m(arbol, 'MULTIPLY', t, 2.0), 1.0)
    abs_c = _m(arbol, 'ABSOLUTE', centrado)
    c2 = _m(arbol, 'MULTIPLY', abs_c, abs_c)
    c3 = _m(arbol, 'MULTIPLY', c2, abs_c)

    arco = _m(arbol, 'MULTIPLY_ADD', c3, -hundimiento, pico)
    curva = _atributo(arbol, remuestreo.outputs["Curve"], 'POINT', 'FLOAT', "z_arco", arco)

    perfil_t = _m(arbol, 'SUBTRACT', 1.0, _m(arbol, 'MULTIPLY', 0.60, c2))
    radio_final = _m(arbol, 'MULTIPLY', _m(arbol, 'MULTIPLY', radio_socket, factor_ancho), perfil_t)
    set_radio = arbol.nodes.new("GeometryNodeSetCurveRadius")
    arbol.links.new(curva, set_radio.inputs["Curve"])
    arbol.links.new(radio_final, set_radio.inputs["Radius"])

    perfil = arbol.nodes.new("GeometryNodeCurvePrimitiveCircle")
    perfil.inputs["Resolution"].default_value = 12
    perfil.inputs["Radius"].default_value = 1.0

    tubo = arbol.nodes.new("GeometryNodeCurveToMesh")
    tubo.inputs["Fill Caps"].default_value = True
    arbol.links.new(set_radio.outputs["Curve"], tubo.inputs["Curve"])
    arbol.links.new(perfil.outputs["Curve"], tubo.inputs["Profile Curve"])

    aplastar = arbol.nodes.new("GeometryNodeTransform")
    aplastar.inputs["Scale"].default_value = (1.0, 1.0, 0.65)
    arbol.links.new(tubo.outputs["Mesh"], aplastar.inputs["Geometry"])

    offset = arbol.nodes.new("ShaderNodeCombineXYZ")
    arbol.links.new(_leer_atributo(arbol, 'FLOAT', "z_arco"), offset.inputs["Z"])
    desplazar = arbol.nodes.new("GeometryNodeSetPosition")
    arbol.links.new(aplastar.outputs[0], desplazar.inputs["Geometry"])
    arbol.links.new(offset.outputs[0], desplazar.inputs["Offset"])
    return desplazar.outputs[0]


def _cruz(arbol, mat, radio_socket):
    """Puntada tupida que cubre toda la celda y remata limpia en la costura del borde."""
    union = arbol.nodes.new("GeometryNodeJoinGeometry")
    arbol.links.new(_pata(arbol, (-0.54, 0.54, 0.0), (0.54, -0.54, 0.0), 0.06, 0.16, radio_socket, 1.15), union.inputs[0])
    arbol.links.new(_pata(arbol, (-0.54, -0.54, 0.0), (0.54, 0.54, 0.0), 0.22, 0.34, radio_socket, 1.05), union.inputs[0])

    suave = arbol.nodes.new("GeometryNodeSetShadeSmooth")
    suave.domain = 'FACE'
    suave.inputs["Shade Smooth"].default_value = True
    arbol.links.new(union.outputs[0], suave.inputs["Mesh"])
    return _set_material(arbol, suave.outputs[0], mat)


def obtener_materiales():
    return {
        "hilo": _crear_material("Hilo punto cruz", _nodos_hilo),
        "esterilla": _crear_material("Esterilla", _nodos_esterilla),
        "funda": _crear_material("Tela funda", _nodos_funda),
    }


def _crear_entradas(ng, entradas):
    for nombre, tipo, defecto, minimo, subtipo in entradas:
        s = ng.interface.new_socket(name=nombre, in_out='INPUT', socket_type=tipo)
        if defecto is not None:
            s.default_value = defecto
        if minimo is not None:
            s.min_value = minimo
        if subtipo is not None:
            s.subtype = subtipo


def _punto_superficie_cojin(tx, ty, semi_ancho, semi_alto, flecha_z, grosor_total):
    """Calcula un punto 3D (de pie mirando hacia -Y) sobre la superficie acolchada del cojín."""
    mitad_total = 0.5 * grosor_total
    ratio_x = mitad_total / semi_ancho
    ratio_y = mitad_total / semi_alto

    abs_flecha = abs(flecha_z)
    pendiente_borde = abs_flecha * 2.12

    def beta_eje(semi_dim):
        long_borde = math.hypot(semi_dim, pendiente_borde)
        return min((long_borde - semi_dim) / (long_borde + semi_dim), 0.28)

    bx = beta_eje(semi_ancho)
    by = beta_eje(semi_alto)

    def arco_uniforme(t, beta):
        return (
            t
            + (beta / math.pi) * math.sin(t * math.pi)
            + ((beta * beta) / (2.0 * math.pi)) * math.sin(t * 2.0 * math.pi)
        )

    ux = arco_uniforme(tx, bx)
    uy = arco_uniforme(ty, by)

    tx2 = tx * tx
    ty2 = ty * ty
    inferior = max(-ty, 0.0)

    pull_x = min(ratio_x * 0.10, 0.048)
    pull_y = min(ratio_y * 0.10, 0.048)
    cintura_x = 1.0 - pull_x * (1.0 - ty2)
    cintura_y = 1.0 - pull_y * (1.0 - tx2)

    esquina = (abs(tx) * abs(ty)) ** 6.0
    redondeo = min((ratio_x + ratio_y) * 0.04, 0.036)
    recogido_inf = 0.015 * inferior * (tx2 * tx2)
    factor_esquina = 1.0 - (redondeo * esquina + recogido_inf)

    x_final = ux * semi_ancho * cintura_x * factor_esquina
    y_final = uy * semi_alto * cintura_y * factor_esquina

    def perfil_coseno(u):
        ang = u * math.pi * 0.5
        s = math.sin(ang)
        return math.cos(ang) * (1.0 + 0.35 * s * s)

    env_borde = perfil_coseno(ux) * perfil_coseno(uy)
    r2 = ux * ux + uy * uy
    domo_suave = (1.0 + 0.10 / (1.0 + 1.5 * r2)) / 1.10
    gravedad_z = (1.0 - 0.05 * uy) / 1.05
    z_final = flecha_z * env_borde * domo_suave * gravedad_z

    # Orientado de pie mirando hacia -Y (rotación +90° en X: (x, y, z) -> (x, -z, y)).
    return (x_final, -z_final, y_final)


def _construir_malla_cojin(malla, ajustes, w, h):
    """Construye la malla real cerrada del cojín (1 celda por píxel) lista para simular Cloth."""
    mats = obtener_materiales()
    malla.materials.clear()
    malla.materials.append(mats["esterilla"])
    malla.materials.append(mats["funda"])

    ancho_m = ajustes.ancho / 100.0
    alto_m = ajustes.alto / 100.0
    grosor_m = ajustes.grosor / 100.0
    semi_ancho = 0.5 * ancho_m
    semi_alto = 0.5 * alto_m
    flecha_frente = 0.5 * grosor_m if ajustes.frente_abultado else 0.0
    flecha_dorso = -(grosor_m - flecha_frente)

    bm = bmesh.new()
    uv_layer = bm.verts.layers.float_vector.new(ATTR_UV)
    frente_layer = bm.faces.layers.float.new(ATTR_FRENTE)
    tela_layer = bm.faces.layers.float_color.new(ATTR_TELA)

    verts_frente = [[None] * (w + 1) for _ in range(h + 1)]
    verts_dorso = [[None] * (w + 1) for _ in range(h + 1)]

    for iy in range(h + 1):
        ty = -1.0 + 2.0 * (iy / h)
        for ix in range(w + 1):
            tx = -1.0 + 2.0 * (ix / w)
            es_borde = ix == 0 or ix == w or iy == 0 or iy == h

            vf = bm.verts.new(_punto_superficie_cojin(tx, ty, semi_ancho, semi_alto, flecha_frente, grosor_m))
            vf[uv_layer] = (float(ix), float(iy), 0.0)
            verts_frente[iy][ix] = vf

            if es_borde:
                verts_dorso[iy][ix] = vf
            else:
                vd = bm.verts.new(_punto_superficie_cojin(tx, ty, semi_ancho, semi_alto, flecha_dorso, grosor_m))
                vd[uv_layer] = (float(ix), float(iy), 0.0)
                verts_dorso[iy][ix] = vd

    color_est = tuple(ajustes.color_esterilla)
    color_fun = tuple(ajustes.color_funda)

    for iy in range(h):
        for ix in range(w):
            ff = bm.faces.new((
                verts_frente[iy][ix],
                verts_frente[iy][ix + 1],
                verts_frente[iy + 1][ix + 1],
                verts_frente[iy + 1][ix],
            ))
            ff.smooth = True
            ff.material_index = 0
            ff[frente_layer] = 1.0
            ff[tela_layer] = color_est

            fd = bm.faces.new((
                verts_dorso[iy][ix],
                verts_dorso[iy + 1][ix],
                verts_dorso[iy + 1][ix + 1],
                verts_dorso[iy][ix + 1],
            ))
            fd.smooth = True
            fd.material_index = 1
            fd[frente_layer] = 0.0
            fd[tela_layer] = color_fun

    bm.normal_update()
    bm.to_mesh(malla)
    bm.free()
    malla.update()


def _pos_esquina_cara(arbol, orden_esquina):
    """Posición 3D del vértice `orden_esquina` (0..3) de cada cara cuadriculada."""
    esquina = arbol.nodes.new("GeometryNodeCornersOfFace")
    esquina.inputs["Sort Index"].default_value = orden_esquina
    vertice = arbol.nodes.new("GeometryNodeVertexOfCorner")
    arbol.links.new(esquina.outputs["Corner Index"], vertice.inputs["Corner Index"])
    eval_pos = arbol.nodes.new("GeometryNodeFieldAtIndex")
    eval_pos.domain = 'POINT'
    eval_pos.data_type = 'FLOAT_VECTOR'
    arbol.links.new(vertice.outputs["Vertex Index"], eval_pos.inputs["Index"])
    arbol.links.new(arbol.nodes.new("GeometryNodeInputPosition").outputs[0], _valor(eval_pos.inputs, "Value"))
    return _valor(eval_pos.outputs, "Value")


def obtener_grupo_bordado():
    """Modificador 2: lee la malla deformada por Cloth, instancia puntadas 1:1 y crea la costura."""
    if GRUPO_BORDADO in bpy.data.node_groups:
        return bpy.data.node_groups[GRUPO_BORDADO]
    ng = bpy.data.node_groups.new(GRUPO_BORDADO, "GeometryNodeTree")
    ng.interface.new_socket(name="Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    ng.interface.new_socket(name="Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
    _crear_entradas(ng, [
        ("Puntadas ancho", "NodeSocketInt", 200, 1, None),
        ("Puntadas alto", "NodeSocketInt", 200, 1, None),
        ("Patrón", "NodeSocketImage", None, None, None),
        ("Ignorar fondo", "NodeSocketBool", False, None, None),
        ("Color de fondo", "NodeSocketColor", (1.0, 1.0, 1.0, 1.0), None, None),
        ("Grosor costura", "NodeSocketFloat", 0.0, 0.0, 'DISTANCE'),
        ("Color funda", "NodeSocketColor", HUESO, None, None),
        ("Radio hebra", "NodeSocketFloat", RADIO_LANA_EXTRA_FINA, 0.10, 'FACTOR'),
        ("Semilla", "NodeSocketInt", 0, 0, None),
    ])

    n, l = ng.nodes, ng.links
    e = n.new("NodeGroupInput").outputs
    salida = n.new("NodeGroupOutput")
    mats = obtener_materiales()
    cuerpo = e["Geometry"]
    W, H = e["Puntadas ancho"], e["Puntadas alto"]

    # 1. Separar caras del frente (es_frente > 0.5) y capturar normal, tangente U y tamaño local de celda.
    es_frente = _leer_atributo(ng, 'FLOAT', ATTR_FRENTE)
    sep_frente = n.new("GeometryNodeSeparateGeometry")
    sep_frente.domain = 'FACE'
    l.new(cuerpo, sep_frente.inputs["Geometry"])
    l.new(_cmp(ng, 'GREATER_THAN', es_frente, 0.5), sep_frente.inputs["Selection"])

    p0 = _pos_esquina_cara(ng, 0)
    p1 = _pos_esquina_cara(ng, 1)
    p2 = _pos_esquina_cara(ng, 2)
    p3 = _pos_esquina_cara(ng, 3)
    vec_u = _vm(ng, 'SCALE', _vm(ng, 'ADD', _vm(ng, 'SUBTRACT', p1, p0), _vm(ng, 'SUBTRACT', p2, p3)), escala=0.5)
    vec_v = _vm(ng, 'SCALE', _vm(ng, 'ADD', _vm(ng, 'SUBTRACT', p3, p0), _vm(ng, 'SUBTRACT', p2, p1)), escala=0.5)
    kx_local = _vm(ng, 'LENGTH', vec_u)
    ky_local = _vm(ng, 'LENGTH', vec_v)
    kz_local = _m(ng, 'MULTIPLY', _m(ng, 'ADD', kx_local, ky_local), 0.5)
    tam_celda = n.new("ShaderNodeCombineXYZ")
    l.new(kx_local, tam_celda.inputs["X"])
    l.new(ky_local, tam_celda.inputs["Y"])
    l.new(kz_local, tam_celda.inputs["Z"])

    frente_datos = _atributo(ng, sep_frente.outputs["Selection"], 'FACE', 'FLOAT_VECTOR', ATTR_NORMAL, n.new("GeometryNodeInputNormal").outputs["Normal"])
    frente_datos = _atributo(ng, frente_datos, 'FACE', 'FLOAT_VECTOR', ATTR_TANGENTE, vec_u)
    frente_datos = _atributo(ng, frente_datos, 'FACE', 'FLOAT_VECTOR', ATTR_CELDA, tam_celda.outputs[0])

    # 2. Convertir cada cara del frente a punto y muestrear el patrón en su UV anclado.
    puntos = n.new("GeometryNodeMeshToPoints")
    puntos.mode = 'FACES'
    l.new(frente_datos, puntos.inputs["Mesh"])

    sep_uv = n.new("ShaderNodeSeparateXYZ")
    l.new(_leer_atributo(ng, 'FLOAT_VECTOR', ATTR_UV), sep_uv.inputs[0])
    u, v = sep_uv.outputs["X"], sep_uv.outputs["Y"]
    coord = n.new("ShaderNodeCombineXYZ")
    l.new(_m(ng, 'DIVIDE', u, W), coord.inputs["X"])
    l.new(_m(ng, 'DIVIDE', v, H), coord.inputs["Y"])

    imagen = n.new("GeometryNodeImageTexture")
    imagen.interpolation = 'Closest'
    imagen.extension = 'CLIP'
    l.new(e["Patrón"], imagen.inputs["Image"])
    l.new(coord.outputs[0], imagen.inputs["Vector"])
    color = imagen.outputs["Color"]
    puntos_color = _atributo(ng, puntos.outputs["Points"], 'POINT', 'FLOAT_COLOR', ATTR_HILO, color)

    dist_fondo = _vm(ng, 'DISTANCE', color, e["Color de fondo"])
    es_fondo = _bool(ng, 'AND', e["Ignorar fondo"], _cmp(ng, 'LESS_THAN', dist_fondo, 0.05))
    seleccion = _bool(ng, 'AND', _cmp(ng, 'GREATER_EQUAL', u, 0.0), _cmp(ng, 'LESS_EQUAL', u, W))
    seleccion = _bool(ng, 'AND', seleccion, _cmp(ng, 'GREATER_EQUAL', v, 0.0))
    seleccion = _bool(ng, 'AND', seleccion, _cmp(ng, 'LESS_EQUAL', v, H))
    seleccion = _bool(ng, 'AND', seleccion, _cmp(ng, 'GREATER_THAN', imagen.outputs["Alpha"], 0.5))
    seleccion = _bool(ng, 'AND', seleccion, _bool(ng, 'NOT', es_fondo))

    # 3. Orientar Z a la normal y X a la tangente U de la tela, con remate limpio en el borde.
    alinear_z = n.new("FunctionNodeAlignRotationToVector")
    alinear_z.axis = 'Z'
    l.new(_leer_atributo(ng, 'FLOAT_VECTOR', ATTR_NORMAL), alinear_z.inputs["Vector"])

    alinear_x = n.new("FunctionNodeAlignRotationToVector")
    alinear_x.axis = 'X'
    if hasattr(alinear_x, "pivot_axis"):
        alinear_x.pivot_axis = 'Z'
    if "Rotation" in alinear_x.inputs:
        l.new(alinear_z.outputs[0], alinear_x.inputs["Rotation"])
    l.new(_leer_atributo(ng, 'FLOAT_VECTOR', ATTR_TANGENTE), alinear_x.inputs["Vector"])

    eje = n.new("FunctionNodeAxisAngleToRotation")
    eje.inputs["Axis"].default_value = (0.0, 0.0, 1.0)
    l.new(_azar(ng, -0.09, 0.09, e["Semilla"]), eje.inputs["Angle"])
    rotar = n.new("FunctionNodeRotateRotation")
    rotar.rotation_space = 'LOCAL'
    l.new(alinear_x.outputs[0], rotar.inputs["Rotation"])
    l.new(eje.outputs[0], rotar.inputs["Rotate By"])

    es_perimetro = _bool(ng, 'OR', _cmp(ng, 'LESS_THAN', u, 1.0), _cmp(ng, 'GREATER_THAN', u, _m(ng, 'SUBTRACT', W, 1.0)))
    es_perimetro = _bool(ng, 'OR', es_perimetro, _cmp(ng, 'LESS_THAN', v, 1.0))
    es_perimetro = _bool(ng, 'OR', es_perimetro, _cmp(ng, 'GREATER_THAN', v, _m(ng, 'SUBTRACT', H, 1.0)))
    factor_borde = _interruptor(ng, es_perimetro, 1.0, 0.86)

    celda_attr = _leer_atributo(ng, 'FLOAT_VECTOR', ATTR_CELDA)
    factor_escala = _m(ng, 'MULTIPLY', _azar(ng, 0.98, 1.07, _m(ng, 'ADD', e["Semilla"], 1.0)), factor_borde)
    escala = _vm(ng, 'SCALE', celda_attr, escala=factor_escala)

    puntadas = n.new("GeometryNodeInstanceOnPoints")
    l.new(puntos_color, puntadas.inputs["Points"])
    l.new(seleccion, puntadas.inputs["Selection"])
    l.new(_cruz(ng, mats["hilo"], e["Radio hebra"]), puntadas.inputs["Instance"])
    l.new(rotar.outputs[0], puntadas.inputs["Rotation"])
    l.new(escala, puntadas.inputs["Scale"])

    jitter_vec = n.new("ShaderNodeCombineXYZ")
    l.new(_azar(ng, -0.03, 0.03, _m(ng, 'ADD', e["Semilla"], 2.0)), jitter_vec.inputs["X"])
    l.new(_azar(ng, -0.03, 0.03, _m(ng, 'ADD', e["Semilla"], 3.0)), jitter_vec.inputs["Y"])
    l.new(_azar(ng, -0.03, 0.03, _m(ng, 'ADD', e["Semilla"], 4.0)), jitter_vec.inputs["Z"])
    jitter_escalado = _vm(ng, 'MULTIPLY', jitter_vec.outputs[0], celda_attr)

    mover_inst = n.new("GeometryNodeTranslateInstances")
    mover_inst.inputs["Local Space"].default_value = True
    l.new(puntadas.outputs[0], mover_inst.inputs["Instances"])
    l.new(jitter_escalado, mover_inst.inputs["Translation"])

    # 4. Costura / ribete perimetral (solo si Grosor costura > 0).
    es_borde = _bool(ng, 'AND',
                     _cmp(ng, 'GREATER_THAN', es_frente, 0.1),
                     _cmp(ng, 'LESS_THAN', es_frente, 0.9))
    sep_borde = n.new("GeometryNodeSeparateGeometry")
    sep_borde.domain = 'EDGE'
    l.new(cuerpo, sep_borde.inputs["Geometry"])
    l.new(es_borde, sep_borde.inputs["Selection"])

    a_curva = n.new("GeometryNodeMeshToCurve")
    l.new(sep_borde.outputs["Selection"], a_curva.inputs["Mesh"])
    perfil_costura = n.new("GeometryNodeCurvePrimitiveCircle")
    perfil_costura.inputs["Resolution"].default_value = 8
    l.new(e["Grosor costura"], perfil_costura.inputs["Radius"])

    tubo_costura = n.new("GeometryNodeCurveToMesh")
    tubo_costura.inputs["Fill Caps"].default_value = False
    l.new(a_curva.outputs["Curve"], tubo_costura.inputs["Curve"])
    l.new(perfil_costura.outputs["Curve"], tubo_costura.inputs["Profile Curve"])

    suave_costura = n.new("GeometryNodeSetShadeSmooth")
    suave_costura.domain = 'FACE'
    suave_costura.inputs["Shade Smooth"].default_value = True
    l.new(tubo_costura.outputs["Mesh"], suave_costura.inputs["Mesh"])
    costura = _atributo(ng, suave_costura.outputs[0], 'FACE', 'FLOAT_COLOR', ATTR_TELA, e["Color funda"])
    costura = _set_material(ng, costura, mats["funda"])
    costura_final = _interruptor(ng, _cmp(ng, 'GREATER_THAN', e["Grosor costura"], 0.00001), None, costura, tipo='GEOMETRY')

    # 5. Unir funda deformada + costura (si aplica) + instancias de puntadas.
    todo = n.new("GeometryNodeJoinGeometry")
    l.new(cuerpo, todo.inputs[0])
    l.new(costura_final, todo.inputs[0])
    l.new(mover_inst.outputs[0], todo.inputs[0])
    l.new(todo.outputs[0], salida.inputs[0])
    return ng


def tamano_puntada_mm(ancho_cm, alto_cm, w, h):
    """Tamaño de la cruz en milímetros: la dimensión más justa del patrón."""
    return 10.0 * min(ancho_cm / w, alto_cm / h)


def _fijar_entradas(mod, grupo, valores):
    for item in grupo.interface.items_tree:
        if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.name in valores:
            getattr(mod.properties.inputs, item.identifier).value = valores[item.name]


def _set_si_existe(obj, attr, val):
    if hasattr(obj, attr):
        setattr(obj, attr, val)


def _configurar_cloth(mod_cloth, activo, mullido_pct=50.0, num_vertices=40000):
    t = max(0.0, min(1.0, mullido_pct / 100.0))
    # Peso total constante (~550 g) sin importar la densidad de puntadas, con baja resistencia del aire para caer rápido.
    masa_vertice = min(0.002, max(0.00002, 0.55 / max(1, num_vertices)))

    s = mod_cloth.settings
    _set_si_existe(s, "quality", 6)
    _set_si_existe(s, "mass", masa_vertice)
    _set_si_existe(s, "air_damping", 0.08)
    _set_si_existe(s, "tension_stiffness", 45.0 - 15.0 * t)
    _set_si_existe(s, "compression_stiffness", 45.0 - 15.0 * t)
    _set_si_existe(s, "shear_stiffness", 25.0 - 10.0 * t)
    _set_si_existe(s, "bending_stiffness", 8.0 - 6.5 * t)
    _set_si_existe(s, "bending_damping", 1.5)

    _set_si_existe(s, "use_internal_springs", False)

    _set_si_existe(s, "use_pressure", True)
    _set_si_existe(s, "uniform_pressure_force", 3.6 - 1.2 * t)
    _set_si_existe(s, "use_pressure_volume", False)
    _set_si_existe(s, "pressure_factor", 1.0)

    c = mod_cloth.collision_settings
    _set_si_existe(c, "use_collision", True)
    _set_si_existe(c, "use_self_collision", False)
    _set_si_existe(c, "distance_min", 0.003)
    _set_si_existe(c, "friction", 20.0)

    mod_cloth.show_viewport = activo
    mod_cloth.show_render = activo


def crear_cojin(context):
    ajustes = context.scene.cojin_punto_cruz
    imagen = ajustes.imagen
    if imagen is None or imagen.size[0] == 0 or imagen.size[1] == 0:
        raise ValueError("Elige primero la imagen del patrón")
    mm = tamano_puntada_mm(ajustes.ancho, ajustes.alto, imagen.size[0], imagen.size[1])
    if mm < PUNTADA_MINIMA_MM:
        raise ValueError(
            f"Con este patrón la cruz saldría de {_cm(mm)} cm ({_mm(mm)} mm) y el mínimo es 0,15 cm (1,5 mm). "
            "Usa un patrón con menos píxeles o un cojín más grande."
        )
    if imagen.packed_file is None:
        imagen.pack()

    patron = _patron_activo(ajustes)
    grupo_bordado = obtener_grupo_bordado()

    malla = bpy.data.meshes.new(OBJETO)
    _construir_malla_cojin(malla, ajustes, imagen.size[0], imagen.size[1])

    ob = bpy.data.objects.new(OBJETO, malla)
    ob.location = context.scene.cursor.location
    context.scene.collection.objects.link(ob)

    # 1. Física Cloth directamente sobre la malla real del cojín
    mod_fisica = ob.modifiers.new(MOD_FISICA, 'CLOTH')
    _configurar_cloth(mod_fisica, ajustes.usar_fisica, ajustes.mullido, len(malla.vertices))

    # 2. Bordado instanciado 1:1 sobre la malla deformada por Cloth
    mod_bordado = ob.modifiers.new(MOD_BORDADO, 'NODES')
    mod_bordado.node_group = grupo_bordado
    _fijar_entradas(mod_bordado, grupo_bordado, {
        "Puntadas ancho": imagen.size[0],
        "Puntadas alto": imagen.size[1],
        "Patrón": patron,
        "Ignorar fondo": ajustes.ignorar_fondo,
        "Color de fondo": ajustes.color_fondo,
        "Grosor costura": ajustes.grosor_costura / 1000.0,
        "Color funda": ajustes.color_funda,
        "Radio hebra": _radio_lana(ajustes.tipo_lana),
        "Semilla": 0,
    })

    for o in list(context.selected_objects):
        o.select_set(False)
    ob.select_set(True)
    context.view_layer.objects.active = ob
    return ob


def _actualizar_malla_base(self, context):
    ob = context.active_object
    if ob is not None and MOD_FISICA in ob.modifiers and isinstance(ob.data, bpy.types.Mesh):
        img = self.imagen
        if img is not None and img.size[0] > 0 and img.size[1] > 0:
            _construir_malla_cojin(ob.data, self, img.size[0], img.size[1])
            _configurar_cloth(ob.modifiers[MOD_FISICA], self.usar_fisica, self.mullido, len(ob.data.vertices))
            if MOD_BORDADO in ob.modifiers:
                mod_b = ob.modifiers[MOD_BORDADO]
                if mod_b.node_group is not None:
                    _fijar_entradas(mod_b, mod_b.node_group, {
                        "Puntadas ancho": img.size[0],
                        "Puntadas alto": img.size[1],
                        "Patrón": _patron_activo(self),
                    })
            ob.update_tag()


def _actualizar_fisica(self, context):
    ob = context.active_object
    if ob is not None and MOD_FISICA in ob.modifiers:
        num_verts = len(ob.data.vertices) if isinstance(ob.data, bpy.types.Mesh) else 40000
        _configurar_cloth(ob.modifiers[MOD_FISICA], self.usar_fisica, self.mullido, num_verts)


def _actualizar_tipo_lana(self, context):
    ob = context.active_object
    if ob is not None and MOD_BORDADO in ob.modifiers:
        mod = ob.modifiers[MOD_BORDADO]
        if mod.node_group is not None:
            _fijar_entradas(mod, mod.node_group, {"Radio hebra": _radio_lana(self.tipo_lana)})


def _actualizar_costura(self, context):
    ob = context.active_object
    if ob is not None and MOD_BORDADO in ob.modifiers:
        mod = ob.modifiers[MOD_BORDADO]
        if mod.node_group is not None:
            _fijar_entradas(mod, mod.node_group, {"Grosor costura": self.grosor_costura / 1000.0})


def _actualizar_patron(self, context):
    ob = context.active_object
    if ob is not None and MOD_BORDADO in ob.modifiers:
        mod = ob.modifiers[MOD_BORDADO]
        if mod.node_group is not None and self.imagen is not None:
            _fijar_entradas(mod, mod.node_group, {"Patrón": _patron_activo(self)})
            ob.update_tag()


class CojinAjustes(PropertyGroup):
    ancho: FloatProperty(name="Ancho (cm)", default=40.0, min=5.0, max=300.0, update=_actualizar_malla_base)
    alto: FloatProperty(name="Alto (cm)", default=40.0, min=5.0, max=300.0, update=_actualizar_malla_base)
    grosor: FloatProperty(name="Grosor (cm)", default=18.0, min=2.0, max=60.0, update=_actualizar_malla_base)
    grosor_costura: FloatProperty(
        name="Costura borde (mm)",
        default=0.0,
        min=0.0,
        max=15.0,
        update=_actualizar_costura,
        description="0 = costura plana sin ribete; sube el valor si quieres cordón en el borde",
    )
    tipo_lana: EnumProperty(
        name="Tipo de lana",
        description="Calibre de la hebra según el tamaño objetivo de la cruz",
        items=[
            ('EXTRA_FINA', "Extra fina / macro (~0,20 cm)", "Hebra fina para cruces de ~0,20 cm (2 mm) y primeros planos"),
            ('FINA', "Lana fina (~0,30 cm)", "Hebra tupida para cruces de ~0,30 cm (3 mm)"),
            ('GRUESA', "Lana gruesa (~0,50 cm)", "Hebra gruesa para cruces de ~0,50 cm (5 mm)"),
        ],
        default='EXTRA_FINA',
        update=_actualizar_tipo_lana,
    )
    imagen: PointerProperty(name="Patrón", type=Image, update=_actualizar_malla_base)
    limpiar_bordes: BoolProperty(
        name="Sin mezcla entre colores",
        default=True,
        update=_actualizar_patron,
        description="Elimina las franjas intermedias de borde para que cada isla de color quede pura",
    )
    max_colores: IntProperty(
        name="Colores de hilo",
        default=16,
        min=2,
        max=64,
        update=_actualizar_patron,
        description="Cantidad máxima de tonos puros de lana al limpiar los bordes",
    )
    color_esterilla: FloatVectorProperty(
        name="Color esterilla", subtype='COLOR', size=4, min=0.0, max=1.0, default=ESTERILLA, update=_actualizar_malla_base
    )
    color_funda: FloatVectorProperty(
        name="Color funda", subtype='COLOR', size=4, min=0.0, max=1.0, default=HUESO, update=_actualizar_malla_base
    )
    ignorar_fondo: BoolProperty(name="Ignorar fondo", default=False)
    color_fondo: FloatVectorProperty(name="Color de fondo", subtype='COLOR', size=4, min=0.0, max=1.0, default=(1.0, 1.0, 1.0, 1.0))
    frente_abultado: BoolProperty(name="Frente abultado", default=True, update=_actualizar_malla_base)
    usar_fisica: BoolProperty(
        name="Simular física (Cloth)",
        default=True,
        update=_actualizar_fisica,
        description="Simula el cojín con pliegues blandos y relleno al reproducir la línea de tiempo",
    )
    mullido: FloatProperty(
        name="Mullido",
        default=50.0,
        min=0.0,
        max=100.0,
        subtype='PERCENTAGE',
        update=_actualizar_fisica,
        description="Qué tan blando es el relleno (más alto = más caída y pliegues)",
    )


class COJIN_OT_crear(Operator):
    bl_idname = "cojin.crear"
    bl_label = "Crear cojín"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        try:
            crear_cojin(context)
        except ValueError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        return {'FINISHED'}


class COJIN_OT_congelar_pose(Operator):
    bl_idname = "cojin.congelar_pose"
    bl_label = "Congelar pose (aplicar física)"
    bl_description = "Fija la forma deformada actual y elimina la simulación para acelerar la escena"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        ob = context.active_object
        return ob is not None and MOD_FISICA in ob.modifiers

    def execute(self, context):
        ob = context.active_object
        if MOD_FISICA in ob.modifiers:
            bpy.ops.object.modifier_apply(modifier=MOD_FISICA)
        self.report({'INFO'}, "Pose congelada: la física se aplicó y el bordado sigue activo")
        return {'FINISHED'}


class COJIN_OT_cargar_patron(Operator, ImportHelper):
    bl_idname = "cojin.cargar_patron"
    bl_label = "Cargar patrón"
    bl_description = "Elige la imagen del patrón (PNG, JPG, WebP…); cada píxel será una puntada"
    bl_options = {'REGISTER', 'UNDO'}

    filename_ext = ".png"
    filter_glob: bpy.props.StringProperty(
        default="*.png;*.jpg;*.jpeg;*.webp;*.bmp;*.tga;*.tif;*.tiff",
        options={'HIDDEN'},
    )

    def execute(self, context):
        imagen = bpy.data.images.load(self.filepath, check_existing=True)
        if imagen.packed_file is None:
            imagen.pack()
        context.scene.cojin_punto_cruz.imagen = imagen
        self.report({'INFO'}, f"Patrón cargado: {imagen.name} ({imagen.size[0]} × {imagen.size[1]})")
        return {'FINISHED'}


class COJIN_PT_panel(Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Cojín"
    bl_label = "Cojín punto cruz"

    def draw(self, context):
        ajustes = context.scene.cojin_punto_cruz
        columna = self.layout.column(align=True)
        columna.prop(ajustes, "ancho")
        columna.prop(ajustes, "alto")
        columna.prop(ajustes, "grosor")
        columna.prop(ajustes, "grosor_costura")

        self.layout.prop(ajustes, "tipo_lana")
        objetivo_mm = _objetivo_mm(ajustes.tipo_lana)
        ideal_w = max(1, round((ajustes.ancho * 10.0) / objetivo_mm))
        ideal_h = max(1, round((ajustes.alto * 10.0) / objetivo_mm))
        self.layout.label(text=f"Patrón ideal ({_cm(objetivo_mm)} cm): {ideal_w} × {ideal_h} px", icon='GRID')

        fila = self.layout.row(align=True)
        fila.operator("cojin.cargar_patron", icon='FILEBROWSER')
        fila.label(text=ajustes.imagen.name if ajustes.imagen else "Sin patrón")

        self.layout.prop(ajustes, "limpiar_bordes")
        if ajustes.limpiar_bordes:
            self.layout.prop(ajustes, "max_colores")

        self.layout.prop(ajustes, "color_esterilla")
        self.layout.prop(ajustes, "color_funda")
        self.layout.prop(ajustes, "frente_abultado")
        self.layout.prop(ajustes, "ignorar_fondo")
        if ajustes.ignorar_fondo:
            self.layout.prop(ajustes, "color_fondo")

        self.layout.prop(ajustes, "usar_fisica")
        if ajustes.usar_fisica:
            self.layout.prop(ajustes, "mullido")
            self.layout.label(text="Apaga el monitor de Cojín Bordado al simular", icon='INFO')
            ob = context.active_object
            if ob is not None and MOD_FISICA in ob.modifiers:
                self.layout.operator("cojin.congelar_pose", icon='FREEZE')

        imagen = ajustes.imagen
        puntada_valida = True
        if imagen is not None and imagen.size[0] > 0 and imagen.size[1] > 0:
            mm = tamano_puntada_mm(ajustes.ancho, ajustes.alto, imagen.size[0], imagen.size[1])
            if mm < PUNTADA_MINIMA_MM:
                puntada_valida = False
                self.layout.label(text=f"Cruz: {_cm(mm)} cm (mínimo 0,15 cm)", icon='ERROR')
            else:
                self.layout.label(text=f"Cruz: {_cm(mm)} cm ({_mm(mm)} mm) · {imagen.size[0]}×{imagen.size[1]}")

        fila_crear = self.layout.row()
        fila_crear.enabled = puntada_valida
        fila_crear.operator("cojin.crear", icon='ADD')


CLASES = (
    CojinAjustes,
    COJIN_OT_crear,
    COJIN_OT_congelar_pose,
    COJIN_OT_cargar_patron,
    COJIN_PT_panel,
)


def register():
    for clase in CLASES:
        bpy.utils.register_class(clase)
    bpy.types.Scene.cojin_punto_cruz = PointerProperty(type=CojinAjustes)


def unregister():
    del bpy.types.Scene.cojin_punto_cruz
    for clase in reversed(CLASES):
        bpy.utils.unregister_class(clase)