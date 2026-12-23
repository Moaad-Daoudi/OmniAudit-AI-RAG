"""Le film de la page d'accueil : un seul vol de caméra dans une salle d'archives, rendu par Blender.

    blender -b --factory-startup -P frontend/film/monde.py -- <dossier> <images> [LARGEUR] [ECHANTILLONS]

<dossier> contient les pages préparées par ``pages.py`` et reçoit les images. <images> : « 1,121 » ou « 1-481 ».
Les pièces, les valeurs et l'article sont ceux du dossier de démonstration, à leur vraie place sur la page.
"""

import itertools
import json
import math
import random
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

ARGS = sys.argv[sys.argv.index("--") + 1 :]
OUT = Path(ARGS[0])
FRAMES = ARGS[1]
WIDTH = int(ARGS[2]) if len(ARGS) > 2 else 960
TALL = "haut" in ARGS  # version pour téléphone : même vol, cadré en hauteur
SAMPLES = int(ARGS[3]) if len(ARGS) > 3 else 16
FIELDS = json.loads((OUT / "champs.json").read_text(encoding="utf8"))
STOPS = (1, 121, 241, 361, 481)
H, W = 4.2, 2.97
PAGE_W, PAGE_H = 595.28, 841.89
random.seed(7)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


def rgb(code, k=1.0):
    parts = [int(code[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    return (*[(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4) * k for c in parts], 1)


BRASS, RED, INK, IVORY = "#d2a24a", "#ff1408", "#0f2f2b", "#f3efe0"


# ------------------------------------------------------------------ matières
def material(name, base=INK, rough=0.5, metal=0.0, emit=None, power=0.0, keyed=False):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = rgb(base)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    if emit:
        p.inputs["Emission Color"].default_value = rgb(emit)
        p.inputs["Emission Strength"].default_value = power
    if keyed:  # la couleur de l'objet porte la teinte, son alpha la force : tout s'anime par objet
        info = m.node_tree.nodes.new("ShaderNodeObjectInfo")
        gain = m.node_tree.nodes.new("ShaderNodeMath")
        gain.operation = "MULTIPLY"
        gain.inputs[1].default_value = power
        m.node_tree.links.new(info.outputs["Color"], p.inputs["Emission Color"])
        m.node_tree.links.new(info.outputs["Alpha"], gain.inputs[0])
        m.node_tree.links.new(gain.outputs[0], p.inputs["Emission Strength"])
        m.node_tree.links.new(info.outputs["Alpha"], p.inputs["Alpha"])
        m.surface_render_method = "BLENDED"
    return m


M_FLOOR = material("sol", "#071a17", 0.2, 0.0)
M_BRASS = material("laiton", "#b98a3c", 0.24, 1.0)
M_LINE = material("trait", BRASS, 0.4, 0.6, BRASS, 3.2)
M_DIM = material("filet", BRASS, 0.4, 0.8, BRASS, 0.9)
M_STONE = material("pierre", "#0d2622", 0.42)
M_COVER = material("reliure", "#0f3a33", 0.5)
M_SHELF = material("lisere", BRASS, 0.4, 0.6, BRASS, 1.5)
M_KEYED = material("lumiere", BRASS, 0.5, 0.0, BRASS, 3.0, keyed=True)
M_RED = material("alerte", "#000000", 0.6, 0.0, RED, 1.25, keyed=True)
M_EDGE = material("tranche", IVORY, 0.2, 0.0, "#a9d8c8", 1.3)
M_PAPER_SIDE = material("cahier", "#d8d0b8", 0.8)


def glass():
    """Verre sombre : presque transparent de face, brillant sur les bords."""
    m = bpy.data.materials.new("verre")
    m.use_nodes = True
    t = m.node_tree
    p = t.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = rgb("#12453c")
    p.inputs["Roughness"].default_value = 0.08
    p.inputs["Alpha"].default_value = 0.6
    p.inputs["Emission Color"].default_value = rgb("#1b6a5b")
    p.inputs["Emission Strength"].default_value = 0.05
    p.inputs["Specular IOR Level"].default_value = 0.9
    m.surface_render_method = "BLENDED"
    return m


def print_material(name, image, tint, power):
    """L'encre de la page devient de la lumière, le papier disparaît."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    t = m.node_tree
    t.nodes.clear()
    tex = t.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(str(OUT / "tex" / image))
    tex.image.colorspace_settings.name = "Non-Color"
    emit = t.nodes.new("ShaderNodeEmission")
    emit.inputs[0].default_value, emit.inputs[1].default_value = rgb(tint), power
    clear, mix, out = (
        t.nodes.new(n) for n in ("ShaderNodeBsdfTransparent", "ShaderNodeMixShader", "ShaderNodeOutputMaterial")
    )
    t.links.new(tex.outputs[0], mix.inputs[0])
    t.links.new(clear.outputs[0], mix.inputs[1])
    t.links.new(emit.outputs[0], mix.inputs[2])
    t.links.new(mix.outputs[0], out.inputs[0])
    m.surface_render_method = "BLENDED"
    return m


# ------------------------------------------------------------------ formes
def add(name, data, mat=None, parent=None, loc=(0, 0, 0)):
    ob = bpy.data.objects.new(name, data)
    scene.collection.objects.link(ob)
    if mat:
        data.materials.append(mat)
    ob.parent, ob.location = parent, loc
    return ob


def mesh(name, verts, faces, mat=None, parent=None, loc=(0, 0, 0), smooth=False):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.polygons.foreach_set("use_smooth", [smooth] * len(me.polygons))
    return add(name, me, mat, parent, loc)


def box(name, size, mat, parent=None, loc=(0, 0, 0), bevel=0.0):
    x, y, z = (s / 2 for s in size)
    v = [(a * x, b * y, c * z) for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)]
    ob = mesh(
        name, v, [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)], mat, parent, loc
    )
    if bevel:
        mod = ob.modifiers.new("b", "BEVEL")
        mod.width, mod.segments = bevel, 3
    return ob


def wire(name, lines, radius, mat, parent=None, cyclic=False, loc=(0, 0, 0)):
    c = bpy.data.curves.new(name, "CURVE")
    c.dimensions, c.bevel_depth, c.bevel_resolution = "3D", radius, 1
    for pts in lines:
        s = c.splines.new("POLY")
        s.points.add(len(pts) - 1)
        s.points.foreach_set("co", [v for p in pts for v in (*p, 1)])
        s.use_cyclic_u = cyclic
    return add(name, c, mat, parent, loc)


def ring(r, n=160, z=0.0):
    return [(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n), z) for i in range(n)]


def smooth(points, n=8):
    """Courbe de Catmull-Rom : le profil du sceau sans facettes."""
    p = [points[0], *points, points[-1]]
    made = []
    for a, b, c, d in zip(p, p[1:], p[2:], p[3:]):
        for k in range(n):
            t = k / n
            made.append(
                tuple(
                    0.5 * (2 * q + (r - o) * t + (2 * o - 5 * q + 4 * r - u) * t * t + (3 * q - o - 3 * r + u) * t**3)
                    for o, q, r, u in zip(a, b, c, d)
                )
            )
    return [(max(r, 0.0001), z) for r, z in [*made, points[-1]]]


def lathe(name, profile, mat, parent=None, loc=(0, 0, 0), n=72):
    v = [
        (r * math.cos(2 * math.pi * k / n), r * math.sin(2 * math.pi * k / n), z) for r, z in profile for k in range(n)
    ]
    f = [
        (i * n + k, i * n + (k + 1) % n, (i + 1) * n + (k + 1) % n, (i + 1) * n + k)
        for i in range(len(profile) - 1)
        for k in range(n)
    ]
    return mesh(name, v, f, mat, parent, loc, smooth=True)


def rosette(name, radius, thick, mat, parent=None, loc=(0, 0, 0), petals=9, lines=15):
    """La gravure de Trivium : trois bandes de courbes entrelacées, une par pièce."""
    made = []
    for band, (inner, outer) in enumerate(((0.36, 0.52), (0.54, 0.76), (0.78, 1.0))):
        for i in range(lines):
            t = i / lines
            pts = []
            for k in range(360):
                a = 2 * math.pi * k / 360
                wave = 0.5 + 0.5 * math.sin(petals * a + 2 * math.pi * t + band)
                pts.append(
                    (
                        radius * (inner + (outer - inner) * wave) * math.cos(a),
                        radius * (inner + (outer - inner) * wave) * math.sin(a),
                        0,
                    )
                )
            made.append(pts)
    return wire(name, made, thick, mat, parent, True, loc)


def key(ob, path, frame, value, index=-1):
    if index >= 0:
        getattr(ob, path)[index] = value
    else:
        setattr(ob, path, value)
    ob.keyframe_insert(path, index=index, frame=frame)


def light(kind, loc, power, color="#ffffff", size=1.0, target=None, spot=60, blend=0.6):
    d = bpy.data.lights.new("l", kind)
    d.energy, d.color = power, rgb(color)[:3]
    if kind == "AREA":
        d.size = size
    elif kind in ("SPOT", "POINT"):
        d.shadow_soft_size = size
    if kind == "SPOT":
        d.spot_size, d.spot_blend = math.radians(spot), blend
    ob = add("l", d, loc=loc)
    if target:
        ob.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    return ob


# ------------------------------------------------------------------ la salle
def hall():
    lathe("sol", [(0.0001, 0), (21.5, 0)], M_FLOOR, n=128)
    wire("anneaux", [ring(r, 220, 0.004) for r in (2.5, 2.62, 7.4, 7.5, 14.6, 14.75, 17.4)], 0.012, M_DIM, cyclic=True)
    ticks = []
    for i in range(120):
        a, r = 2 * math.pi * i / 120, 7.6
        ticks.append(
            [
                (r * math.cos(a), r * math.sin(a), 0.004),
                ((r + (0.35 if i % 10 else 0.8)) * math.cos(a), (r + (0.35 if i % 10 else 0.8)) * math.sin(a), 0.004),
            ]
        )
    wire("graduations", ticks, 0.008, M_DIM)

    tiers, radius, step = 13, 20.0, 1.12
    verts, faces, tints = [], [], []
    palette = [rgb(c) for c in ("#123b34", "#0e2f2a", "#174a41", "#1d3f4c", "#0b2622", "#2a4a44")] + [
        rgb("#8a6a22"),
        rgb("#5a1d18"),
    ]
    for tier in range(tiers):
        a = 0.0
        while a < 2 * math.pi:
            w = random.uniform(0.09, 0.26) * (1 if random.random() < 0.94 else 2.4)
            if random.random() < 0.02:
                a += 0.5 / radius
                continue
            h, d = random.uniform(0.68, 0.93), random.uniform(0.0, 0.12)
            tone = random.choices(palette, (9, 9, 7, 5, 9, 5, 1.4, 0.8))[0]
            half, z0 = w * 0.46 / radius, 0.42 + tier * step
            n = len(verts)
            for r in (radius - d, radius + 0.55):
                for ang in (a - half, a + half):
                    for z in (z0, z0 + h):
                        verts.append((r * math.cos(ang), r * math.sin(ang), z))
            quads = [(0, 1, 3, 2), (0, 2, 6, 4), (1, 5, 7, 3), (0, 4, 5, 1), (2, 3, 7, 6)]
            faces += [tuple(n + q for q in f) for f in quads]
            tints += [tone] * 20
            a += w / radius
    books = mesh("archives", verts, faces)
    layer = books.data.color_attributes.new("teinte", "FLOAT_COLOR", "CORNER")
    layer.data.foreach_set("color", [c for t in tints for c in t])
    m = material("dos", INK, 0.55)
    node = m.node_tree.nodes.new("ShaderNodeVertexColor")
    node.layer_name = "teinte"
    m.node_tree.links.new(node.outputs[0], m.node_tree.nodes["Principled BSDF"].inputs["Base Color"])
    books.data.materials.append(m)
    for tier in range(tiers + 1):
        z = 0.36 + tier * step
        lathe("tablette", [(radius - 0.12, z), (radius - 0.12, z + 0.05), (radius + 0.6, z + 0.05)], M_STONE, n=128)
        if tier % 2:
            wire("lisere", [ring(radius - 0.14, 256, z + 0.02)], 0.008, M_SHELF, cyclic=True)
    for i in range(24):
        a = 2 * math.pi * (i + 0.5) / 24
        p = box(
            "pilier",
            (0.34, 0.5, tiers * step + 1),
            M_STONE,
            loc=((radius - 0.2) * math.cos(a), (radius - 0.2) * math.sin(a), (tiers * step + 1) / 2),
            bevel=0.03,
        )
        p.rotation_euler.z = a + math.pi / 2


# ------------------------------------------------------------------ les pièces
def at(box_, depth=-0.05):  # à gauche du chiffre, pour qu'il reste lisible
    x0, y0, _x1, y1 = box_
    return ((x0 - 9) / PAGE_W - 0.5) * W, depth, H * (1 - (y0 + y1) / 2 / PAGE_H)


def slab(name, image, tint):
    base = add(name, None)
    box(name + " verre", (W, 0.07, H), glass(), base, (0, 0, H / 2), 0.012)
    wire(
        name + " bord",
        [[(-W / 2, -0.036, 0), (W / 2, -0.036, 0), (W / 2, -0.036, H), (-W / 2, -0.036, H)]],
        0.009,
        M_EDGE,
        base,
        True,
    )
    page = mesh(
        name + " encre",
        [(-W / 2, -0.04, 0), (W / 2, -0.04, 0), (W / 2, -0.04, H), (-W / 2, -0.04, H)],
        [(0, 1, 2, 3)],
        print_material(name, image, tint, 2.3),
        base,
    )
    uv = page.data.uv_layers.new()
    uv.data.foreach_set("uv", [0, 0, 1, 0, 1, 1, 0, 1])
    box(name + " socle", (W + 0.3, 0.42, 0.14), M_STONE, base, (0, 0, -0.07), 0.02)
    wire(name + " filet", [[(-W / 2 - 0.12, -0.215, -0.07), (W / 2 + 0.12, -0.215, -0.07)]], 0.01, M_LINE, base)
    return base


ARC = {"purchase_order": ((-4.5, 1.7), 30), "goods_received_note": ((0.0, 3.6), 0), "invoice": ((4.5, 1.7), -30)}
STACK = {"purchase_order": ((1.9, 5.6), 0), "goods_received_note": ((1.95, 2.8), 0), "invoice": ((2.0, 0.0), 0)}


def pieces():
    made = {}
    for name, start in ARC.items():
        ob = made[name] = slab(name, name + ".png", IVORY)
        for frame, (pose, yaw) in (
            (1, start),
            (138, start),
            (212, STACK[name]),
            (268, STACK[name]),
            (388, STACK[name]),
            (430, start),
        ):
            key(ob, "location", frame, (*pose, 0.15))
            key(ob, "rotation_euler", frame, (0, 0, math.radians(yaw)))
    return made


def reading(invoice):
    """Le trait de lecture descend, chaque valeur lue s'encadre à sa vraie place."""
    top, end = 58, 116
    bar = box("lecture", (W + 0.16, 0.02, 0.014), M_KEYED, invoice, (0, -0.07, H))
    bar.color = (*rgb(BRASS)[:3], 0)
    for frame, z, a in ((top - 6, H, 0), (top, H, 1), (end, 0.9, 1), (end + 8, 0.6, 0)):
        key(bar, "location", frame, (0, -0.07, z))
        key(bar, "color", frame, (*rgb(BRASS)[:3], a))
    for path, _value, b in FIELDS["invoice"]:
        x0, y0, x1, y1 = b[0] - 3, b[1] - 1.5, b[2] + 3, b[3] + 1.5
        px = [
            ((x / PAGE_W - 0.5) * W, -0.06, H * (1 - y / PAGE_H)) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
        ]
        wrong = path.endswith(("lines/0/unit_price", "lines/1/quantity"))
        frame = wire("champ", [px], 0.0065 if wrong else 0.0045, M_RED if wrong else M_KEYED, invoice, True)
        z = H * (1 - y0 / PAGE_H)
        seen = top + (end - top) * (H - z) / (H - 0.9)
        tint = rgb(BRASS)[:3]
        for f, a in ((1, 0), (seen, 0), (seen + 3, 0.9), (seen + 14, 0.35), (380, 0.35), (420, 0)):
            key(frame, "color", f, (*tint, a))
        if wrong:
            key(frame, "color", 196, (*tint, 0.35))
            key(frame, "color", 214, (*rgb(RED)[:3], 1))
            key(frame, "color", 380, (*rgb(RED)[:3], 1))


def value(piece, path):
    return next(b for p, _v, b in FIELDS[piece] if p.endswith(path))


def threads():
    """Un fil par valeur comparée : laiton quand les pièces concordent, rouge sinon."""
    order = ("invoice", "goods_received_note", "purchase_order")
    qty = {"goods_received_note": "quantity_received"}
    rows = [([(p, f"lines/{i}/{qty.get(p, 'quantity')}") for p in order], i == 1) for i in range(3)]
    rows += [([(p, f"lines/{i}/unit_price") for p in order if p != "goods_received_note"], i == 0) for i in range(3)]
    rows += [([("goods_received_note", "receipt_date"), ("purchase_order", "expected_delivery_date")], True)]
    for i, (points, wrong) in enumerate(rows):
        path = []
        for piece, field in points:
            (x, y), _yaw = STACK[piece]
            px, depth, pz = at(value(piece, field))
            path.append((x + px, y + depth, pz + 0.15))
        fine = []
        for a, b in itertools.pairwise(path):
            for k in range(24):
                u = k / 23
                sag = 0.10 * math.sin(math.pi * u)
                fine.append((a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u - sag * 0.4))
        ob = wire("fil", [fine], 0.012 if wrong else 0.006, M_RED if wrong else M_KEYED)
        ob.data.use_fill_caps = True
        for f, v in ((206 + i * 2, 0.0), (232 + i, 1.0)):
            key(ob.data, "bevel_factor_end", f, v)
        tint = rgb(RED if wrong else BRASS)[:3]
        for f, a in ((200, 0), (207 + i * 2, 1 if wrong else 0.55), (352, 1 if wrong else 0.4), (384, 0)):
            key(ob, "color", f, (*tint, a))
        for a in path:
            dot = lathe(
                "point",
                [(0.0001, -0.02), (0.014, -0.014), (0.02, 0), (0.014, 0.014), (0.0001, 0.02)],
                M_RED if wrong else M_KEYED,
                loc=a,
                n=20,
            )
            for f, v in ((214 + i * 2, 0), (224 + i * 2, 1), (352, 1), (384, 0)):
                key(dot, "color", f, (*tint, v))


# ------------------------------------------------------------------ le contrat
BOOK = (
    Matrix.Translation((9.2, 11.6, 2.35))
    @ Matrix.Rotation(math.radians(-38), 4, "Z")
    @ Matrix.Rotation(math.radians(62), 4, "X")
)
PW, PH = 2.5, 3.54


def book():
    before = set(scene.objects)
    root = add("contrat", None)
    root.matrix_world = BOOK
    n = 28

    def page(side, image):
        prof = [
            (
                PW * i / n,
                0.17 * math.exp(-((i / n - 0.16) ** 2) / 0.03) + 0.10 * (1 - i / n) - (0.27 * math.exp(-(i / n) * 26)),
            )
            for i in range(n + 1)
        ]
        v = [(side * x, y, z) for x, z in prof for y in (-PH / 2, PH / 2)]
        f = [
            (2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1) if side > 0 else (2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2)
            for i in range(n)
        ]
        ob = mesh("page", v, f, None, root, smooth=True)
        uv = ob.data.uv_layers.new()
        for loop in ob.data.loops:
            i, top = divmod(loop.vertex_index, 2)
            uv.data[loop.index].uv = (i / n if side > 0 else 1 - i / n, top)
        m = material("papier " + image, IVORY, 0.75)
        tex = m.node_tree.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(str(OUT / "tex" / image))
        p = m.node_tree.nodes["Principled BSDF"]
        warm = m.node_tree.nodes.new("ShaderNodeMix")
        warm.data_type, warm.blend_type = "RGBA", "MULTIPLY"
        warm.inputs[0].default_value = 1
        warm.inputs[7].default_value = rgb("#efe6cf")
        dark = m.node_tree.nodes.new("ShaderNodeGamma")  # l'encre du contrat doit se lire de loin
        dark.inputs[1].default_value = 2.4
        m.node_tree.links.new(tex.outputs[0], dark.inputs[0])
        m.node_tree.links.new(dark.outputs[0], warm.inputs[6])
        m.node_tree.links.new(warm.outputs[2], p.inputs["Base Color"])
        m.node_tree.links.new(warm.outputs[2], p.inputs["Emission Color"])
        p.inputs["Emission Strength"].default_value = 0.02
        p.inputs["Specular IOR Level"].default_value = 0.1
        ob.data.materials.append(m)
        return prof

    prof = page(1, "contrat1.png")
    box("cahier", (PW - 0.02, PH - 0.02, 0.2), M_PAPER_SIDE, root, (PW / 2, 0, -0.115))
    box("contreplat", (PW, PH, 0.03), material("doublure", "#0c2f29", 0.6), root, (-PW / 2, 0, -0.2), 0.01)
    rosette("ex-libris", 0.78, 0.004, M_DIM, root, (-PW / 2 - 0.05, -0.75, -0.17), lines=9)
    edge = [
        (-PW + 0.14, -PH / 2 + 0.14, -0.18),
        (-0.2, -PH / 2 + 0.14, -0.18),
        (-0.2, PH / 2 - 0.14, -0.18),
        (-PW + 0.14, PH / 2 - 0.14, -0.18),
    ]
    wire("filet du plat", [edge], 0.006, M_DIM, root, True)
    box("plat", (2 * PW + 0.2, PH + 0.2, 0.06), M_COVER, root, (0, 0, -0.25), 0.02)
    box("dos", (0.16, PH + 0.2, 0.1), M_BRASS, root, (0, 0, -0.3), 0.02)
    # Pied du lutrin.
    lathe(
        "pied",
        [(0.95, 0), (0.95, 0.08), (0.3, 0.16), (0.16, 0.5), (0.14, 1.5), (0.5, 1.75)],
        M_BRASS,
        loc=(9.45, 11.95, 0),
    )

    def on_page(px, py, lift=0.02):
        x = px / 595 * PW
        k = min(n - 1, int(x / PW * n))
        u = x / PW * n - k
        return Vector((x, PH * (0.5 - py / 842), prof[k][1] * (1 - u) + prof[k + 1][1] * u + lift))

    # La phrase citée, soulignée à sa place : article 4.2, page 2.
    under = wire("souligne", [[on_page(49 + (446) * i / 40, 177.0) for i in range(41)]], 0.012, M_RED, root)
    for f, v in ((326, 0.0), (358, 1.0)):
        key(under.data, "bevel_factor_end", f, v)
    for f, a in ((320, 0), (328, 1), (384, 1), (402, 0)):
        key(under, "color", f, (*rgb(RED)[:3], a))
    # Le fil rouge part du prix refusé et mène à l'article.
    (sx, sy), _ = STACK["invoice"]
    px, depth, pz = at(value("invoice", "lines/0/unit_price"))
    a = Vector((sx + px, sy + depth, pz + 0.15))
    d = BOOK @ on_page(44, 177)
    b, c = a + Vector((1.2, -2.2, 0.9)), BOOK @ (on_page(44, 177) + Vector((-3.6, 0.5, 1.1)))
    pts = []
    for i in range(121):
        t = i / 120
        q = a * (1 - t) ** 3 + b * 3 * t * (1 - t) ** 2 + c * 3 * t * t * (1 - t) + d * t**3
        pts.append(tuple(q))
    line = wire("fil du contrat", [pts], 0.014, M_RED)
    for f, v in ((244, 0.0), (330, 1.0)):
        key(line.data, "bevel_factor_end", f, v)
    for f, k in ((243, 0), (248, 1), (372, 1), (396, 0)):
        key(line, "color", f, (*rgb(RED)[:3], k))
    # La lampe du contrat s'allume quand le fil arrive.
    lamp = light("SPOT", (7.4, 8.6, 8.2), 0, "#ffe2b0", 0.5, tuple(BOOK @ Vector((0.7, 0.2, 0))), 44, 0.9)
    for f, w in ((1, 0), (276, 0), (326, 620), (386, 620), (412, 0)):
        lamp.data.energy = w
        lamp.data.keyframe_insert("energy", frame=f)
    for ob in [o for o in scene.objects if o not in before]:
        for f, off in ((1, True), (270, False), (425, True)):
            key(ob, "hide_render", f, off)


# ------------------------------------------------------------------ la décision
def decision():
    rosette("gravure au sol", 2.35, 0.007, M_DIM, loc=(0, 0, 0.008))
    for deg in (90 + 69, 90, 90 - 69):
        a = math.radians(deg)
        lines = [
            [(r * math.cos(a) - k * math.sin(a), r * math.sin(a) + k * math.cos(a), 0.006) for r in (2.62, 19.6)]
            for k in (-0.16, 0.16)
        ]
        wire("route", lines, 0.016, M_LINE)
    out = [[(k, -2.62, 0.006), (k, -19.6, 0.006)] for k in (-0.16, 0.16)]
    wire("route", out, 0.016, M_LINE)

    rise = add("table", None)
    for f, z in ((1, -1.6), (392, -1.6), (452, 0.0)):
        key(rise, "location", f, (0, 0, z))
    lathe(
        "fut",
        [
            (1.5, 0),
            (1.5, 0.1),
            (1.15, 0.2),
            (1.05, 0.95),
            (1.62, 1.1),
            (1.66, 1.16),
            (1.66, 1.24),
            (1.6, 1.28),
            (0.0001, 1.28),
        ],
        M_STONE,
        rise,
    )
    wire("fut filet", [ring(1.665, 160, 1.2)], 0.012, M_LINE, rise, True)
    sheet = mesh(
        "facture posée",
        [(-0.62, -0.877, 1.292), (0.62, -0.877, 1.292), (0.62, 0.877, 1.292), (-0.62, 0.877, 1.292)],
        [(0, 1, 2, 3)],
        None,
        rise,
    )
    sheet.data.uv_layers.new().data.foreach_set("uv", [0, 0, 1, 0, 1, 1, 0, 1])
    sheet.rotation_euler.z = math.radians(-14)
    m = material("facture papier", IVORY, 0.7)
    tex = m.node_tree.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(str(OUT / "tex" / "papier_invoice.png"))
    dark = m.node_tree.nodes.new("ShaderNodeGamma")
    dark.inputs[1].default_value = 3
    dim = m.node_tree.nodes.new("ShaderNodeMix")
    dim.data_type, dim.blend_type = "RGBA", "MULTIPLY"
    dim.inputs[0].default_value, dim.inputs[7].default_value = 1, rgb("#cfc6ae")
    m.node_tree.links.new(tex.outputs[0], dark.inputs[0])
    m.node_tree.links.new(dark.outputs[0], dim.inputs[6])
    m.node_tree.links.new(dim.outputs[2], m.node_tree.nodes["Principled BSDF"].inputs["Base Color"])
    sheet.data.materials.append(m)

    glow = light("AREA", (-2.6, -2.2, 4.2), 0, "#ffd89a", 1.6, (0.1, 0, 2.3))
    glow.data.volume_factor = 0
    for f, w in ((1, 0), (430, 0), (481, 120)):
        glow.data.energy = w
        glow.data.keyframe_insert("energy", frame=f)
    # Le sceau reste suspendu : il attend une personne.
    seal = add("sceau", None, parent=rise)
    lathe(
        "sceau corps",
        smooth(
            [
                (0.0001, 0),
                (0.44, 0),
                (0.46, 0.02),
                (0.46, 0.12),
                (0.42, 0.16),
                (0.2, 0.22),
                (0.13, 0.34),
                (0.12, 0.52),
                (0.2, 0.72),
                (0.23, 0.86),
                (0.2, 1.0),
                (0.1, 1.09),
                (0.0001, 1.11),
            ]
        ),
        M_BRASS,
        seal,
        n=128,
    )
    rosette("sceau gravure", 0.4, 0.004, M_LINE, seal, (0, 0, -0.006), lines=7)
    for ob in (seal, *seal.children):
        for f, off in ((1, True), (396, False)):
            key(ob, "hide_render", f, off)
    for f, z, turn in ((1, 12, 0), (404, 12, 0), (481, 2.0, 200)):
        key(seal, "location", f, (0.1, -0.05, z))
        key(seal, "rotation_euler", f, (math.radians(-13), math.radians(7), math.radians(turn)))


# ------------------------------------------------------------------ air, lumière, caméra
def air():
    dust = []
    for _ in range(900):
        r, a = 17 * math.sqrt(random.random()), random.uniform(0, 2 * math.pi)
        dust.append((r * math.cos(a), r * math.sin(a), random.uniform(0.3, 11), random.uniform(0.002, 0.006)))
    v, f = [], []
    for x, y, z, s in dust:
        n = len(v)
        v += [(x + s, y, z), (x - s, y, z), (x, y + s, z), (x, y - s, z), (x, y, z + s), (x, y, z - s)]
        f += [
            (n + a, n + b, n + c)
            for a, b, c in ((0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4), (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5))
        ]
    ob = mesh("poussiere", v, f, material("poussiere", BRASS, 0.5, 0, "#f0d8a0", 2.4))
    key(ob, "rotation_euler", 1, (0, 0, 0))
    key(ob, "rotation_euler", 481, (0, 0, 0.12))

    world = bpy.data.worlds.new("nuit")
    scene.world = world
    world.use_nodes = True
    nodes = world.node_tree.nodes
    nodes["Background"].inputs[0].default_value = rgb("#0a2a26")
    nodes["Background"].inputs[1].default_value = 0.55
    fog = nodes.new("ShaderNodeVolumeScatter")
    fog.inputs["Color"].default_value = rgb("#8fc9b8")
    fog.inputs["Density"].default_value = 0.02
    fog.inputs["Anisotropy"].default_value = 0.35
    world.node_tree.links.new(fog.outputs[0], nodes["World Output"].inputs["Volume"])

    light("AREA", (0, 0, 15), 2600, "#cfeee4", 9, (0, 0, 0))
    for x, y in ((-4.5, 1.7), (0, 3.6), (4.5, 1.7)):
        light("SPOT", (x * 1.2, y + 3.4, 11), 3200, "#ffe6bd", 0.3, (x, y, 1.5), 34, 0.9)
    light("SPOT", (-3.4, -3.0, 11), 2600, "#ffe2b0", 0.6, (0, 0, 1), 22, 0.9)
    for i in range(8):
        a = 2 * math.pi * i / 8 + 0.3
        light(
            "SPOT",
            (14.5 * math.cos(a), 14.5 * math.sin(a), 0.3),
            2600,
            "#e8b968",
            0.6,
            (20 * math.cos(a), 20 * math.sin(a), 6.5),
            95,
            1.0,
        )


def camera():
    data = bpy.data.cameras.new("vue")
    data.dof.use_dof = True
    cam, aim = add("vue", data), add("cible", None)
    scene.camera = cam
    data.dof.focus_object = aim
    track = cam.constraints.new("TRACK_TO")
    track.target, track.track_axis, track.up_axis = aim, "TRACK_NEGATIVE_Z", "UP_Y"
    #        image  position             cible               focale  ouverture
    shots = [
        (1, (0.0, -13.4, 1.7), (0.0, 1.0, 3.15), 27, 4.0),
        (60, (-0.5, -7.6, 2.1), (1.5, 2.0, 2.9), 30, 4.0),
        (121, (1.05, -3.35, 2.75), (3.15, 1.4, 2.72), 38, 2.8),
        (180, (-1.8, -5.6, 3.2), (1.6, 1.6, 2.7), 34, 3.2),
        (241, (-2.75, -4.7, 4.0), (0.5, 1.55, 2.75), 33.5, 4.0),
        (300, (1.8, 1.5, 4.9), (6.8, 9.2, 2.9), 32, 4.0),
        (361, (6.55, 6.35, 4.95), (8.86, 11.25, 3.25), 37, 5.6),
        (420, (3.2, -2.6, 4.3), (0.7, 3.4, 2.3), 29, 4.0),
        (481, (-2.9, -5.7, 3.75), (-1.35, 0.4, 1.75), 34, 2.8),
    ]
    if TALL:  # le sujet passe au centre, dans la moitié haute : le texte est dessous
        aims = {
            1: (0.0, 1.0, 1.1),
            60: (3.0, 2.0, 1.4),
            121: (4.35, 1.4, 1.75),
            180: (2.4, 1.6, 1.6),
            241: (1.75, 1.0, 1.7),
            300: (8.6, 10.6, 1.6),
            361: (10.1, 10.6, 2.5),
            420: (0.7, 3.4, 1.2),
            481: (0.0, 0.1, 0.55),
        }
        back = {1: 1.12, 121: 1.35, 241: 1.25, 361: 1.2, 481: 1.05}
        shots = [
            (f, tuple(a + (c - a) * back.get(f, 1.0) for c, a in zip(pos, aims[f])), aims[f], lens * 0.86, stop)
            for f, pos, _look, lens, stop in shots
        ]
    for frame, pos, look, lens, stop in shots:
        key(cam, "location", frame, pos)
        key(aim, "location", frame, look)
        key(data, "lens", frame, lens)
        data.dof.aperture_fstop = stop
        data.dof.keyframe_insert("aperture_fstop", frame=frame)
    # La caméra s'arrête en douceur à chaque étape.
    for ob in (cam, aim):
        for layer in ob.animation_data.action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for curve in bag.fcurves:
                        for k in curve.keyframe_points:
                            if round(k.co[0]) in STOPS:
                                k.handle_left_type = k.handle_right_type = "FREE"
                                k.handle_left = (k.co[0] - 24, k.co[1])
                                k.handle_right = (k.co[0] + 24, k.co[1])


hall()
made = pieces()
reading(made["invoice"])
threads()
book()
decision()
air()
camera()

r = scene.render
r.engine = "BLENDER_EEVEE"
r.resolution_x, r.resolution_y = WIDTH, round(WIDTH * (16 / 9 if TALL else 9 / 16))
r.image_settings.file_format = "PNG"
r.image_settings.compression = 10
r.use_overwrite = False
scene.eevee.taa_render_samples = SAMPLES
scene.eevee.use_raytracing = True
scene.eevee.shadow_ray_count, scene.eevee.shadow_step_count = 3, 8
scene.eevee.volumetric_end = 45
scene.eevee.volumetric_tile_size, scene.eevee.volumetric_samples = "4", 96
scene.view_settings.view_transform = "AgX"
scene.view_settings.look = "AgX - Medium High Contrast"
scene.view_settings.exposure = 0.55
scene.frame_start, scene.frame_end = 1, 481
if "-" in FRAMES:
    a, b = map(int, FRAMES.split("-"))
    todo = range(a, b + 1)
else:
    todo = map(int, FRAMES.split(","))
for f in todo:
    target = OUT / f"{'h' if TALL else 'w'}{WIDTH}" / f"{f:04}.png"
    if target.exists():
        continue
    scene.frame_set(f)
    r.filepath = str(target)
    bpy.ops.render.render(write_still=True)
