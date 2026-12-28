"""Scene-linear meter and luminance-preserving soft knee for Cycles PCB photography."""

from pathlib import Path
import tempfile
import numpy as np


def probe(scene):
    """Read a low-cost linear Cycles frame. Restore every temporary setting, even on failure."""
    import bpy

    r = scene.render
    c = scene.cycles
    saved = [
        (r, "resolution_percentage"),
        (r, "filepath"),
        (r, "use_compositing"),
        (r, "use_file_extension"),
        (c, "samples"),
        (c, "use_denoising"),
        (c, "use_auto_tile"),
        (r.image_settings, "file_format"),
        (r.image_settings, "color_depth"),
        (r.image_settings, "color_mode"),
    ]
    state = [(obj, k, getattr(obj, k)) for obj, k in saved]
    try:
        with tempfile.TemporaryDirectory(prefix="atlas-meter-") as folder:
            path = Path(folder) / "linear.exr"
            r.resolution_percentage = max(
                1, min(100, round(48000 / max(r.resolution_x, r.resolution_y)))
            )
            r.filepath = str(path)
            r.use_file_extension = True
            r.use_compositing = False
            c.samples = min(8, c.samples)
            c.use_auto_tile = False
            c.use_denoising = False
            r.image_settings.file_format = "OPEN_EXR"
            r.image_settings.color_depth = "32"
            r.image_settings.color_mode = "RGBA"
            bpy.ops.render.render(write_still=True)
            image = bpy.data.images.load(str(path), check_existing=False)
            try:
                x = np.empty(len(image.pixels), dtype=np.float32)
                image.pixels.foreach_get(x)
                x = x.reshape(-1, 4)
                rgb = x[x[:, 3] > 0.98, :3]
                return stats(rgb)
            finally:
                bpy.data.images.remove(image)
    finally:
        for obj, k, value in state:
            setattr(obj, k, value)


def stats(rgb):
    y = rgb @ np.array([0.2126, 0.7152, 0.0722])
    y = y[np.isfinite(y) & (y >= 0)]
    if len(y) < 100 or np.percentile(y, 99) < 1e-7:
        raise ValueError("Exposure probe has no usable light or opaque subject")
    return {
        str(p): float(v)
        for p, v in zip(
            (10, 50, 75, 90, 97, 99, 99.8, 99.95),
            np.percentile(y, [10, 50, 75, 90, 97, 99, 99.8, 99.95]),
        )
    }


def plan(meter, requested=0.0, profile="balanced", bias=0.0):
    """Absolute EV in Blender. Retain a reasonable creative intent inside the metered range."""
    from math import log2, isfinite

    if (
        profile not in ("balanced", "detail")
        or not all(map(isfinite, [requested, bias]))
        or abs(bias) > 0.5
    ):
        raise ValueError("Expected balanced or detail and a finite EV bias between -0.5 and +0.5")
    if (
        any(not isfinite(meter[p]) or meter[p] < 0 for p in ("50", "75", "99", "99.8"))
        or meter["99"] <= 0
    ):
        raise ValueError("Invalid probe")
    mid = log2(0.085 / max(meter["50"], 0.001))
    upper = log2(0.162 / max(meter["75"], 0.001))
    # Keep specular outliers out of the middle-tone estimate.
    target = 0.40 * mid + 0.60 * upper
    highlight_limit = log2((1.95 if profile == "detail" else 2.12) / meter["99"])
    creative = max(target - 0.28, min(requested, target + 0.22))
    desired = min(creative + bias, highlight_limit + 0.45 * bias)
    # Do not let a handful of mirror reflections plunge a dark PCB into shadow.
    ev = round(max(-5.0, min(4.0, max(desired, target - 1.0))), 4)
    return dict(
        profile=profile,
        bias=bias,
        requested=round(requested, 4),
        applied=ev,
        knee=1.45 if profile == "detail" else 1.65,
        limit=5.8 if profile == "detail" else 6.5,
        linear_percentiles=meter,
    )


def apply(scene, recipe):
    """Keep the transfer in the .blend. No post-edit of the rendered PNG."""
    if scene.use_nodes and not scene.get("atlas_owned_curve"):
        raise ValueError("Existing compositor: choose manual exposure to keep its nodes intact")
    scene.use_nodes = True
    tree = scene.node_tree
    if not scene.get("atlas_owned_curve"):
        tree.nodes.clear()
        scene["atlas_owned_curve"] = True
    scene.render.use_compositing = True
    ev = recipe["applied"]
    scene.view_settings.exposure = ev
    scene["atlas_metered_ev"] = ev
    scene["atlas_profile"] = recipe["profile"]

    def node(typ, name, x, y):
        n = tree.nodes.get(name)
        if n is None:
            n = tree.nodes.new("CompositorNode" + typ)
            n.name = name
        n.label = name
        n.location = (x, y)
        return n

    def plug(n, i, source):
        if isinstance(source, (int, float)):
            n.inputs[i].default_value = source
        elif not any(l.from_socket == source for l in n.inputs[i].links):
            tree.links.new(source, n.inputs[i])

    def calc(op, a, b, x, y, name):
        n = node("Math", name, x, y)
        n.operation = op
        n.use_clamp = False
        plug(n, 0, a)
        plug(n, 1, b)
        return n.outputs[0]

    src = node("RLayers", "Scene linear", -950, 330)
    y = node("RGBToBW", "Luminance", -740, 0)
    plug(y, 0, src.outputs["Image"])
    lum = calc("MULTIPLY", y.outputs[0], 2.0**ev, -550, 0, "Meter EV")
    excess = calc("SUBTRACT", lum, recipe["knee"], -350, 0, "Above knee")
    u = calc("MAXIMUM", excess, 0.0, -160, 0, "Bright pixels")
    span = calc("ADD", u, recipe["limit"] - recipe["knee"], 30, -100, "Shoulder width")
    frac = calc("DIVIDE", u, span, 215, 0, "Rolloff")
    lost = calc("MULTIPLY", u, frac, 415, 0, "Compress peaks")
    safe = calc("MAXIMUM", lum, 0.000001, 415, -210, "Safe denominator")
    delta = calc("DIVIDE", lost, safe, 610, 0, "Fraction removed")
    ratio = calc("SUBTRACT", 1.0, delta, 800, 0, "Preserve chroma")
    mix = node("MixRGB", "Soft highlights", 1010, 280)
    mix.blend_type = "MULTIPLY"
    mix.use_clamp = False
    plug(mix, 0, 1.0)
    plug(mix, 1, src.outputs["Image"])
    plug(mix, 2, ratio)
    plug(node("Composite", "Output", 1230, 280), 0, mix.outputs[0])
    return recipe


def protect(scene, profile="balanced", bias=0.0, meter=None, requested=None):
    if requested is None:
        requested = float(scene.view_settings.exposure)
    measured = probe(scene) if meter is None else meter
    return apply(scene, plan(measured, requested, profile, bias))
