"""Conservative package markings. No generated dates, lots, logos, polarity or pin dots."""

from decimal import Decimal
import re


TI = "https://www.ti.com/quality-reliability-packaging-download/en-us/report?opn="
TI_CODES = {
    "TCAN3413DRBR": "3413",
    "DRV8311HRRWR": "8311H",
    "TPS70933DBVR": "SDG",
    "TLV3012BIDBVR": "31LF",
    "TPS26600PWPR": "26600",
    "TPS259470LRPWR": "2A8H",
    "LMR51606XDBVR": "606X",
}
CODES = {
    "DTC114EETL": (
        "24",
        "https://fscdn.rohm.com/en/products/databook/datasheet/discrete/transistor/digital/dtc114eetl-e.pdf#page=1",
    ),
    "BAS70-04W,115": ("74", "https://assets.nexperia.com/documents/data-sheet/BAS70-04W.pdf#page=2"),
    "MA600AGQE-0000-Z": (
        "CLG",
        "https://www.monolithicpower.com/en/documentview/productdocument/index/version/2/document_type/Datasheet/lang/EN/sku/MA600A#page=3",
    ),
    **{part: (text, TI + part) for part, text in TI_CODES.items()},
}
# Short markings differ across suppliers of the same generic component.
VENDOR_PHOTOS = {
    ("C19077580", "SMBJ26A"): "ME",
    ("C130101", "NCE40P70K"): "NCE40P70K",
}
# Stable text visible in a product photo. Dates and lot numbers can vary.
PHOTOS = {
    "SLO1040T100MTT": ("100", "C55539821"),
    "DH1040H-100M": ("100", "C41407186"),
    "IHLP4040DZER100M01": ("10uH", "C845065"),
}
E96 = (
    100,
    102,
    105,
    107,
    110,
    113,
    115,
    118,
    121,
    124,
    127,
    130,
    133,
    137,
    140,
    143,
    147,
    150,
    154,
    158,
    162,
    165,
    169,
    174,
    178,
    182,
    187,
    191,
    196,
    200,
    205,
    210,
    215,
    221,
    226,
    232,
    237,
    243,
    249,
    255,
    261,
    267,
    274,
    280,
    287,
    294,
    301,
    309,
    316,
    324,
    332,
    340,
    348,
    357,
    365,
    374,
    383,
    392,
    402,
    412,
    422,
    432,
    442,
    453,
    464,
    475,
    487,
    499,
    511,
    523,
    536,
    549,
    562,
    576,
    590,
    604,
    619,
    634,
    649,
    665,
    681,
    698,
    715,
    732,
    750,
    768,
    787,
    806,
    825,
    845,
    866,
    887,
    909,
    931,
    953,
    976,
)
MULT = {-3: "Z", -2: "Y", -1: "X", 0: "A", 1: "B", 2: "C", 3: "D", 4: "E", 5: "F"}


def safe(code):
    return (
        isinstance(code, str)
        and bool(re.fullmatch(r"[a-zA-Z0-9+./ -]{1,10}(?:\n[a-zA-Z0-9+./ -]{1,10})?", code))
        and all(x.strip() for x in code.split("\n"))
    )


def quantity(raw, kind):
    """Ohms or µH, rejecting tolerances, comments, ambiguous codes and multiple values."""
    text = re.sub(r"\s+", "", raw).replace("µ", "u").replace("μ", "u")
    if len(text) > 24:
        return None
    if kind == "inductor":
        if text.endswith(("n", "u", "m")):
            text += "H"
        token = re.fullmatch(r"(\d{1,7}(?:\.\d{1,6})?)(n|u|m|)H", text)
        if token:
            return Decimal(token[1]) * Decimal(
                {"n": "0.001", "u": "1", "m": "1000", "": "1000000"}[token[2]]
            )
        token = re.fullmatch(r"(\d{1,3})[Rr](\d{1,3})(?:uH)?", text)
        return Decimal(token[1] + "." + token[2]) if token else None
    text = re.sub(r"(?:[ΩΩ]|ohms?)$", "", text, flags=re.I)
    token = re.fullmatch(r"(\d{0,8})([RrMmKk])(\d{0,6})", text)
    if token and (token[1] or token[3]):
        return Decimal((token[1] or "0") + "." + (token[3] or "0")) * Decimal(
            {"K": "1000", "k": "1000", "R": "1", "r": "1", "m": "0.001", "M": "1000000"}[token[2]]
        )
    token = re.fullmatch(r"(\d{1,9}(?:\.\d{1,6})?)([RrMmKk]?)", text)
    if token:
        return Decimal(token[1]) * Decimal(
            {"K": "1000", "k": "1000", "R": "1", "r": "1", "": "1", "m": "0.001", "M": "1000000"}[
                token[2]
            ]
        )


