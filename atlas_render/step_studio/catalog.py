"""Read bounded public product metadata. Input files and user URLs never go on the wire."""

import hashlib
import io
import json
import os
import re
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import build_opener, HTTPRedirectHandler, Request

SKU = re.compile(r"C[1-9]\d{2,8}", re.ASCII)
PHOTO = re.compile(
    r"https://assets\.lcsc\.com/images/lcsc/[A-Za-z0-9._%()/,+~-]+(?:\.jpg|\.png|\.webp)",
    re.I | re.ASCII,
)
LIMIT = 20

# Optional reverse mapping for exact ordering codes only. Every online response
# still has to match both identifiers. Never send a fuzzy or private BOM value.
KNOWN_SKUS = {
    "DTC114EETL": "C79605",
    "BAS70-04W,115": "C90280",
    "TPS82130SILR": "C473914",
    "TCAN3413DRBR": "C22445415",
    "DRV8311HRRWR": "C5218862",
    "TPS70933DBVR": "C89347",
    "TLV3012BIDBVR": "C20345924",
    "TPS26600PWPR": "C544399",
    "TPD6S300ARUKR": "C2876380",
    "STM32G473CEU6": "C1342773",
    "XL7EL89COI-111YLC-16M": "C2965579",
    "1054500101": "C134092",
    "KT-0603R": "C2286",
    "TS-1088R-02026": "C455280",
    "TS-1003ST-26": "C455234",
    "ZX-QC66-4.3TP": "C7470150",
    "TS24CA": "C393942",
    "YZA-032-5.0W": "C49108628",
    "FTC201610S1R0MBCA": "C5832342",
    "CRH2512F18R0E04Z": "C175248",
    "RT0805BRD079K53L": "C865722",
    "0603WAF1002T5E": "C25804",
    "LMR51606XDBVR": "C21260865",
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(url, max_bytes, end):
    remaining = end - time.monotonic()
    if remaining < 0.25:
        raise TimeoutError
    req = Request(
        url,
        headers={
            "User-Agent": "Atlas-Render/0.3 (component appearance)",
            "Accept-Encoding": "identity",
        },
    )
    with build_opener(NoRedirect()).open(req, timeout=min(5, remaining)) as response:
        chunks = bytearray()
        while len(chunks) <= max_bytes:
            if time.monotonic() > end:
                raise TimeoutError
            chunk = response.read(min(65536, max_bytes + 1 - len(chunks)))
            if not chunk:
                return bytes(chunks)
            chunks.extend(chunk)
    raise ValueError("Product response exceeds size limit")


class Product(HTMLParser):
    def __init__(self):
        super().__init__()
        self.collecting = False
        self.records = []

    def handle_starttag(self, tag, attrs):
        self.collecting = tag == "script" and dict(attrs).get("type") == "application/ld+json"

    def handle_data(self, data):
        if not self.collecting:
            return
        try:
            d = json.loads(data)
        except (ValueError, RecursionError):
            return
        for record in d if isinstance(d, list) else [d]:
            if isinstance(record, dict) and record.get("@type") == "Product":
                self.records.append(record)

    def handle_endtag(self, tag):
        if tag == "script":
            self.collecting = False


def valid_photo(pic, sku):
    return (
        isinstance(pic, str)
        and len(pic) < 380
        and PHOTO.fullmatch(pic)
        and re.search(r"_" + sku + r"(?:_|\.)", pic) is not None
        and ".." not in pic
        and not re.search(r"%(?:2e|2f|5c|25)", pic, re.I)
    )


def metadata(payload, sku):
    parser = Product()
    parser.feed(payload.decode("utf8"))
    for rec in parser.records:
        if rec.get("sku") != sku or not isinstance(rec.get("mpn"), str):
            continue
        model = rec["mpn"].strip().upper()
        if not model or len(model) > 128:
            continue
        pics = rec.get("image", [])
        pics = pics if isinstance(pics, list) else [pics]
        pic = next((x for x in pics if valid_photo(x, sku)), None)
        desc = rec.get("description")
        brand = rec.get("brand", {})
        brand = brand.get("name") if isinstance(brand, dict) else brand
        return {
            "sku": sku,
            "mpn": model,
            "brand": brand[:72] if isinstance(brand, str) else "",
            "summary": desc[:220] if isinstance(desc, str) else "",
            "photo": pic,
        }
    raise ValueError("No matching product metadata")


def tone(payload):
    """Measure only a conservative neutral tone. Ignore border, scale paper and coloured logos."""
    from PIL import Image
    import numpy as np

    with Image.open(io.BytesIO(payload), formats=["JPEG", "PNG", "WEBP"]) as img:
        if not 144 <= min(img.size) or max(img.size) > 2100 or img.width * img.height > 3200000:
            raise ValueError("Unsupported product image size")
        rgb = np.asarray(img.convert("RGB"), dtype=float)
    h, w = rgb.shape[:2]
    # Product photos often include a scale at the bottom. Inspect the centre of
    # the upper half, excluding bright/bluish graph paper and narrow grid lines.
    a = rgb[int(0.20 * h) : int(0.59 * h), int(0.34 * w) : int(0.68 * w)]
    luma = a.mean(axis=2)
    neutral = (np.ptp(a, axis=2) < 35) & (luma < 207) & (a[:, :, 2] - a[:, :, 0] < 16)
    core = neutral.copy()
    radius = max(2, min(h, w) // 135)
    for axis in (0, 1):
        for offset in (-radius, radius):
            core &= np.roll(neutral, offset, axis)
    if core.mean() < 0.044:
        return "uncertain"
    values = luma[core]
    if np.percentile(values, 65) < 92:
        return "graphite"
    if np.percentile(values, 30) > 116:
        return "silver"
    return "mixed"


def manufacturer_code(payload, mpn):
    """Match both the exact report part number and the single marking field."""
    text = payload.decode("utf-8")
    if not re.search(r'var\s+partNum\s*=\s*\(\s*"' + re.escape(mpn) + r'"', text):
        return None
    marks = re.findall(
        r"<th>\s*Device Marking\s*</th>\s*<td>\s*<span>\s*([A-Za-z0-9._/-]{2,10})\s*</span>\s*</td>",
        text,
    )
    return marks[0] if len(marks) == 1 else None


def report_url(mpn):
    return "https://www.ti.com/quality-reliability-packaging-download/en-us/report?opn=" + mpn


def validated(d, sku, url):
    """Treat the disk cache as untrusted. Do not fetch any address from it."""
    if not isinstance(d, dict) or d.get("sku") != sku or d.get("url") != url:
        return False
    model = d.get("mpn")
    if not isinstance(model, str) or not 1 <= len(model) <= 128:
        return False
    if not all(
        isinstance(d.get(k), str) and len(d[k]) <= n for k, n in (("summary", 220), ("brand", 72))
    ):
        return False
    photo = d.get("photo")
    if photo is not None and not valid_photo(photo, sku):
        return False
    if "photo_hash" in d and (
        not photo
        or not isinstance(d["photo_hash"], str)
        or not re.fullmatch(r"[a-f0-9]{64}", d["photo_hash"])
    ):
        return False
    if d.get("tone") not in (None, "unavailable", "graphite", "silver", "mixed", "uncertain") or (
        d.get("tone") in ("silver", "graphite") and not d.get("photo_hash")
    ):
        return False
    if "device_marking" in d or "manufacturer_url" in d:
        return (
            d["brand"].upper() in ("TI", "TEXAS INSTRUMENTS")
            and re.fullmatch(r"[A-Z][A-Z0-9-]{4,26}", model)
            and d.get("manufacturer_url") == report_url(model)
            and isinstance(d.get("device_marking"), str)
            and re.fullmatch(r"[A-Za-z0-9./-]{2,10}", d["device_marking"]) is not None
        )
    return True


def cache_root():
    custom = os.environ.get("ATLAS_RENDER_CACHE")
    if custom:
        return Path(custom)
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / ".cache")) / "AtlasRender" / "catalog-v1"


