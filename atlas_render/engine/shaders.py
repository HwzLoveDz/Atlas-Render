"""Procedural PCB finishes. Geometry and texture coordinates are in millimetres."""

import bpy

PALETTES = {
    "green": ["01513b", "03392b", "064331"],
    "blue": ["063c79", "042142", "0c3561"],
    "black": ["191e21", "0e1214", "171a1c"],
    "white": ["ebece5", "d6d7cd", "dfdfd6"],
    "red": ["a42620", "640e13", "790d14"],
    "purple": ["493489", "251850", "39266a"],
}


def linear(v):
    return ((v + 0.055) / 1.055) ** 2.4 if v > 0.04045 else v / 12.92


def rgb(v):
    return tuple(linear(int(v[i : i + 2], 16) / 255) for i in [0, 2, 4]) + (1.0,)


def node(t, k, x, y):
    n = t.nodes.new(k)
    n.location = (x, y)
    return n


def plug(t, n, i, e):
    if isinstance(e, bpy.types.NodeSocket):
        t.links.new(e, n.inputs[i])
    else:
        n.inputs[i].default_value = e


def mathop(t, a, v, q, x, y):
    n = node(t, "ShaderNodeMath", x, y)
    n.operation = a
    plug(t, n, 0, v)
    plug(t, n, 1, q)
    return n.outputs[0]


def noise(t, w, vec, x, y, detail=3):
    n = node(t, "ShaderNodeTexNoise", x, y)
    plug(t, n, "Vector", vec)
    plug(t, n, "Scale", w)
    plug(t, n, "Detail", detail)
    plug(t, n, "Roughness", 0.59)
    return n.outputs["Fac"]


def shift(t, o, center, v, x, y):
    return mathop(t, "ADD", mathop(t, "MULTIPLY", o, v, x, y), center - v * 0.5, x + 171, y)


