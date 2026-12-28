import csv
import io
import re
import xml.etree.ElementTree as ET
import zipfile


def rows(path):
    if path.suffix.lower() == ".csv":
        return list(csv.reader(io.StringIO(path.read_text("utf-8-sig"))))
    if path.suffix.lower() != ".xlsx":
        raise ValueError("Use .csv (UTF-8) or .xlsx, or normalized parts")
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(path) as z:
        sheets = [n for n in z.namelist() if re.fullmatch(r"xl/worksheets/sheet[0-9]+\.xml", n)]
        if len(sheets) != 1:
            raise ValueError("Select the intended CPL sheet and save a local CSV")

        def obj(name):
            if z.getinfo(name).file_size > 64 * 1024**2:
                raise ValueError("Review oversized worksheet")
            return ET.fromstring(z.read(name))

        strings = (
            ["".join(t.itertext()) for t in obj("xl/sharedStrings.xml")]
            if "xl/sharedStrings.xml" in z.namelist()
            else []
        )
        out = []
        for row in obj(sheets[0]).iter(ns + "row"):
            values = []
            for c in row.iter(ns + "c"):
                index = 0
                for l in re.match(r"[A-Z]+", c.attrib["r"])[0]:
                    index = index * 26 + ord(l) - 64
                if index > 16384:
                    raise ValueError("Invalid XLSX column")
                if c.find(ns + "f") is not None:
                    raise ValueError("Use values-only CPL, no formulas")
                while index > len(values):
                    values.append("")
                v = c.findtext(ns + "v", "")
                t = c.attrib.get("t")
                values[index - 1] = (
                    strings[int(v)]
                    if t == "s"
                    else ("".join(c.itertext()) if t == "inlineStr" else v)
                )
            if any(values):
                out.append(values)
        return out