def cached(sku, root=None):
    """Read one public SKU. Match the result to each BOM row separately."""
    if not SKU.fullmatch(sku):
        return None
    file = (root or cache_root()) / (sku + ".json")
    url = "https://www.lcsc.com/product-detail/" + sku + ".html"
    try:
        if file.stat().st_size < 4096 and abs(time.time() - file.stat().st_mtime) < 30 * 86400:
            d = json.loads(file.read_bytes())
            if validated(d, sku, url):
                keep = (
                    "sku",
                    "mpn",
                    "url",
                    "summary",
                    "brand",
                    "photo",
                    "photo_hash",
                    "tone",
                    "device_marking",
                    "manufacturer_url",
                )
                return dict({key: d[key] for key in keep if key in d}, status="cache")
    except (OSError, ValueError, RecursionError):
        pass
    return None


def match_model(record, mpn):
    expected = mpn.strip().upper()
    if record["status"] in ("cache", "live") and expected and record["mpn"] != expected:
        return {"status": "mismatch", "sku": record["sku"], "url": record["url"]}
    return record


def retrieve(sku, mpn, end, *, offline=False, root=None, request=None):
    if not SKU.fullmatch(sku):
        return {"status": "unavailable"}
    hit = cached(sku, root)
    if hit and (offline or not hit.get("photo") or hit.get("photo_hash")):
        return match_model(hit, mpn)
    if offline:
        return {"status": "offline"}
    if end <= time.monotonic():
        return {"status": "budget"}
    req = request or fetch
    file = (root or cache_root()) / (sku + ".json")
    expected = mpn.strip().upper()
    url = "https://www.lcsc.com/product-detail/" + sku + ".html"
    try:
        d = metadata(req(url, 1350000, end), sku)
        if expected and expected != d["mpn"]:
            return {"status": "mismatch", "sku": sku, "url": url}
        d.update(url=url, status="live")
        # Never construct a search query from an arbitrary BOM cell. Only a public,
        # exact SKU+MPN hit for a TI product may trigger its fixed report endpoint.
        if d["brand"].upper() in ("TI", "TEXAS INSTRUMENTS") and re.fullmatch(
            r"[A-Z][A-Z0-9-]{4,26}", model := d["mpn"]
        ):
            address = report_url(model)
            try:
                code = manufacturer_code(req(address, 1100000, end), model)
                if code:
                    d.update(device_marking=code, manufacturer_url=address)
            except Exception:
                pass
        if d["photo"]:
            try:
                payload = req(d["photo"], 1600000, end)
                d.update(tone=tone(payload), photo_hash=hashlib.sha256(payload).hexdigest())
            except Exception:
                # A missing or unreadable photo is not evidence about the part.
                d["tone"] = "unavailable"
        try:
            file.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=file.parent, delete=False) as handle:
                handle.write(json.dumps(d, ensure_ascii=False).encode("utf-8"))
            try:
                os.replace(handle.name, file)
            finally:
                Path(handle.name).unlink(missing_ok=True)
        except OSError:
            pass
        return d
    except Exception:
        return {"status": "unavailable", "sku": sku, "url": url}