def sha(
    name,
    col,
    rough,
    metal=0,
    mi=0,
    grain=40,
    bump=0.001,
    roughvar=0.08,
    coat=0,
    aniso=0,
    sub=0,
    stretch=None,
    var=0.12,
):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.diffuse_color = rgb(col)
    m.metallic = metal
    m.roughness = rough
    t = m.node_tree
    pr = t.nodes.get("Principled BSDF")
    pr.location = (420, 160)
    t.nodes.get("Material Output").location = (750, 160)
    for k, v in [
        ("Base Color", rgb(col)),
        ("Metallic", metal),
        ("Roughness", rough),
        ("Specular IOR Level", 0.43),
        ("Coat Weight", coat),
        ("Coat Roughness", 0.23),
        ("Anisotropic", aniso),
        ("Subsurface Weight", sub),
    ]:
        if k in pr.inputs:
            plug(t, pr, k, v)
    if sub:
        plug(t, pr, "Subsurface Radius", (1, 0.78, 0.54))
        plug(t, pr, "Subsurface Scale", 0.132)
    if not mi:
        return m
    co = node(t, "ShaderNodeTexCoord", -1350, -100)
    v = co.outputs["Object"]
    if stretch:
        mapping = node(t, "ShaderNodeVectorMath", -1120, -120)
        mapping.operation = "MULTIPLY"
        plug(t, mapping, 0, v)
        plug(t, mapping, 1, stretch)
        v = mapping.outputs[0]
    n = noise(t, grain, v, -874, -195, 2.2)
    if name in ["Routed FR4"]:
        wav = node(t, "ShaderNodeTexWave", -1080, 520)
        wav.bands_direction = "Z"
        plug(t, wav, "Vector", co.outputs["Object"])
        plug(t, wav, "Scale", 3.4)
        plug(t, wav, "Distortion", 2.4)
        plug(t, wav, "Detail", 3.0)
        plug(t, wav, "Detail Scale", 4.6)
        n = mathop(
            t, "ADD", n, mathop(t, "MULTIPLY", wav.outputs["Fac"], 0.45, -1070, 400), -750, 420
        )
    if name in [
        "Solder resist above copper",
        "Solder resist on FR4",
        "Silk | warm white",
        "Reflow / silver tin",
        "Dipped terminals",
        "Routed FR4",
    ]:
        fine = noise(t, 5.4 if metal < 0.5 else 7.75, v, -857, -610, 2.2)
        n = mathop(
            t,
            "ADD",
            n,
            mathop(t, "MULTIPLY", fine, 2.05 if metal < 0.5 else 2.6, -581, -534),
            -363,
            -153,
        )
    q = noise(t, mi, v, -870, 160, 2.7)
    if name in ("Fired magnetic composite", "Electrode / silver wrap", "SIP / reflow"):
        # A different finish on the coarse sintered body and uneven plated ends
        fleck = noise(t, 23.5 if metal < 0.75 else 15.75, v, -991, 1120, 3.7)
        grain2 = noise(t, 58.4, v, -1020, 852, 2.3)
        luster = mathop(
            t,
            "ADD",
            mathop(t, "MULTIPLY", fleck, 0.59, -710, 918),
            mathop(t, "MULTIPLY", grain2, 0.41, -710, 1100),
            -500,
            900,
        )
        q = mathop(
            t,
            "ADD",
            mathop(t, "MULTIPLY", q, 0.33, -521, 759),
            mathop(t, "MULTIPLY", luster, 0.67, -340, 940),
            -193,
            880,
        )
        n = mathop(t, "ADD", n, mathop(t, "MULTIPLY", fleck, 1.55, -450, -1008), -183, -730)
        # Grains remain distinct in the close-up view. Dull core and irregular facets are physically separate from the dipped ends.
        vf = node(t, "ShaderNodeTexVoronoi", -1090, 1480)
        vf.feature = "F1"
        plug(t, vf, "Scale", 38.4 if metal < 0.75 else 55.2)
        plug(t, vf, "Vector", v)
        flakes = node(t, "ShaderNodeSeparateXYZ", -855, 1490)
        plug(t, flakes, 0, vf.outputs["Color"])
        fl = flakes.outputs["X"]
        cutoff = mathop(t, "GREATER_THAN", fl, 0.856 if metal < 0.75 else 0.81, -665, 1611)
        kicks = mathop(t, "MULTIPLY", cutoff, 0.264 if metal < 0.75 else 0.145, -496, 1611)
        speck = mathop(t, "ADD", mathop(t, "MULTIPLY", fl, 0.32, -480, 1454), kicks, -288, 1562)
        q = mathop(t, "ADD", mathop(t, "MULTIPLY", q, 0.606, -307, 1367), speck, -97, 1410)
        n = mathop(
            t, "ADD", n, mathop(t, "MULTIPLY", vf.outputs["Distance"], 0.54, -461, -1330), -238, -1003
        )
    if name == "Routed FR4":
        # Exposed glass/resin plies after edge routing
        layer = node(t, "ShaderNodeTexWave", -1300, 940)
        layer.bands_direction = "Z"
        for key, val in [
            ("Vector", co.outputs["Object"]),
            ("Scale", 1.38),
            ("Distortion", 0.82),
            ("Detail", 2.35),
            ("Detail Scale", 2.35),
        ]:
            plug(t, layer, key, val)
        q = mathop(
            t,
            "ADD",
            mathop(t, "MULTIPLY", q, 0.79, -950, 680),
            mathop(t, "MULTIPLY", layer.outputs["Fac"], 0.21, -960, 930),
            -710,
            760,
        )
    if name in [
        "Natural PA6T",
        "Black LCP",
        "Module carrier",
        "Carbon epoxy",
        "Inductor | molded ferrite",
        "ENIG",
        "Silk | warm white",
    ]:
        fleck = noise(
            t, 9 if name == "Natural PA6T" else 10.3, co.outputs["Object"], -950, -1170, 2.7
        )
        n = mathop(t, "ADD", n, mathop(t, "MULTIPLY", fleck, 1.3, -650, -990), -380, -885)
    if name.startswith("Sintered MLCC"):
        q = mathop(
            t,
            "ADD",
            mathop(t, "MULTIPLY", q, 0.66, -935, 655),
            mathop(t, "MULTIPLY", noise(t, 12.5, v, -1320, 990), 0.34, -940, 936),
            -710,
            720,
        )
    r = shift(t, q, rough, roughvar, -450, 130)
    plug(t, pr, "Roughness", r)
    colornode = node(t, "ShaderNodeVectorMath", -115, 350)
    colornode.operation = "SCALE"
    plug(t, colornode, 0, rgb(col)[:3])
    plug(t, colornode, "Scale", shift(t, q, 1, var, -518, 356))
    plug(t, pr, "Base Color", colornode.outputs[0])
    if bump:
        b = node(t, "ShaderNodeBump", 85, -100)
        plug(t, b, "Distance", bump)
        plug(t, b, "Strength", 0.55)
        plug(t, b, "Height", n)
        if name in (
            "Natural PA6T",
            "Black LCP",
            "Carbon epoxy",
            "Module carrier",
            "Routed FR4",
            "Wetted pad edge",
        ):
            bv = node(t, "ShaderNodeBevel", -160, -444)
            bv.samples = 3
            plug(
                t,
                bv,
                "Radius",
                {
                    "Natural PA6T": 0.059,
                    "Black LCP": 0.048,
                    "Carbon epoxy": 0.029,
                    "Solder resist above copper": 0.012,
                    "Silk | warm white": 0.008,
                    "Routed FR4": 0.016,
                    "Wetted pad edge": 0.015,
                }.get(name, 0.017),
            )
            plug(t, b, "Normal", bv.outputs[0])
        plug(t, pr, "Normal", b.outputs[0])
        if coat:
            plug(t, pr, "Coat Normal", b.outputs[0])
    return m


