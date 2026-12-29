"""Choose one Cycles accelerator, preserve manual settings and frame protruding parts."""

import os
from pathlib import Path
import subprocess


def vram():
    """Best effort. Invoke only the system utility, never a program in the input folder."""
    if os.name != "nt":
        return {}
    root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    smi = root / "System32/nvidia-smi.exe"
    if not smi.is_file():
        return {}
    try:
        table = subprocess.run(
            [str(smi), "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"],
            capture_output=True,
            timeout=4,
            text=True,
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ).stdout
        return {
            name.strip(): (int(total), int(free))
            for name, total, free in (x.rsplit(",", 2) for x in table.splitlines())
        }
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}


def choose_device(prefs, requested, memory):
    if requested == "CPU":
        return {"backend": "CPU", "name": "CPU"}
    for kind in ["CUDA", "OPTIX", "HIP"] if requested == "AUTO" else [requested]:
        try:
            prefs.compute_device_type = kind
            prefs.refresh_devices()
        except (TypeError, RuntimeError, ValueError):
            continue
        choices = [
            d
            for d in prefs.devices
            if d.type == kind
            and not (
                kind == "HIP"
                and d.name.strip().lower() in {"amd radeon graphics", "amd radeon(tm) graphics"}
            )
        ]
        if not choices:
            continue
        best = max(choices, key=lambda d: memory.get(d.name, (0, 0)))
        for d in prefs.devices:
            d.use = d.type == kind and d.id == best.id
        selected = {"backend": kind, "name": best.name}
        if best.name in memory:
            selected["total_mib"], selected["free_mib"] = memory[best.name]
        return selected
    if requested != "AUTO":
        raise RuntimeError(f"{requested} unavailable")
    return {"backend": "CPU", "name": "CPU", "fallback": "No compatible discrete Cycles device"}


def prefer_optix(prefs, selected, requested, resolution, automatic=False):
    """Keep 2880 px regression shots on their established Cycles path.
    A full-frame 25 MP CPU denoise can cost more than the GPU render itself.
    Only upgrade the original device if it can also denoise in hardware.
    """
    if (
        requested != "AUTO"
        or selected["backend"] != "CUDA"
        or (resolution != "ultra" and not automatic)
    ):
        return selected
    try:
        prefs.compute_device_type = "OPTIX"
        prefs.refresh_devices()
        enabled = [d for d in prefs.devices if d.type == "OPTIX" and d.name == selected["name"]]
        if len(enabled) == 1:
            for d in prefs.devices:
                d.use = d.type == "OPTIX" and d.id == enabled[0].id
            if prefs.has_optixdenoiser_gpu_devices():
                return dict(selected, backend="OPTIX")
    except (TypeError, AttributeError, RuntimeError, ValueError):
        pass
    return choose_device(
        prefs, "CUDA", {selected["name"]: (selected.get("total_mib", 0), selected.get("free_mib", 0))}
    )


def quality(requested, selected, mode):
    if requested != "auto":
        return requested
    if selected["backend"] == "CPU":
        return "proof"
    if (
        mode == "fine"
        and selected.get("total_mib", 0) >= 7500
        and selected.get("free_mib", 0) >= 3072
    ):
        return "ultra"
    return "final"


def retry_choice(device, requested, requested_quality, resolved, reason):
    """Retry only a reported GPU failure. Manual choices are binding."""
    backend = device["backend"]
    if requested != "AUTO" or backend == "CPU":
        return
    reason = str(reason).lower()
    memory = any(
        word in reason
        for word in ("out of memory", "memory allocation", "out_of_memory", "insufficient memory")
    )
    if not memory and not any(
        word in reason for word in ("cuda", "optix", "hiprt", "gpu device", "denois")
    ):
        return
    if backend == "OPTIX":
        # Only choose a smaller frame on an automatic request and a real memory error.
        return (
            "CUDA",
            "final" if memory and requested_quality == "auto" and resolved == "ultra" else resolved,
        )
    return ("CPU", "proof" if requested_quality == "auto" else requested_quality)


def fit_distance(arrays, parts, center, matrix, lens):
    """Minimum no-crop distance for the existing angle. Use real vertices, not box corners."""
    import numpy as np

    axes = np.asarray(matrix, dtype=float)[:3, :3]
    needed = 0.0
    for p in parts:
        verts = arrays[p["key"] + "v"] * [-1, 1, -1] - center
        x, y, z = (verts @ axes).T
        radius = np.maximum(abs(x), abs(y) * 4 / 3)
        needed = max(needed, float((z + radius * lens / 18 * 1.065).max()))
    return needed