def lookup(pairs, offline):
    """Budget only network misses, preserving the caller's visual priority."""
    models = {}
    for sku, mpn in pairs:
        models.setdefault(sku, set()).add(mpn)
    records = {}
    missing = []
    incomplete = []
    for sku in models:
        if not SKU.fullmatch(sku):
            records[sku] = {"status": "unavailable"}
        elif hit := cached(sku):
            records[sku] = hit
            if not offline and hit.get("photo") and not hit.get("photo_hash"):
                incomplete.append(sku)
        elif offline:
            records[sku] = {"status": "offline"}
        elif len(missing) < LIMIT:
            missing.append(sku)
        else:
            records[sku] = {"status": "budget"}

    # A failed photo download should not hide a known marking, or displace
    # an entirely unknown part. Retry it only with spare network capacity.
    missing.extend(incomplete[: LIMIT - len(missing)])
    if missing:
        end = time.monotonic() + 18

        def load(sku):
            # With multiple BOM names, no one row may dictate the other rows' identity.
            expected = next(iter(models[sku])) if len(models[sku]) == 1 else ""
            result = retrieve(sku, expected, end)
            if sku in records and result["status"] in ("unavailable", "budget"):
                result = records[sku]
            return sku, result

        with ThreadPoolExecutor(max_workers=4) as pool:
            records.update(pool.map(load, missing))
    return {
        (sku, mpn): match_model(records[sku], mpn)
        for sku, names in models.items()
        for mpn in sorted(names)
    }