def materials(palette="green", finish="enig", ink=None, custom=None):
    colors = custom or PALETTES[palette]
    if len(colors) != 3 or any(len(c) != 6 for c in colors):
        raise ValueError(
            "Provide three six-digit colors for mask on copper, mask over FR4 and via dimples"
        )
    ink = ink or ("181a1b" if palette == "white" else "edede4")
    mats = {
        "resin": sha(
            "Solder resist above copper",
            colors[0],
            0.30,
            0.097,
            3.8,
            24,
            0.0052,
            0.172,
            0.235,
            var=0.18,
        ),
        "maskdeep": sha(
            "Solder resist on FR4", colors[1], 0.335, 0.05, 3.8, 28, 0.0049, 0.125, 0.214, var=0.19
        ),
        "resinpit": sha("Via dimple", colors[2], 0.36, 0.03, 7, 28, 0.0015, 0.09, 0.29),
        "laminate": sha(
            "Routed FR4",
            "96825c",
            0.64,
            0.0,
            4.9,
            10.5,
            0.014,
            0.23,
            stretch=(1.25, 1.25, 3.8),
            var=0.81,
        ),
        "gold": sha("ENIG", "ffbf4c", 0.224, 0.958, 6.5, 42, 0.0011, 0.122, 0.035, var=0.125),
        "barrel": sha("Castellated thru barrels", "c3934b", 0.32, 0.86, 4, 60, 0.002, 0.13),
        "ink": sha("Silk | warm white", ink, 0.49, 0.0, 9, 45, 0.0052, 0.19, 0.03, var=0.09),
        "wetting": sha(
            "Wetted pad edge", "b5b7b7", 0.240, 0.963, 10, 43, 0.00193, 0.135, 0.015, var=0.19
        ),
        "solder": sha(
            "Reflow / silver tin", "b8bab9", 0.201, 0.965, 9, 48, 0.00132, 0.121, 0.0, var=0.22
        ),
        "nickel": sha("Dipped terminals", "b1b0aa", 0.288, 0.948, 8, 47, 0.0016, 0.133, var=0.18),
        "stamped": sha(
            "Bent leads",
            "ccccce",
            0.221,
            0.98,
            12,
            63,
            0.0012,
            0.21,
            0,
            0.32,
            stretch=(1.4, 0.6, 1),
            var=0.115,
        ),
        "contact": sha("Socket contacts", "eab65d", 0.28, 0.964, 11, 52, 0.00174, 0.156),
        "nylon": sha(
            "Natural PA6T", "e3ddc9", 0.335, 0, 6, 31, 0.0053, 0.139, 0.1, sub=0.175, var=0.19
        ),
        "pa_black_matte": sha(
            "PA | satin graphite", "14181c", 0.454, 0, 7.7, 62, 0.004, 0.135, 0.05, var=0.35
        ),
        "ni_au": sha(
            "Terminal | Au over Ni",
            "ffc569",
            0.217,
            0.97,
            9,
            56,
            0.0015,
            0.135,
            0,
            0.28,
            stretch=(2.2, 0.52, 1),
            var=0.112,
        ),
        "ni_sn": sha(
            "Anchor | Sn over Ni",
            "c5c8c7",
            0.254,
            0.96,
            7,
            46,
            0.0014,
            0.158,
            0,
            0.36,
            stretch=(0.42, 2.7, 1),
            var=0.13,
        ),
        "lcp": sha("Black LCP", "16191b", 0.356, 0.03, 6.1, 34, 0.006, 0.18, 0.086, var=0.38),
        "epoxy": sha("Carbon epoxy", "1f2022", 0.49, 0.025, 17.2, 39, 0.007, 0.26, var=0.96),
        "dot": sha("Index dimple", "141416", 0.452, 0.05, 4, 48, 0.003),
        "resblack": sha("Resistor glass", "171819", 0.39, 0.08, 14, 47, 0.0038, 0.105, 0.04),
        "alumina": sha("Alumina", "dfded0", 0.51, 0, 16, 53, 0.003, 0.12),
        "interposer": sha(
            "SIP / laminate edge", "29625d", 0.40, 0.055, 16, 37, 0.004, 0.17, 0.032, var=0.34
        ),
        "microgreen": sha(
            "SIP / blue green mask", "114743", 0.298, 0.09, 8, 32, 0.0035, 0.14, 0.18, var=0.22
        ),
        "coreline": sha("SIP / laminate line", "498182", 0.411, 0.25, 10, 44, 0.004, 0.14, var=0.2),
        "magcore": sha(
            "Fired magnetic composite",
            "514e4f",
            0.477,
            0.436,
            9.75,
            45,
            0.0102,
            0.472,
            0.015,
            var=1.59,
        ),
        "electrode": sha(
            "Electrode / silver wrap", "bdbdba", 0.298, 0.947, 9, 46, 0.0091, 0.411, 0.047, var=0.96
        ),
        "leadplate": sha("SIP / plating", "aeafac", 0.29, 0.93, 10, 44, 0.0023, 0.2, var=0.19),
        "modulejoint": sha("SIP / reflow", "bcbdba", 0.238, 0.945, 10, 35, 0.0021, 0.173, var=0.26),
        "module": sha("Module carrier", "242528", 0.495, 0.05, 6, 73, 0.0045, 0.125, var=0.29),
        "ferrite": sha(
            "Inductor | molded ferrite", "393a38", 0.535, 0.17, 6, 59, 0.0056, 0.26, var=0.58
        ),
        "crystal": sha("Ceramic crystal base", "39374a", 0.4, 0.1, 6, 58, 0.0016),
        "seal": sha("Lid seam", "b09a65", 0.32, 0.88, 7, 75, 0.001),
        "brushed": sha(
            "Kovar can", "bcbebd", 0.354, 0.91, 8, 72, 0.0018, 0.16, 0, 0.56, stretch=(0.22, 1.5, 1)
        ),
        "laserMetal": sha("Can print", "474a4c", 0.57, 0.4, 4, 42, 0.002),
        "mark": sha("Laser | mineral grey", "858275", 0.58, 0, 10, 52, 0.003, 0.18, var=0.55),
        "muted": sha("Assembly mark", "9b9787", 0.61, 0.03, 14, 78, 0.003, var=0.4),
        "submark": sha("Assembly trace", "7f7e70", 0.58, 0.06, 11, 39, 0.003, var=0.52),
    }
    for i, c in enumerate(["845636", "966542", "a67b53", "947351"], start=1):
        mats["ceramic" + str(i)] = sha(
            "Sintered MLCC " + str(i),
            c,
            0.319,
            0.018,
            4.5,
            41,
            0.0039,
            0.22,
            0.083,
            sub=0.028,
            var=0.61,
        )

    if finish == "hasl":
        mats["gold"] = sha("HASL", "bdbdc0", 0.274, 0.942, 8, 42, 0.003, 0.195, var=0.20)
        mats["barrel"] = sha("Plated barrel / HASL", "999a9a", 0.356, 0.836, 6, 25, 0.002, 0.147)
    elif finish in ("copper", "osp"):
        mats["gold"] = sha("Copper", "c38151", 0.29, 0.934, 9, 47, 0.0021, 0.187, var=0.18)
        mats["barrel"] = sha("Copper wall", "a46742", 0.338, 0.86, 6, 22, 0.0024, 0.145)
    elif finish != "enig":
        raise ValueError("Unknown exposed metal finish: " + str(finish))
    return mats


# Centre, width, height, power and tint in the calibrated small-board rig.
LIGHTS = [
    ("Key", (-28, -11, 30), (-3, 0, 0), 25, 13, 23200, (1, 0.945, 0.89)),
    ("Edge strip", (1, 29, 17), (-4, 0, 0), 36, 5, 14500, (0.76, 0.87, 1)),
    ("Right bounce", (30, -4, 17), (-4, 0, 0.5), 6, 23, 6200, (0.83, 0.9, 1)),
    ("Rake", (-3, -32, 4), (-4, -7, 1.4), 23, 6, 4080, (0.97, 0.985, 1)),
    ("Sliver", (34, 8, 39), (-4, 0, 1), 7, 34, 9200, (1, 0.97, 0.92)),
    ("Ceiling", (0, 12, 50), (-5, 1, 0), 34, 21, 4300, (1, 0.98, 0.95)),
    ("Long reflection", (-36, -12, 8), (-5, 0, 2), 3, 19, 3750, (1, 0.93, 0.84)),
]
