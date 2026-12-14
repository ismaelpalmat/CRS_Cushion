"""CRS_Cushion: Blender 5.3 add-on.

Generates custom cross-stitch cushions with a lightweight physics proxy +
Surface Deform, built-in physics presets, pure color-island separation, and realistic wool embroidery.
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
    "name": "CRS_Cushion",
    "author": "Ismael Palma",
    "version": (1, 22, 0),
    "blender": (5, 3, 0),
    "location": "3D Viewport > Sidebar > Cushion",
    "description": "Generate custom cross-stitch cushions with wool embroidery and one-click physics presets",
    "category": "Add Mesh",
}

GROUP_EMBROIDERY = "Cushion Embroidery v2"
MOD_DEFORM = "Proxy Deform"
MOD_PHYSICS = "Cloth Physics"
MOD_EMBROIDERY = "Cushion Embroidery"
OBJECT_NAME = "CRS_Cushion"
PROXY_OBJECT_NAME = "CRS_Cushion [Proxy]"
PROP_IS_PROXY = "crs_is_proxy"

ATTR_UV = "stitch_uv"
ATTR_FRONT = "is_front"
ATTR_FABRIC = "fabric_color"
ATTR_THREAD = "thread_color"
ATTR_FACE_NORMAL = "face_normal"
ATTR_TANGENT = "tangent_u"
ATTR_CELL = "cell_size"

BONE = (0.85, 0.77, 0.60, 1.0)
CANVAS = (0.92, 0.92, 0.87, 1.0)

MIN_STITCH_MM = 1.5
EXTRA_FINE_STITCH_MM = 2.0
FINE_STITCH_MM = 3.0
COARSE_STITCH_MM = 5.0

WOOL_RADIUS_EXTRA_FINE = 0.32
WOOL_RADIUS_FINE = 0.34
WOOL_RADIUS_COARSE = 0.39

PROXY_TARGET_SIDE = 30

PHYSICS_PRESETS = {
    'PLUSH': {
        "plumpness": 50.0,
        "quality": 6,
        "total_mass": 0.60,
        "air_damping": 0.08,
        "tension": 42.0,
        "compression": 42.0,
        "shear": 22.0,
        "bending": 5.5,
        "damping": 2.0,
        "bending_damping": 1.8,
        "pressure": 3.2,
        "col_quality": 4,
        "distance_min": 0.0045,
        "friction": 28.0,
    },
    'FIRM': {
        "plumpness": 20.0,
        "quality": 6,
        "total_mass": 0.70,
        "air_damping": 0.08,
        "tension": 60.0,
        "compression": 60.0,
        "shear": 35.0,
        "bending": 11.0,
        "damping": 2.5,
        "bending_damping": 2.5,
        "pressure": 4.0,
        "col_quality": 4,
        "distance_min": 0.0045,
        "friction": 30.0,
    },
    'SOFT_DOWN': {
        "plumpness": 80.0,
        "quality": 7,
        "total_mass": 0.55,
        "air_damping": 0.10,
        "tension": 30.0,
        "compression": 30.0,
        "shear": 15.0,
        "bending": 2.2,
        "damping": 1.8,
        "bending_damping": 1.2,
        "pressure": 2.3,
        "col_quality": 5,
        "distance_min": 0.0045,
        "friction": 25.0,
    },
    'FLOOR': {
        "plumpness": 35.0,
        "quality": 7,
        "total_mass": 1.25,
        "air_damping": 0.06,
        "tension": 55.0,
        "compression": 55.0,
        "shear": 30.0,
        "bending": 8.5,
        "damping": 3.0,
        "bending_damping": 2.5,
        "pressure": 3.8,
        "col_quality": 5,
        "distance_min": 0.005,
        "friction": 40.0,
    },
}

_UPDATING_PRESET = False


def _mm(value):
    return f"{value:.1f}"


def _cm(value_mm):
    return f"{value_mm / 10.0:.2f}"


def _target_mm(wool_type):
    if wool_type == 'EXTRA_FINA':
        return EXTRA_FINE_STITCH_MM
    if wool_type == 'GRUESA':
        return COARSE_STITCH_MM
    return FINE_STITCH_MM


def _wool_radius(wool_type):
    if wool_type == 'EXTRA_FINA':
        return WOOL_RADIUS_EXTRA_FINE
    if wool_type == 'GRUESA':
        return WOOL_RADIUS_COARSE
    return WOOL_RADIUS_FINE


def _clean_pattern(image, max_colors=16):
    """Extract pure core colors from each color island and remove softened 2D transitions."""
    w, h = image.size[0], image.size[1]
    if w < 5 or h < 5:
        return image

    if len(image.pixels) == 0:
        image.reload()
    if len(image.pixels) == 0:
        return image

    data = np.array(image.pixels[:], dtype=np.float32).reshape((h, w, 4))
    rgb = data[:, :, :3].copy()
    alpha = data[:, :, 3]
    opaque = alpha > 0.5
    if not np.any(opaque):
        return image

    # 1. Detect uniform interior pixels (flat 3x3) to sample only pure yarn tones.
    pad_rgb = np.pad(rgb, ((1, 1), (1, 1), (0, 0)), mode='edge')
    pad_opaque = np.pad(opaque, 1, constant_values=False)
    blocks_rgb = [pad_rgb[dy:dy + h, dx:dx + w] for dy in range(3) for dx in range(3)]
    blocks_opaque = [pad_opaque[dy:dy + h, dx:dx + w] for dy in range(3) for dx in range(3)]
    all_opaque_3x3 = np.all(blocks_opaque, axis=0)
    range_3x3 = np.max(blocks_rgb, axis=0) - np.min(blocks_rgb, axis=0)
    is_interior = all_opaque_3x3 & (np.max(range_3x3, axis=-1) < 0.045)

    samples = rgb[is_interior] if np.count_nonzero(is_interior) >= 8 else rgb[opaque]

    # 2. Cluster by interior-island mode (largest first) without inventing intermediate tones.
    bucket_ids = np.round(samples * 44.0).astype(np.int32)
    _, inv, bucket_counts = np.unique(bucket_ids, axis=0, return_inverse=True, return_counts=True)
    order = np.argsort(-bucket_counts)

    centers = []
    for bucket_idx in order:
        bucket_color = samples[inv == bucket_idx].mean(axis=0)
        if not centers:
            centers.append(bucket_color)
            continue
        dists = np.sqrt(np.sum((np.array(centers) - bucket_color) ** 2, axis=-1))
        if np.min(dists) > 0.07 and len(centers) < max_colors:
            centers.append(bucket_color)

    palette = np.array(centers, dtype=np.float32)

    # Snap each color to the exact median of its island's interior pixels.
    d2_int = np.sum((samples[:, None, :] - palette[None, :, :]) ** 2, axis=-1)
    label_int = np.argmin(d2_int, axis=-1)
    for k in range(palette.shape[0]):
        group = samples[label_int == k]
        if group.shape[0] > 0:
            palette[k] = np.median(group, axis=0)

    labels = np.full((h, w), -1, dtype=np.int32)
    d2_all = np.sum((rgb[opaque][:, None, :] - palette[None, :, :]) ** 2, axis=-1)
    labels[opaque] = np.argmin(d2_all, axis=-1)

    total_k = palette.shape[0]
    yy, xx = np.indices((h, w))

    # 3. Remove 1, 2 and 3 pixel transition bands between islands using a 5x5 neighborhood.
    for _ in range(6):
        pad5 = np.pad(labels, 2, constant_values=-1)
        neighbors5 = np.stack([
            pad5[dy:dy + h, dx:dx + w]
            for dy in range(5)
            for dx in range(5)
            if not (dy == 2 and dx == 2)
        ], axis=-1)

        counts5 = np.zeros((h, w, total_k), dtype=np.int16)
        for k in range(total_k):
            counts5[:, :, k] = np.sum(neighbors5 == k, axis=-1)

        safe_label = np.maximum(labels, 0)
        own5 = 1 + counts5[yy, xx, safe_label]

        other_counts = counts5.copy()
        other_counts[opaque, safe_label[opaque]] = -1
        a = np.argmax(other_counts, axis=-1)
        count_a = other_counts[yy, xx, a]

        other_counts[yy, xx, a] = -1
        b = np.argmax(other_counts, axis=-1)
        count_b = other_counts[yy, xx, b]

        is_ribbon = opaque & (own5 <= 11) & (count_a >= 3) & (count_b >= 3)
        col_c = palette[safe_label]
        col_a = palette[a]
        col_b = palette[b]
        ab = col_b - col_a
        len2 = np.sum(ab * ab, axis=-1)
        t = np.sum((col_c - col_a) * ab, axis=-1) / np.maximum(len2, 1e-6)
        proj = col_a + t[..., None] * ab
        line_dist = np.sqrt(np.sum((col_c - proj) ** 2, axis=-1))

        is_blend = is_ribbon & (len2 > 1e-4) & (t > 0.03) & (t < 0.97) & (line_dist < 0.22)
        wins_a = (count_a > count_b) | ((count_a == count_b) & (t < 0.5))
        replacement = np.where(wins_a, a, b)

        updated = np.where(is_blend, replacement, labels)
        if np.array_equal(updated, labels):
            break
        labels = updated

    # 4. Clean stray 1-pixel specks using a 3x3 neighborhood.
    for _ in range(2):
        pad3 = np.pad(labels, 1, constant_values=-1)
        neighbors3 = np.stack([
            pad3[:-2, :-2], pad3[:-2, 1:-1], pad3[:-2, 2:],
            pad3[1:-1, :-2],                  pad3[1:-1, 2:],
            pad3[2:, :-2],  pad3[2:, 1:-1],  pad3[2:, 2:],
        ], axis=-1)
        counts3 = np.zeros((h, w, total_k), dtype=np.int16)
        for k in range(total_k):
            counts3[:, :, k] = np.sum(neighbors3 == k, axis=-1)
        safe_label = np.maximum(labels, 0)
        own3 = 1 + counts3[yy, xx, safe_label]
        counts3[opaque, safe_label[opaque]] = -1
        a3 = np.argmax(counts3, axis=-1)
        count_a3 = counts3[yy, xx, a3]
        is_speck = opaque & (own3 == 1) & (count_a3 >= 5)
        if not np.any(is_speck):
            break
        labels = np.where(is_speck, a3, labels)

    rgb[opaque] = palette[labels[opaque]]

    clean_name = f"{image.name} [clean]"
    clean_img = bpy.data.images.get(clean_name)
    if clean_img is None or clean_img.size[0] != w or clean_img.size[1] != h:
        if clean_img is not None:
            bpy.data.images.remove(clean_img)
        clean_img = bpy.data.images.new(clean_name, width=w, height=h, alpha=True)
    clean_img.colorspace_settings.name = image.colorspace_settings.name

    output = np.concatenate([rgb, alpha[:, :, None]], axis=-1)
    clean_img.pixels.foreach_set(output.ravel())
    clean_img.update()
    clean_img.pack()
    return clean_img


def _active_pattern(settings):
    image = settings.image
    if image is None:
        return None
    if settings.clean_edges:
        return _clean_pattern(image, settings.max_colors)
    return image


def _socket(sockets, name):
    """First enabled socket with this name (polymorphic nodes repeat names)."""
    return next(s for s in sockets if s.name == name and s.enabled)


def _set_socket(node, name, value):
    if name in node.inputs:
        node.inputs[name].default_value = value


def _m(tree, op, a, b=None, c=None):
    """Math node; returns its output. a, b and c are numbers or sockets."""
    n = tree.nodes.new("ShaderNodeMath")
    n.operation = op
    for i, x in enumerate((a, b, c)):
        if x is None:
            continue
        if isinstance(x, (int, float)):
            n.inputs[i].default_value = x
        else:
            tree.links.new(x, n.inputs[i])
    return n.outputs[0]


def _vm(tree, op, a, b=None, scale=None):
    """Vector Math node; returns its first enabled output."""
    n = tree.nodes.new("ShaderNodeVectorMath")
    n.operation = op
    if a is not None:
        if isinstance(a, tuple):
            n.inputs[0].default_value = a
        else:
            tree.links.new(a, n.inputs[0])
    if b is not None:
        if isinstance(b, tuple):
            n.inputs[1].default_value = b
        else:
            tree.links.new(b, n.inputs[1])
    if scale is not None:
        if isinstance(scale, (int, float)):
            n.inputs["Scale"].default_value = scale
        else:
            tree.links.new(scale, n.inputs["Scale"])
    return next(s for s in n.outputs if s.enabled)


def _bool(tree, op, a, b=None):
    n = tree.nodes.new("FunctionNodeBooleanMath")
    n.operation = op
    tree.links.new(a, n.inputs[0])
    if b is not None:
        tree.links.new(b, n.inputs[1])
    return n.outputs[0]


def _cmp(tree, op, a, b):
    n = tree.nodes.new("FunctionNodeCompare")
    n.data_type = 'FLOAT'
    n.operation = op
    for socket, x in ((_socket(n.inputs, "A"), a), (_socket(n.inputs, "B"), b)):
        if isinstance(x, (int, float)):
            socket.default_value = x
        else:
            tree.links.new(x, socket)
    return n.outputs[0]


def _random(tree, minimum, maximum, seed):
    n = tree.nodes.new("FunctionNodeRandomValue")
    n.data_type = 'FLOAT'
    _socket(n.inputs, "Min").default_value = minimum
    _socket(n.inputs, "Max").default_value = maximum
    if isinstance(seed, (int, float)):
        n.inputs["Seed"].default_value = int(seed)
    else:
        tree.links.new(seed, n.inputs["Seed"])
    return _socket(n.outputs, "Value")


def _switch(tree, condition, false_value, true_value, kind='FLOAT'):
    n = tree.nodes.new("GeometryNodeSwitch")
    n.input_type = kind
    tree.links.new(condition, n.inputs["Switch"])
    for socket, value in ((_socket(n.inputs, "False"), false_value), (_socket(n.inputs, "True"), true_value)):
        if value is None:
            continue
        if isinstance(value, (int, float)):
            socket.default_value = value
        else:
            tree.links.new(value, socket)
    return _socket(n.outputs, "Output")


def _store_attr(tree, geo, domain, kind, name, value):
    n = tree.nodes.new("GeometryNodeStoreNamedAttribute")
    n.domain = domain
    n.data_type = kind
    n.inputs["Name"].default_value = name
    tree.links.new(geo, n.inputs["Geometry"])
    if isinstance(value, (int, float, bool)):
        _socket(n.inputs, "Value").default_value = value
    else:
        tree.links.new(value, _socket(n.inputs, "Value"))
    return n.outputs[0]


def _read_attr(tree, kind, name):
    n = tree.nodes.new("GeometryNodeInputNamedAttribute")
    n.data_type = kind
    n.inputs["Name"].default_value = name
    return n.outputs["Attribute"]


def _set_material(tree, geo, mat):
    n = tree.nodes.new("GeometryNodeSetMaterial")
    n.inputs["Material"].default_value = mat
    tree.links.new(geo, n.inputs["Geometry"])
    return n.outputs[0]


def _create_material(name, build):
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name)
        if mat.node_tree is None:
            mat.use_nodes = True
        build(mat.node_tree)
    return mat


def _base_material(tree):
    """Principled BSDF connected to the output; returns the BSDF."""
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    bsdf = tree.nodes.new("ShaderNodeBsdfPrincipled")
    tree.links.new(bsdf.outputs["BSDF"], output.inputs["Surface"])
    return bsdf


def _material_attr(tree, name, kind):
    n = tree.nodes.new("ShaderNodeAttribute")
    n.attribute_type = kind
    n.attribute_name = name
    return n


def _canvas_nodes(tree):
    bsdf = _base_material(tree)
    _set_socket(bsdf, "Roughness", 0.92)
    _set_socket(bsdf, "Sheen Weight", 0.10)
    fabric_color = _material_attr(tree, ATTR_FABRIC, 'GEOMETRY').outputs["Color"]
    shadow = _vm(tree, 'SCALE', fabric_color, scale=0.18)
    tree.links.new(shadow, bsdf.inputs["Base Color"])


def _backing_nodes(tree):
    bsdf = _base_material(tree)
    _set_socket(bsdf, "Roughness", 0.85)
    _set_socket(bsdf, "Sheen Weight", 0.35)
    tree.links.new(_material_attr(tree, ATTR_FABRIC, 'GEOMETRY').outputs["Color"], bsdf.inputs["Base Color"])
    noise = tree.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 900.0
    bump = tree.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.15
    bump.inputs["Distance"].default_value = 0.0002
    tree.links.new(noise.outputs["Factor"], bump.inputs["Height"])
    tree.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])


def _thread_nodes(tree):
    bsdf = _base_material(tree)
    _set_socket(bsdf, "Sheen Weight", 1.0)
    _set_socket(bsdf, "Sheen Roughness", 0.65)
    _set_socket(bsdf, "Subsurface Weight", 0.16)

    color = _material_attr(tree, ATTR_THREAD, 'INSTANCER').outputs["Color"]
    azar = tree.nodes.new("ShaderNodeObjectInfo").outputs["Random"]
    variacion = _vm(tree, 'SCALE', color, scale=_m(tree, 'ADD', 0.94, _m(tree, 'MULTIPLY', azar, 0.12)))

    ao = tree.nodes.new("ShaderNodeAmbientOcclusion")
    ao.samples = 8
    _socket(ao.inputs, "Distance").default_value = 0.0022
    factor_ao = _m(tree, 'POWER', _socket(ao.outputs, "AO"), 1.35)
    color_final = _vm(tree, 'SCALE', variacion, scale=factor_ao)

    tree.links.new(color_final, bsdf.inputs["Base Color"])
    _set_socket(bsdf, "Sheen Tint", (1.0, 1.0, 1.0, 1.0))
    if "Sheen Tint" in bsdf.inputs:
        tree.links.new(color, bsdf.inputs["Sheen Tint"])

    coord = tree.nodes.new("ShaderNodeTexCoord").outputs["Object"]
    waves = tree.nodes.new("ShaderNodeTexWave")
    waves.wave_type = 'BANDS'
    waves.bands_direction = 'DIAGONAL'
    waves.wave_profile = 'SIN'
    waves.inputs["Scale"].default_value = 18.0
    waves.inputs["Distortion"].default_value = 2.0
    waves.inputs["Detail"].default_value = 2.0
    tree.links.new(coord, waves.inputs["Vector"])

    fiber = tree.nodes.new("ShaderNodeTexNoise")
    fiber.inputs["Scale"].default_value = 95.0
    fiber.inputs["Detail"].default_value = 5.0
    tree.links.new(coord, fiber.inputs["Vector"])

    roughness = _m(tree, 'MULTIPLY_ADD', fiber.outputs["Fac"], 0.16, 0.78)
    tree.links.new(roughness, bsdf.inputs["Roughness"])

    height = _m(tree, 'MULTIPLY_ADD', waves.outputs["Fac"], 0.65, _m(tree, 'MULTIPLY', fiber.outputs["Fac"], 0.35))
    bump_tex = tree.nodes.new("ShaderNodeBump")
    bump_tex.inputs["Strength"].default_value = 0.62
    bump_tex.inputs["Distance"].default_value = 0.0002
    tree.links.new(height, bump_tex.inputs["Height"])
    tree.links.new(bump_tex.outputs["Normal"], bsdf.inputs["Normal"])


def _leg(tree, start, end, peak, sink, radius_socket, width_factor=1.0, resample_count=11, profile_resolution=12):
    """Padded wool leg: it narrows as it enters the holes and widens at the center."""
    line = tree.nodes.new("GeometryNodeCurvePrimitiveLine")
    line.inputs["Start"].default_value = start
    line.inputs["End"].default_value = end

    resample = tree.nodes.new("GeometryNodeResampleCurve")
    resample.inputs["Mode"].default_value = 'Count'
    resample.inputs["Count"].default_value = resample_count
    tree.links.new(line.outputs["Curve"], resample.inputs["Curve"])

    t = tree.nodes.new("GeometryNodeSplineParameter").outputs["Factor"]
    centered = _m(tree, 'SUBTRACT', _m(tree, 'MULTIPLY', t, 2.0), 1.0)
    abs_c = _m(tree, 'ABSOLUTE', centered)
    c2 = _m(tree, 'MULTIPLY', abs_c, abs_c)
    c3 = _m(tree, 'MULTIPLY', c2, abs_c)

    arc = _m(tree, 'MULTIPLY_ADD', c3, -sink, peak)
    curve = _store_attr(tree, resample.outputs["Curve"], 'POINT', 'FLOAT', "arc_z", arc)

    profile_t = _m(tree, 'SUBTRACT', 1.0, _m(tree, 'MULTIPLY', 0.60, c2))
    final_radius = _m(tree, 'MULTIPLY', _m(tree, 'MULTIPLY', radius_socket, width_factor), profile_t)

    profile = tree.nodes.new("GeometryNodeCurvePrimitiveCircle")
    profile.inputs["Resolution"].default_value = profile_resolution
    profile.inputs["Radius"].default_value = 1.0

    tube = tree.nodes.new("GeometryNodeCurveToMesh")
    tube.inputs["Fill Caps"].default_value = True
    tree.links.new(curve, tube.inputs["Curve"])
    tree.links.new(profile.outputs["Curve"], tube.inputs["Profile Curve"])
    tree.links.new(final_radius, tube.inputs["Scale"])

    flatten = tree.nodes.new("GeometryNodeTransform")
    flatten.inputs["Scale"].default_value = (1.0, 1.0, 0.65)
    tree.links.new(tube.outputs["Mesh"], flatten.inputs["Geometry"])

    offset = tree.nodes.new("ShaderNodeCombineXYZ")
    tree.links.new(_read_attr(tree, 'FLOAT', "arc_z"), offset.inputs["Z"])
    displace = tree.nodes.new("GeometryNodeSetPosition")
    tree.links.new(flatten.outputs[0], displace.inputs["Geometry"])
    tree.links.new(offset.outputs[0], displace.inputs["Offset"])
    return displace.outputs[0]


def _cross(tree, mat, radius_socket, low=False):
    """Dense stitch that covers the whole cell and finishes cleanly at the edge seam."""
    resample_count = 3 if low else 11
    profile_resolution = 4 if low else 12
    union = tree.nodes.new("GeometryNodeJoinGeometry")
    tree.links.new(_leg(tree, (-0.54, 0.54, 0.0), (0.54, -0.54, 0.0), 0.06, 0.16, radius_socket, 1.15,
                        resample_count, profile_resolution), union.inputs[0])
    tree.links.new(_leg(tree, (-0.54, -0.54, 0.0), (0.54, 0.54, 0.0), 0.22, 0.34, radius_socket, 1.05,
                        resample_count, profile_resolution), union.inputs[0])

    smooth = tree.nodes.new("GeometryNodeSetShadeSmooth")
    smooth.domain = 'FACE'
    smooth.inputs["Shade Smooth"].default_value = True
    tree.links.new(union.outputs[0], smooth.inputs["Mesh"])
    return _set_material(tree, smooth.outputs[0], mat)


def get_materials():
    return {
        "thread": _create_material("Cross-Stitch Thread", _thread_nodes),
        "canvas": _create_material("Canvas", _canvas_nodes),
        "backing": _create_material("Backing Fabric", _backing_nodes),
    }


def _create_inputs(ng, inputs):
    for name, kind, default, minimum, subtype in inputs:
        s = ng.interface.new_socket(name=name, in_out='INPUT', socket_type=kind)
        if default is not None:
            s.default_value = default
        if minimum is not None:
            s.min_value = minimum
        if subtype is not None:
            s.subtype = subtype


def _cushion_surface_point(tx, ty, semi_width, semi_height, bulge_z, total_thickness):
    """Compute a 3D point (standing, facing -Y) on the padded cushion surface."""
    half_total = 0.5 * total_thickness
    ratio_x = half_total / semi_width
    ratio_y = half_total / semi_height

    abs_bulge = abs(bulge_z)
    edge_slope = abs_bulge * 2.12

    def beta_axis(semi_dim):
        edge_len = math.hypot(semi_dim, edge_slope)
        return min((edge_len - semi_dim) / (edge_len + semi_dim), 0.28)

    bx = beta_axis(semi_width)
    by = beta_axis(semi_height)

    def uniform_arc(t, beta):
        return (
            t
            + (beta / math.pi) * math.sin(t * math.pi)
            + ((beta * beta) / (2.0 * math.pi)) * math.sin(t * 2.0 * math.pi)
        )

    ux = uniform_arc(tx, bx)
    uy = uniform_arc(ty, by)

    tx2 = tx * tx
    ty2 = ty * ty
    lower = max(-ty, 0.0)

    pull_x = min(ratio_x * 0.10, 0.048)
    pull_y = min(ratio_y * 0.10, 0.048)
    waist_x = 1.0 - pull_x * (1.0 - ty2)
    waist_y = 1.0 - pull_y * (1.0 - tx2)

    corner = (abs(tx) * abs(ty)) ** 6.0
    rounding = min((ratio_x + ratio_y) * 0.04, 0.036)
    bottom_tuck = 0.015 * lower * (tx2 * tx2)
    corner_factor = 1.0 - (rounding * corner + bottom_tuck)

    final_x = ux * semi_width * waist_x * corner_factor
    final_y = uy * semi_height * waist_y * corner_factor

    def cosine_profile(u):
        ang = u * math.pi * 0.5
        s = math.sin(ang)
        return math.cos(ang) * (1.0 + 0.35 * s * s)

    edge_envelope = cosine_profile(ux) * cosine_profile(uy)
    r2 = ux * ux + uy * uy
    soft_dome = (1.0 + 0.10 / (1.0 + 1.5 * r2)) / 1.10
    gravity_z = (1.0 - 0.05 * uy) / 1.05
    final_z = bulge_z * edge_envelope * soft_dome * gravity_z

    # Oriented standing and facing -Y (rotate +90° about X: (x, y, z) -> (x, -z, y)).
    return (final_x, -final_z, final_y)


def _proxy_resolution(w, h):
    """Low-res proxy dimensions (~30x30) matching the cushion aspect ratio."""
    max_side = max(w, h)
    scale = min(1.0, PROXY_TARGET_SIDE / max(1, max_side))
    nx = max(min(w, 16), round(w * scale))
    ny = max(min(h, 16), round(h * scale))
    return nx, ny


def _build_cushion_mesh(mesh, settings, nx, ny, triangulate=False):
    """Build a closed cushion mesh (high-res detailed or triangulated low-res proxy)."""
    mats = get_materials()
    mesh.materials.clear()
    mesh.materials.append(mats["canvas"])
    mesh.materials.append(mats["backing"])

    width_m = settings.width / 100.0
    height_m = settings.height / 100.0
    thickness_m = settings.thickness / 100.0
    semi_width = 0.5 * width_m
    semi_height = 0.5 * height_m
    bulge_front = 0.5 * thickness_m if settings.puffy_front else 0.0
    bulge_back = -(thickness_m - bulge_front)

    bm = bmesh.new()
    uv_layer = bm.verts.layers.float_vector.new(ATTR_UV)
    front_layer = bm.faces.layers.float.new(ATTR_FRONT)
    fabric_layer = bm.faces.layers.float_color.new(ATTR_FABRIC)

    verts_front = [[None] * (nx + 1) for _ in range(ny + 1)]
    verts_back = [[None] * (nx + 1) for _ in range(ny + 1)]

    for iy in range(ny + 1):
        ty = -1.0 + 2.0 * (iy / ny)
        for ix in range(nx + 1):
            tx = -1.0 + 2.0 * (ix / nx)
            is_edge = ix == 0 or ix == nx or iy == 0 or iy == ny

            vf = bm.verts.new(_cushion_surface_point(tx, ty, semi_width, semi_height, bulge_front, thickness_m))
            vf[uv_layer] = (float(ix), float(iy), 0.0)
            verts_front[iy][ix] = vf

            if is_edge:
                verts_back[iy][ix] = vf
            else:
                vd = bm.verts.new(_cushion_surface_point(tx, ty, semi_width, semi_height, bulge_back, thickness_m))
                vd[uv_layer] = (float(ix), float(iy), 0.0)
                verts_back[iy][ix] = vd

    canvas_col = tuple(settings.canvas_color)
    backing_col = tuple(settings.backing_color)

    for iy in range(ny):
        for ix in range(nx):
            ff = bm.faces.new((
                verts_front[iy][ix],
                verts_front[iy][ix + 1],
                verts_front[iy + 1][ix + 1],
                verts_front[iy + 1][ix],
            ))
            ff.smooth = True
            ff.material_index = 0
            ff[front_layer] = 1.0
            ff[fabric_layer] = canvas_col

            fd = bm.faces.new((
                verts_back[iy][ix],
                verts_back[iy + 1][ix],
                verts_back[iy + 1][ix + 1],
                verts_back[iy][ix + 1],
            ))
            fd.smooth = True
            fd.material_index = 1
            fd[front_layer] = 0.0
            fd[fabric_layer] = backing_col

    if triangulate:
        bmesh.ops.triangulate(bm, faces=bm.faces[:])

    bm.normal_update()
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()


def _face_corner_position(tree, corner_order):
    """3D position of vertex `corner_order` (0..3) of each quad face."""
    corner = tree.nodes.new("GeometryNodeCornersOfFace")
    corner.inputs["Sort Index"].default_value = corner_order
    vertex = tree.nodes.new("GeometryNodeVertexOfCorner")
    tree.links.new(corner.outputs["Corner Index"], vertex.inputs["Corner Index"])
    eval_pos = tree.nodes.new("GeometryNodeFieldAtIndex")
    eval_pos.domain = 'POINT'
    eval_pos.data_type = 'FLOAT_VECTOR'
    tree.links.new(vertex.outputs["Vertex Index"], eval_pos.inputs["Index"])
    tree.links.new(tree.nodes.new("GeometryNodeInputPosition").outputs[0], _socket(eval_pos.inputs, "Value"))
    return _socket(eval_pos.outputs, "Value")


def get_embroidery_group():
    """Modifier 2: reads the proxy-deformed mesh, instances 1:1 stitches and builds the seam."""
    if GROUP_EMBROIDERY in bpy.data.node_groups:
        return bpy.data.node_groups[GROUP_EMBROIDERY]
    ng = bpy.data.node_groups.new(GROUP_EMBROIDERY, "GeometryNodeTree")
    ng.interface.new_socket(name="Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    ng.interface.new_socket(name="Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
    _create_inputs(ng, [
        ("Stitches X", "NodeSocketInt", 200, 1, None),
        ("Stitches Y", "NodeSocketInt", 200, 1, None),
        ("Pattern", "NodeSocketImage", None, None, None),
        ("Ignore Background", "NodeSocketBool", False, None, None),
        ("Background Color", "NodeSocketColor", (1.0, 1.0, 1.0, 1.0), None, None),
        ("Seam Radius", "NodeSocketFloat", 0.0, 0.0, 'DISTANCE'),
        ("Backing Color", "NodeSocketColor", BONE, None, None),
        ("Thread Radius", "NodeSocketFloat", WOOL_RADIUS_EXTRA_FINE, 0.10, 'FACTOR'),
        ("Seed", "NodeSocketInt", 0, 0, None),
    ])

    n, l = ng.nodes, ng.links
    e = n.new("NodeGroupInput").outputs
    output = n.new("NodeGroupOutput")
    mats = get_materials()
    body = e["Geometry"]
    W, H = e["Stitches X"], e["Stitches Y"]

    # 1. Split front faces (is_front > 0.5) and capture normal, U tangent and local cell size.
    is_front = _read_attr(ng, 'FLOAT', ATTR_FRONT)
    sep_front = n.new("GeometryNodeSeparateGeometry")
    sep_front.domain = 'FACE'
    l.new(body, sep_front.inputs["Geometry"])
    l.new(_cmp(ng, 'GREATER_THAN', is_front, 0.5), sep_front.inputs["Selection"])

    p0 = _face_corner_position(ng, 0)
    p1 = _face_corner_position(ng, 1)
    p2 = _face_corner_position(ng, 2)
    p3 = _face_corner_position(ng, 3)
    vec_u = _vm(ng, 'SCALE', _vm(ng, 'ADD', _vm(ng, 'SUBTRACT', p1, p0), _vm(ng, 'SUBTRACT', p2, p3)), scale=0.5)
    vec_v = _vm(ng, 'SCALE', _vm(ng, 'ADD', _vm(ng, 'SUBTRACT', p3, p0), _vm(ng, 'SUBTRACT', p2, p1)), scale=0.5)
    kx_local = _vm(ng, 'LENGTH', vec_u)
    ky_local = _vm(ng, 'LENGTH', vec_v)
    kz_local = _m(ng, 'MULTIPLY', _m(ng, 'ADD', kx_local, ky_local), 0.5)
    cell_size = n.new("ShaderNodeCombineXYZ")
    l.new(kx_local, cell_size.inputs["X"])
    l.new(ky_local, cell_size.inputs["Y"])
    l.new(kz_local, cell_size.inputs["Z"])

    front_data = _store_attr(ng, sep_front.outputs["Selection"], 'FACE', 'FLOAT_VECTOR', ATTR_FACE_NORMAL, n.new("GeometryNodeInputNormal").outputs["Normal"])
    front_data = _store_attr(ng, front_data, 'FACE', 'FLOAT_VECTOR', ATTR_TANGENT, vec_u)
    front_data = _store_attr(ng, front_data, 'FACE', 'FLOAT_VECTOR', ATTR_CELL, cell_size.outputs[0])

    # 2. Convert each front face to a point and sample the pattern at its anchored UV.
    points = n.new("GeometryNodeMeshToPoints")
    points.mode = 'FACES'
    l.new(front_data, points.inputs["Mesh"])

    sep_uv = n.new("ShaderNodeSeparateXYZ")
    l.new(_read_attr(ng, 'FLOAT_VECTOR', ATTR_UV), sep_uv.inputs[0])
    u, v = sep_uv.outputs["X"], sep_uv.outputs["Y"]
    coord = n.new("ShaderNodeCombineXYZ")
    l.new(_m(ng, 'DIVIDE', u, W), coord.inputs["X"])
    l.new(_m(ng, 'DIVIDE', v, H), coord.inputs["Y"])

    image = n.new("GeometryNodeImageTexture")
    image.interpolation = 'Closest'
    image.extension = 'CLIP'
    l.new(e["Pattern"], image.inputs["Image"])
    l.new(coord.outputs[0], image.inputs["Vector"])
    color = image.outputs["Color"]
    points_color = _store_attr(ng, points.outputs["Points"], 'POINT', 'FLOAT_COLOR', ATTR_THREAD, color)

    bg_dist = _vm(ng, 'DISTANCE', color, e["Background Color"])
    is_bg = _bool(ng, 'AND', e["Ignore Background"], _cmp(ng, 'LESS_THAN', bg_dist, 0.05))
    selection = _bool(ng, 'AND', _cmp(ng, 'GREATER_EQUAL', u, 0.0), _cmp(ng, 'LESS_EQUAL', u, W))
    selection = _bool(ng, 'AND', selection, _cmp(ng, 'GREATER_EQUAL', v, 0.0))
    selection = _bool(ng, 'AND', selection, _cmp(ng, 'LESS_EQUAL', v, H))
    selection = _bool(ng, 'AND', selection, _cmp(ng, 'GREATER_THAN', image.outputs["Alpha"], 0.5))
    selection = _bool(ng, 'AND', selection, _bool(ng, 'NOT', is_bg))

    # 3. Align Z to the normal and X to the fabric's U tangent, with a clean finish at the edge.
    align_z = n.new("FunctionNodeAlignRotationToVector")
    align_z.axis = 'Z'
    l.new(_read_attr(ng, 'FLOAT_VECTOR', ATTR_FACE_NORMAL), align_z.inputs["Vector"])

    align_x = n.new("FunctionNodeAlignRotationToVector")
    align_x.axis = 'X'
    if hasattr(align_x, "pivot_axis"):
        align_x.pivot_axis = 'Z'
    if "Rotation" in align_x.inputs:
        l.new(align_z.outputs[0], align_x.inputs["Rotation"])
    l.new(_read_attr(ng, 'FLOAT_VECTOR', ATTR_TANGENT), align_x.inputs["Vector"])

    axis = n.new("FunctionNodeAxisAngleToRotation")
    axis.inputs["Axis"].default_value = (0.0, 0.0, 1.0)
    l.new(_random(ng, -0.09, 0.09, e["Seed"]), axis.inputs["Angle"])
    rotate = n.new("FunctionNodeRotateRotation")
    rotate.rotation_space = 'LOCAL'
    l.new(align_x.outputs[0], rotate.inputs["Rotation"])
    l.new(axis.outputs[0], rotate.inputs["Rotate By"])

    is_perimeter = _bool(ng, 'OR', _cmp(ng, 'LESS_THAN', u, 1.0), _cmp(ng, 'GREATER_THAN', u, _m(ng, 'SUBTRACT', W, 1.0)))
    is_perimeter = _bool(ng, 'OR', is_perimeter, _cmp(ng, 'LESS_THAN', v, 1.0))
    is_perimeter = _bool(ng, 'OR', is_perimeter, _cmp(ng, 'GREATER_THAN', v, _m(ng, 'SUBTRACT', H, 1.0)))
    border_factor = _switch(ng, is_perimeter, 1.0, 0.86)

    cell_attr = _read_attr(ng, 'FLOAT_VECTOR', ATTR_CELL)
    scale_factor = _m(ng, 'MULTIPLY', _random(ng, 0.98, 1.07, _m(ng, 'ADD', e["Seed"], 1.0)), border_factor)
    scale = _vm(ng, 'SCALE', cell_attr, scale=scale_factor)

    # Viewport LOD: a light cross in the viewport, the full one only for the final render.
    is_viewport = n.new("GeometryNodeIsViewport").outputs["Is Viewport"]
    cross_full = _cross(ng, mats["thread"], e["Thread Radius"], low=False)
    cross_low = _cross(ng, mats["thread"], e["Thread Radius"], low=True)
    cross_geometry = _switch(ng, is_viewport, cross_full, cross_low, kind='GEOMETRY')

    stitches = n.new("GeometryNodeInstanceOnPoints")
    l.new(points_color, stitches.inputs["Points"])
    l.new(selection, stitches.inputs["Selection"])
    l.new(cross_geometry, stitches.inputs["Instance"])
    l.new(rotate.outputs[0], stitches.inputs["Rotation"])
    l.new(scale, stitches.inputs["Scale"])

    jitter_vec = n.new("ShaderNodeCombineXYZ")
    l.new(_random(ng, -0.03, 0.03, _m(ng, 'ADD', e["Seed"], 2.0)), jitter_vec.inputs["X"])
    l.new(_random(ng, -0.03, 0.03, _m(ng, 'ADD', e["Seed"], 3.0)), jitter_vec.inputs["Y"])
    l.new(_random(ng, -0.03, 0.03, _m(ng, 'ADD', e["Seed"], 4.0)), jitter_vec.inputs["Z"])
    jitter_scaled = _vm(ng, 'MULTIPLY', jitter_vec.outputs[0], cell_attr)

    move_inst = n.new("GeometryNodeTranslateInstances")
    move_inst.inputs["Local Space"].default_value = True
    l.new(stitches.outputs[0], move_inst.inputs["Instances"])
    l.new(jitter_scaled, move_inst.inputs["Translation"])

    # 4. Perimeter seam / piping (only if Seam Radius > 0).
    is_edge = _bool(ng, 'AND',
                    _cmp(ng, 'GREATER_THAN', is_front, 0.1),
                    _cmp(ng, 'LESS_THAN', is_front, 0.9))
    sep_edge = n.new("GeometryNodeSeparateGeometry")
    sep_edge.domain = 'EDGE'
    l.new(body, sep_edge.inputs["Geometry"])
    l.new(is_edge, sep_edge.inputs["Selection"])

    to_curve = n.new("GeometryNodeMeshToCurve")
    l.new(sep_edge.outputs["Selection"], to_curve.inputs["Mesh"])
    seam_profile = n.new("GeometryNodeCurvePrimitiveCircle")
    seam_profile.inputs["Resolution"].default_value = 8
    l.new(e["Seam Radius"], seam_profile.inputs["Radius"])

    seam_tube = n.new("GeometryNodeCurveToMesh")
    seam_tube.inputs["Fill Caps"].default_value = False
    l.new(to_curve.outputs["Curve"], seam_tube.inputs["Curve"])
    l.new(seam_profile.outputs["Curve"], seam_tube.inputs["Profile Curve"])

    smooth_seam = n.new("GeometryNodeSetShadeSmooth")
    smooth_seam.domain = 'FACE'
    smooth_seam.inputs["Shade Smooth"].default_value = True
    l.new(seam_tube.outputs["Mesh"], smooth_seam.inputs["Mesh"])
    seam = _store_attr(ng, smooth_seam.outputs[0], 'FACE', 'FLOAT_COLOR', ATTR_FABRIC, e["Backing Color"])
    seam = _set_material(ng, seam, mats["backing"])
    final_seam = _switch(ng, _cmp(ng, 'GREATER_THAN', e["Seam Radius"], 0.00001), None, seam, kind='GEOMETRY')

    # 5. Join deformed backing + seam (if any) + stitch instances.
    all_geo = n.new("GeometryNodeJoinGeometry")
    l.new(body, all_geo.inputs[0])
    l.new(final_seam, all_geo.inputs[0])
    l.new(move_inst.outputs[0], all_geo.inputs[0])
    l.new(all_geo.outputs[0], output.inputs[0])
    return ng


def stitch_size_mm(width_cm, height_cm, w, h):
    """Stitch size in millimeters: the tighter dimension of the pattern."""
    return 10.0 * min(width_cm / w, height_cm / h)


def _set_inputs(mod, group, values):
    for item in group.interface.items_tree:
        if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.name in values:
            getattr(mod.properties.inputs, item.identifier).value = values[item.name]


def _set_if_exists(obj, attr, val):
    if hasattr(obj, attr):
        setattr(obj, attr, val)


def _resolve_cushion_and_proxy(ob):
    """Return (main_cushion, proxy_object) from the active object."""
    if ob is None:
        return None, None
    if ob.get(PROP_IS_PROXY):
        parent = ob.parent
        if parent is not None and MOD_DEFORM in parent.modifiers:
            return parent, ob
        return None, ob
    if MOD_DEFORM in ob.modifiers:
        proxy = ob.modifiers[MOD_DEFORM].target
        return ob, proxy
    if MOD_EMBROIDERY in ob.modifiers:
        return ob, None
    return None, None


def _bind_surface_deform(context, ob, proxy):
    """Bind Surface Deform on the detailed cushion to the low-res proxy on the start frame."""
    if ob is None or proxy is None or MOD_DEFORM not in ob.modifiers:
        return
    scene = context.scene
    if scene.frame_current != scene.frame_start:
        scene.frame_set(scene.frame_start)

    mod = ob.modifiers[MOD_DEFORM]
    mod.target = proxy
    mod.falloff = 4.0
    mod.strength = 1.0

    with context.temp_override(
        object=ob,
        active_object=ob,
        selected_objects=[ob],
        selected_editable_objects=[ob],
    ):
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.object.surfacedeform_bind(modifier=MOD_DEFORM)


def _remove_proxy(proxy):
    """Remove the proxy object and its orphaned mesh datablock from the scene."""
    if proxy is None:
        return
    proxy_mesh = proxy.data if isinstance(proxy.data, bpy.types.Mesh) else None
    bpy.data.objects.remove(proxy, do_unlink=True)
    if proxy_mesh is not None and proxy_mesh.users == 0:
        bpy.data.meshes.remove(proxy_mesh)


def _configure_cloth(mod_cloth, active, preset_key='PLUSH', plumpness_pct=50.0, quality=6, num_vertices=1800):
    cfg = PHYSICS_PRESETS.get(preset_key, PHYSICS_PRESETS['PLUSH'])
    t = max(0.0, min(1.0, plumpness_pct / 100.0))
    base_t = cfg["plumpness"] / 100.0
    delta_t = t - base_t

    vertex_mass = min(0.005, max(0.0001, cfg["total_mass"] / max(1, num_vertices)))

    s = mod_cloth.settings
    _set_if_exists(s, "quality", int(quality))
    _set_if_exists(s, "mass", vertex_mass)
    _set_if_exists(s, "air_damping", cfg["air_damping"])
    _set_if_exists(s, "tension_stiffness", max(10.0, cfg["tension"] - 18.0 * delta_t))
    _set_if_exists(s, "compression_stiffness", max(10.0, cfg["compression"] - 18.0 * delta_t))
    _set_if_exists(s, "shear_stiffness", max(5.0, cfg["shear"] - 12.0 * delta_t))
    _set_if_exists(s, "bending_stiffness", max(0.6, cfg["bending"] - 7.5 * delta_t))
    _set_if_exists(s, "tension_damping", cfg["damping"])
    _set_if_exists(s, "compression_damping", cfg["damping"])
    _set_if_exists(s, "shear_damping", cfg["damping"])
    _set_if_exists(s, "bending_damping", cfg["bending_damping"])

    _set_if_exists(s, "use_internal_springs", False)

    _set_if_exists(s, "use_pressure", True)
    _set_if_exists(s, "uniform_pressure_force", max(0.8, cfg["pressure"] - 1.4 * delta_t))
    _set_if_exists(s, "use_pressure_volume", False)
    _set_if_exists(s, "pressure_factor", 1.0)

    c = mod_cloth.collision_settings
    _set_if_exists(c, "use_collision", True)
    _set_if_exists(c, "collision_quality", cfg["col_quality"])
    _set_if_exists(c, "use_self_collision", False)
    _set_if_exists(c, "distance_min", cfg["distance_min"])
    _set_if_exists(c, "friction", cfg["friction"])

    mod_cloth.show_viewport = active
    mod_cloth.show_render = active


def _sync_physics_state(ob, proxy, active, preset_key, plumpness_pct, quality):
    mod_cloth = _get_cloth_mod(proxy)
    if mod_cloth is not None:
        num_verts = len(proxy.data.vertices) if isinstance(proxy.data, bpy.types.Mesh) else 1800
        _configure_cloth(mod_cloth, active, preset_key, plumpness_pct, quality, num_verts)
    if ob is not None and MOD_DEFORM in ob.modifiers:
        ob.modifiers[MOD_DEFORM].show_viewport = active
        ob.modifiers[MOD_DEFORM].show_render = active


def _get_cloth_mod(obj):
    if obj is None:
        return None
    if MOD_PHYSICS in obj.modifiers:
        return obj.modifiers[MOD_PHYSICS]
    for m in obj.modifiers:
        if m.type == 'CLOTH':
            return m
    return None


def create_cushion(context):
    settings = context.scene.cushion
    image = settings.image
    if image is None or image.size[0] == 0 or image.size[1] == 0:
        raise ValueError("Choose a pattern image first")
    mm = stitch_size_mm(settings.width, settings.height, image.size[0], image.size[1])
    if mm < MIN_STITCH_MM:
        raise ValueError(
            f"With this pattern the stitch would be {_cm(mm)} cm ({_mm(mm)} mm) and the minimum is 0.15 cm (1.5 mm). "
            "Use a pattern with fewer pixels or a larger cushion."
        )
    if image.packed_file is None:
        image.pack()

    if context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')

    pattern = _active_pattern(settings)
    embroidery_group = get_embroidery_group()

    # 1. Detailed 1:1 cushion mesh for embroidery and final render
    mesh = bpy.data.meshes.new(OBJECT_NAME)
    _build_cushion_mesh(mesh, settings, image.size[0], image.size[1], triangulate=False)

    ob = bpy.data.objects.new(OBJECT_NAME, mesh)
    ob.location = context.scene.cursor.location
    context.collection.objects.link(ob)

    # 2. Lightweight triangulated proxy (~30x30) for fast Cloth simulation
    px_w, px_h = _proxy_resolution(image.size[0], image.size[1])
    proxy_mesh = bpy.data.meshes.new(PROXY_OBJECT_NAME)
    _build_cushion_mesh(proxy_mesh, settings, px_w, px_h, triangulate=True)

    proxy = bpy.data.objects.new(PROXY_OBJECT_NAME, proxy_mesh)
    proxy[PROP_IS_PROXY] = True
    proxy.parent = ob
    proxy.matrix_parent_inverse.identity()
    proxy.location = (0.0, 0.0, 0.0)
    proxy.rotation_euler = (0.0, 0.0, 0.0)
    proxy.scale = (1.0, 1.0, 1.0)
    proxy.display_type = 'WIRE'
    proxy.hide_render = True
    context.collection.objects.link(proxy)
    proxy.hide_set(True)

    physics_mod = proxy.modifiers.new(MOD_PHYSICS, 'CLOTH')
    _configure_cloth(
        physics_mod,
        settings.use_physics,
        settings.physics_preset,
        settings.plumpness,
        settings.physics_quality,
        len(proxy_mesh.vertices),
    )

    # 3. Surface Deform on the detailed cushion following the proxy
    deform_mod = ob.modifiers.new(MOD_DEFORM, 'SURFACE_DEFORM')
    deform_mod.target = proxy
    _bind_surface_deform(context, ob, proxy)
    deform_mod.show_viewport = settings.use_physics
    deform_mod.show_render = settings.use_physics

    # 4. Embroidery instanced 1:1 on the deformed surface
    embroidery_mod = ob.modifiers.new(MOD_EMBROIDERY, 'NODES')
    embroidery_mod.node_group = embroidery_group
    _set_inputs(embroidery_mod, embroidery_group, {
        "Stitches X": image.size[0],
        "Stitches Y": image.size[1],
        "Pattern": pattern,
        "Ignore Background": settings.ignore_background,
        "Background Color": settings.background_color,
        "Seam Radius": settings.seam_radius / 1000.0,
        "Backing Color": settings.backing_color,
        "Thread Radius": _wool_radius(settings.wool_type),
        "Seed": 0,
    })

    for o in list(context.selected_objects):
        o.select_set(False)
    ob.select_set(True)
    context.view_layer.objects.active = ob
    ob.update_tag()
    context.view_layer.update()
    return ob


def _update_base_mesh(self, context):
    ob, proxy = _resolve_cushion_and_proxy(context.active_object)
    if ob is None or not isinstance(ob.data, bpy.types.Mesh):
        return
    img = self.image
    if img is None or img.size[0] == 0 or img.size[1] == 0:
        return

    _build_cushion_mesh(ob.data, self, img.size[0], img.size[1], triangulate=False)

    if proxy is not None and isinstance(proxy.data, bpy.types.Mesh):
        px_w, px_h = _proxy_resolution(img.size[0], img.size[1])
        _build_cushion_mesh(proxy.data, self, px_w, px_h, triangulate=True)
        _sync_physics_state(ob, proxy, self.use_physics, self.physics_preset, self.plumpness, self.physics_quality)
        _bind_surface_deform(context, ob, proxy)
        proxy.update_tag()

    if MOD_EMBROIDERY in ob.modifiers:
        mod_b = ob.modifiers[MOD_EMBROIDERY]
        if mod_b.node_group is not None:
            _set_inputs(mod_b, mod_b.node_group, {
                "Stitches X": img.size[0],
                "Stitches Y": img.size[1],
                "Pattern": _active_pattern(self),
            })
    ob.update_tag()


def _on_preset_changed(self, context):
    global _UPDATING_PRESET
    if _UPDATING_PRESET:
        return
    cfg = PHYSICS_PRESETS.get(self.physics_preset, PHYSICS_PRESETS['PLUSH'])
    _UPDATING_PRESET = True
    try:
        self.plumpness = cfg["plumpness"]
        self.physics_quality = cfg["quality"]
    finally:
        _UPDATING_PRESET = False
    _update_physics(self, context)


def _update_physics(self, context):
    if _UPDATING_PRESET:
        return
    ob, proxy = _resolve_cushion_and_proxy(context.active_object)
    if ob is not None:
        _sync_physics_state(ob, proxy, self.use_physics, self.physics_preset, self.plumpness, self.physics_quality)
        ob.update_tag()


def _update_wool_type(self, context):
    ob, _ = _resolve_cushion_and_proxy(context.active_object)
    if ob is not None and MOD_EMBROIDERY in ob.modifiers:
        mod = ob.modifiers[MOD_EMBROIDERY]
        if mod.node_group is not None:
            _set_inputs(mod, mod.node_group, {"Thread Radius": _wool_radius(self.wool_type)})


def _update_seam(self, context):
    ob, _ = _resolve_cushion_and_proxy(context.active_object)
    if ob is not None and MOD_EMBROIDERY in ob.modifiers:
        mod = ob.modifiers[MOD_EMBROIDERY]
        if mod.node_group is not None:
            _set_inputs(mod, mod.node_group, {"Seam Radius": self.seam_radius / 1000.0})


def _update_pattern(self, context):
    ob, _ = _resolve_cushion_and_proxy(context.active_object)
    if ob is not None and MOD_EMBROIDERY in ob.modifiers:
        mod = ob.modifiers[MOD_EMBROIDERY]
        if mod.node_group is not None and self.image is not None:
            _set_inputs(mod, mod.node_group, {"Pattern": _active_pattern(self)})
            ob.update_tag()


class CushionSettings(PropertyGroup):
    width: FloatProperty(name="Width (cm)", default=40.0, min=5.0, max=300.0, update=_update_base_mesh)
    height: FloatProperty(name="Height (cm)", default=40.0, min=5.0, max=300.0, update=_update_base_mesh)
    thickness: FloatProperty(name="Thickness (cm)", default=18.0, min=2.0, max=60.0, update=_update_base_mesh)
    seam_radius: FloatProperty(
        name="Seam radius (mm)",
        default=0.0,
        min=0.0,
        max=15.0,
        update=_update_seam,
        description="0 = flat seam without piping; raise it to add a cord at the edge",
    )
    wool_type: EnumProperty(
        name="Wool type",
        description="Yarn gauge based on the target stitch size",
        items=[
            ('EXTRA_FINA', "Extra fine / macro (~0.20 cm)", "Fine yarn for ~0.20 cm (2 mm) stitches and close-ups"),
            ('FINA', "Fine wool (~0.30 cm)", "Dense yarn for ~0.30 cm (3 mm) stitches"),
            ('GRUESA', "Coarse wool (~0.50 cm)", "Thick yarn for ~0.50 cm (5 mm) stitches"),
        ],
        default='EXTRA_FINA',
        update=_update_wool_type,
    )
    image: PointerProperty(name="Pattern", type=Image, update=_update_base_mesh)
    clean_edges: BoolProperty(
        name="No color blending",
        default=True,
        update=_update_pattern,
        description="Remove intermediate edge bands so each color island stays pure",
    )
    max_colors: IntProperty(
        name="Thread colors",
        default=16,
        min=2,
        max=64,
        update=_update_pattern,
        description="Maximum number of pure yarn tones when cleaning edges",
    )
    canvas_color: FloatVectorProperty(
        name="Canvas Color", subtype='COLOR', size=4, min=0.0, max=1.0, default=CANVAS, update=_update_base_mesh
    )
    backing_color: FloatVectorProperty(
        name="Backing Color", subtype='COLOR', size=4, min=0.0, max=1.0, default=BONE, update=_update_base_mesh
    )
    ignore_background: BoolProperty(name="Ignore Background", default=False)
    background_color: FloatVectorProperty(name="Background Color", subtype='COLOR', size=4, min=0.0, max=1.0, default=(1.0, 1.0, 1.0, 1.0))
    puffy_front: BoolProperty(name="Puffy Front", default=True, update=_update_base_mesh)
    use_physics: BoolProperty(
        name="Simulate physics (Fast Proxy)",
        default=True,
        update=_update_physics,
        description="Simulate a lightweight proxy and deform the full-resolution embroidery when playing the timeline",
    )
    physics_preset: EnumProperty(
        name="Physics Preset",
        description="Ready-to-use cushion fill and fabric stiffness presets",
        items=[
            ('PLUSH', "Plush Throw Cushion", "Balanced upholstery fill that holds shape on sofas or rugs without sinking"),
            ('FIRM', "Firm Tapestry", "Structured cushion that stays upright against a backrest with minimal creasing"),
            ('SOFT_DOWN', "Soft Down / Slouchy", "Soft feather-like fill with deeper natural folds and relaxed corners"),
            ('FLOOR', "Heavy Floor Cushion", "Dense, supportive floor cushion designed to rest flat on rugs"),
        ],
        default='PLUSH',
        update=_on_preset_changed,
    )
    plumpness: FloatProperty(
        name="Plumpness",
        default=50.0,
        min=0.0,
        max=100.0,
        subtype='PERCENTAGE',
        update=_update_physics,
        description="Fine-tune fill softness (higher = softer sag and deeper folds)",
    )
    physics_quality: IntProperty(
        name="Physics quality",
        default=6,
        min=1,
        max=12,
        update=_update_physics,
        description="Simulation substeps per frame (3-4 for quick layout tests, 6-8 for final settling)",
    )


class CUSHION_OT_create(Operator):
    bl_idname = "cushion.create"
    bl_label = "Create Cushion"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        try:
            create_cushion(context)
        except ValueError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        return {'FINISHED'}


class CUSHION_OT_make_collider(Operator):
    bl_idname = "cushion.make_collider"
    bl_label = "Set Selected as Collider"
    bl_description = "Configure selected sofa, rug or floor objects so the cushion lands cleanly on top without sinking"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return any(
            o.type == 'MESH' and not o.get(PROP_IS_PROXY) and MOD_EMBROIDERY not in o.modifiers
            for o in context.selected_objects
        )

    def execute(self, context):
        count = 0
        for ob in context.selected_objects:
            if ob.type != 'MESH' or ob.get(PROP_IS_PROXY) or MOD_EMBROIDERY in ob.modifiers:
                continue
            col_mod = next((m for m in ob.modifiers if m.type == 'COLLISION'), None)
            if col_mod is None:
                ob.modifiers.new("Collision", 'COLLISION')
            if hasattr(ob, "collision") and ob.collision is not None:
                _set_if_exists(ob.collision, "use", True)
                _set_if_exists(ob.collision, "thickness_outer", 0.006)
                _set_if_exists(ob.collision, "thickness_inner", 0.01)
                _set_if_exists(ob.collision, "damping", 0.15)
                _set_if_exists(ob.collision, "cloth_friction", 35.0)
            count += 1
        self.report({'INFO'}, f"Collider configured on {count} surface object(s)")
        return {'FINISHED'}


class CUSHION_OT_bake_physics(Operator):
    bl_idname = "cushion.bake_physics"
    bl_label = "Bake Simulation"
    bl_description = "Calculate and cache the proxy simulation so timeline playback is smooth"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        _, proxy = _resolve_cushion_and_proxy(context.active_object)
        return _get_cloth_mod(proxy) is not None

    def execute(self, context):
        _, proxy = _resolve_cushion_and_proxy(context.active_object)
        mod_cloth = _get_cloth_mod(proxy)
        with context.temp_override(
            scene=context.scene,
            active_object=proxy,
            point_cache=mod_cloth.point_cache,
        ):
            bpy.ops.ptcache.bake(bake=True)
        self.report({'INFO'}, "Simulation baked: you can scrub the timeline smoothly")
        return {'FINISHED'}


class CUSHION_OT_clear_cache(Operator):
    bl_idname = "cushion.clear_cache"
    bl_label = "Clear Cache"
    bl_description = "Clear the baked simulation so you can reposition the cushion and simulate again"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        _, proxy = _resolve_cushion_and_proxy(context.active_object)
        mod_cloth = _get_cloth_mod(proxy)
        return mod_cloth is not None and mod_cloth.point_cache.is_baked

    def execute(self, context):
        _, proxy = _resolve_cushion_and_proxy(context.active_object)
        mod_cloth = _get_cloth_mod(proxy)
        with context.temp_override(
            scene=context.scene,
            active_object=proxy,
            point_cache=mod_cloth.point_cache,
        ):
            bpy.ops.ptcache.free_bake()
        self.report({'INFO'}, "Simulation cache cleared")
        return {'FINISHED'}


class CUSHION_OT_freeze_pose(Operator):
    bl_idname = "cushion.freeze_pose"
    bl_label = "Freeze Pose (apply physics)"
    bl_description = "Lock the current deformed shape on the cushion and remove the proxy to speed up the scene and render"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        ob, proxy = _resolve_cushion_and_proxy(context.active_object)
        if ob is None:
            return False
        return MOD_DEFORM in ob.modifiers or _get_cloth_mod(ob) is not None or proxy is not None

    def execute(self, context):
        ob, proxy = _resolve_cushion_and_proxy(context.active_object)
        if MOD_DEFORM in ob.modifiers:
            with context.temp_override(
                object=ob,
                active_object=ob,
                selected_objects=[ob],
                selected_editable_objects=[ob],
            ):
                if context.mode != 'OBJECT':
                    bpy.ops.object.mode_set(mode='OBJECT')
                bpy.ops.object.modifier_apply(modifier=MOD_DEFORM)
        elif _get_cloth_mod(ob) is not None:
            cloth_name = _get_cloth_mod(ob).name
            with context.temp_override(
                object=ob,
                active_object=ob,
                selected_objects=[ob],
                selected_editable_objects=[ob],
            ):
                if context.mode != 'OBJECT':
                    bpy.ops.object.mode_set(mode='OBJECT')
                bpy.ops.object.modifier_apply(modifier=cloth_name)
        _remove_proxy(proxy)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        self.report({'INFO'}, "Pose frozen: deformation applied, proxy removed, embroidery still active")
        return {'FINISHED'}


class CUSHION_OT_load_pattern(Operator, ImportHelper):
    bl_idname = "cushion.load_pattern"
    bl_label = "Load Pattern"
    bl_description = "Pick the pattern image (PNG, JPG, WebP…); each pixel becomes one stitch"
    bl_options = {'REGISTER', 'UNDO'}

    filename_ext = ".png"
    filter_glob: bpy.props.StringProperty(
        default="*.png;*.jpg;*.jpeg;*.webp;*.bmp;*.tga;*.tif;*.tiff",
        options={'HIDDEN'},
    )

    def execute(self, context):
        image = bpy.data.images.load(self.filepath, check_existing=True)
        if image.packed_file is None:
            image.pack()
        context.scene.cushion.image = image
        self.report({'INFO'}, f"Pattern loaded: {image.name} ({image.size[0]} × {image.size[1]})")
        return {'FINISHED'}


class CUSHION_PT_panel(Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Cushion"
    bl_label = "CRS_Cushion"

    def draw(self, context):
        settings = context.scene.cushion
        col = self.layout.column(align=True)
        col.prop(settings, "width")
        col.prop(settings, "height")
        col.prop(settings, "thickness")
        col.prop(settings, "seam_radius")

        self.layout.prop(settings, "wool_type")
        target_mm = _target_mm(settings.wool_type)
        ideal_w = max(1, round((settings.width * 10.0) / target_mm))
        ideal_h = max(1, round((settings.height * 10.0) / target_mm))
        self.layout.label(text=f"Ideal pattern ({_cm(target_mm)} cm): {ideal_w} × {ideal_h} px", icon='GRID')

        row = self.layout.row(align=True)
        row.operator("cushion.load_pattern", icon='FILEBROWSER')
        row.label(text=settings.image.name if settings.image else "No pattern")

        self.layout.prop(settings, "clean_edges")
        if settings.clean_edges:
            self.layout.prop(settings, "max_colors")

        self.layout.prop(settings, "canvas_color")
        self.layout.prop(settings, "backing_color")
        self.layout.prop(settings, "puffy_front")
        self.layout.prop(settings, "ignore_background")
        if settings.ignore_background:
            self.layout.prop(settings, "background_color")

        self.layout.prop(settings, "use_physics")
        if settings.use_physics:
            self.layout.prop(settings, "physics_preset")
            col_phys = self.layout.column(align=True)
            col_phys.prop(settings, "plumpness")
            col_phys.prop(settings, "physics_quality")

            self.layout.operator("cushion.make_collider", icon='MOD_PHYSICS')

            ob, proxy = _resolve_cushion_and_proxy(context.active_object)
            if ob is not None and _get_cloth_mod(proxy) is not None:
                row_bake = self.layout.row(align=True)
                row_bake.operator("cushion.bake_physics", icon='REC')
                if _get_cloth_mod(proxy).point_cache.is_baked:
                    row_bake.operator("cushion.clear_cache", text="", icon='TRASH')
                self.layout.operator("cushion.freeze_pose", icon='FREEZE')

        image = settings.image
        stitch_valid = True
        if image is not None and image.size[0] > 0 and image.size[1] > 0:
            mm = stitch_size_mm(settings.width, settings.height, image.size[0], image.size[1])
            if mm < MIN_STITCH_MM:
                stitch_valid = False
                self.layout.label(text=f"Stitch: {_cm(mm)} cm (minimum 0.15 cm)", icon='ERROR')
            else:
                self.layout.label(text=f"Stitch: {_cm(mm)} cm ({_mm(mm)} mm) · {image.size[0]}×{image.size[1]}")

        create_row = self.layout.row()
        create_row.enabled = stitch_valid
        create_row.operator("cushion.create", icon='ADD')


CLASSES = (
    CushionSettings,
    CUSHION_OT_create,
    CUSHION_OT_make_collider,
    CUSHION_OT_bake_physics,
    CUSHION_OT_clear_cache,
    CUSHION_OT_freeze_pose,
    CUSHION_OT_load_pattern,
    CUSHION_PT_panel,
)


def register():
    for clase in CLASSES:
        bpy.utils.register_class(clase)
    bpy.types.Scene.cushion = PointerProperty(type=CushionSettings)


def unregister():
    del bpy.types.Scene.cushion
    for clase in reversed(CLASSES):
        bpy.utils.unregister_class(clase)