def passive_code(value, digits):
    if value == 0:
        return "0"
    exponent = value.adjusted() - digits + 1
    base = value.scaleb(-exponent)
    if base != int(base) or exponent > 9:
        return None
    if exponent >= 0:
        return str(int(base)) + str(exponent)
    text = format(value.normalize(), "f").replace(".", "R")
    if "R" not in text:
        text += "R"
    if text.startswith("0R"):
        text = text[1:]
    return text.ljust(digits + 1, "0") if len(text) <= digits + 1 else None


def resistor(mpn, package, value, tolerance):
    where = re.search(r"(?<!\d)(0603|0805|1206|1210|1812|2010|2512)(?!\d)", package)
    if not where:
        return None
    case = where[1]
    # The 0201 and 0402 bodies are usually unprinted. Do not copy the OHM
    # value to the PCB when the actual component has no printable surface.
    ohms = quantity(value, "resistor")
    # UNI-ROYAL example: 0603WAF1002T5E = 10 kΩ, printed 01C (0603, 1%).
    thick = re.fullmatch(case + r"W[A-Z0-9]([FJ])(\d{4})[A-Z0-9]{3,5}", mpn)
    if thick:
        encoded = Decimal(thick[2][:3]).scaleb(int(thick[2][3]))
        if ohms is not None and encoded != ohms:
            return None
        ohms = encoded
        tolerance = "1%" if thick[1] == "F" else "5%"
    if ohms is None:
        return None
    if ohms == 0:
        return "0"
    if ohms < Decimal("0.01"):
        return None
    precise = re.fullmatch(r"[±+/-]*(?:0\.\d+|1(?:\.0+)?)%", tolerance.replace(" ", "")) or re.search(
        r"^(?:RT|CRH|RC)\d{4}[BFDC]", mpn
    )
    if case == "0603" and precise:
        exponent = ohms.adjusted() - 2
        sig = ohms.scaleb(-exponent)
        if sig in E96 and exponent in MULT:
            return f"{E96.index(sig) + 1:02}" + MULT[exponent]
    return passive_code(ohms, 3 if precise and case != "0603" else 2)


def text_for(kind, part, detail, width, height):
    mpn = part.get("mpn", "").upper()
    label = part.get("marking", "").strip()
    if label:
        if label.upper() in {"NONE", "N/A", "NO MARK", "UNMARKED", "无", "不印", "-"}:
            return None, "unmarked", None
        return (label, "bom", None) if safe(label) else (None, "invalid-bom-mark", None)
    if detail.get("status") == "mismatch":
        return None, "conflicting-part", None
    if kind == "chip":
        if "USIP" in part.get("package", "").upper() or mpn.startswith("TPS82130"):
            # A package code is not proof of ink on an exposed inductor.
            return None, "exposed-magnetic", None
        sku = part.get("lcsc", "").strip().upper()
        if (sku, mpn) in VENDOR_PHOTOS:
            return (
                VENDOR_PHOTOS[(sku, mpn)],
                "product-photo",
                "https://www.lcsc.com/product-detail/" + sku + ".html",
            )
        if mpn in CODES:
            code, src = CODES[mpn]
            return code, "manufacturer", src
        if safe(detail.get("device_marking")):
            return detail["device_marking"], "manufacturer", detail.get("manufacturer_url")
        if min(width, height) >= 3.4 and re.fullmatch(r"[A-Z]{2,6}\d[A-Z0-9]{2,12}", mpn):
            if mpn.startswith("STM32") and len(mpn) > 9:
                return mpn[:9] + "\n" + mpn[9:], "model-illustration", None
            if len(mpn) <= 10:
                return mpn, "model-illustration", None
    if kind == "resistor" and min(width, height) >= 0.66:
        code = resistor(
            mpn, part.get("package", ""), part.get("value", ""), part.get("tolerance", "")
        )
        if code:
            verified = {
                "CRH2512F18R0E04Z": ("18R0", "C175248"),
                "RT0805BRD079K53L": ("9531", "C865722"),
                "0603WAF1002T5E": ("01C", "C25804"),
            }
            if mpn in verified:
                confirmed, sku = verified[mpn]
                if code != confirmed:
                    return None, "conflicting-value", None
                return code, "product-photo", "https://www.lcsc.com/product-detail/" + sku + ".html"
            return code, "value-illustration", None
    if kind == "inductor" and min(width, height) >= 3.8:
        inductance = quantity(part.get("value", ""), "inductor")
        if inductance is None:
            v = re.search(r"(?<![\d.])(\d+(?:\.\d+)?\s*[µμunm]H)\b", detail.get("summary", ""))
            if v:
                inductance = quantity(v[1], "inductor")
        if mpn in PHOTOS:
            code, sku = PHOTOS[mpn]
            if inductance is not None and inductance != 10:
                return None, "conflicting-value", None
            return code, "product-photo", "https://www.lcsc.com/product-detail/" + sku + ".html"
        if inductance and (code := passive_code(inductance, 2)):
            return code, "value-illustration", None
    return None, "unresolved", None
