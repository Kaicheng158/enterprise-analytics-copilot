"""Check only a fresh, locally generated export in our disposable driver directory."""

import re
import subprocess
from xml.etree import ElementTree as ET
from zipfile import ZipFile


def verify_bars(root, panels):
    """Check the actual PowerPoint geometry against displayed signed amounts."""
    numbers, marks = {}, {}
    for shape in root.findall(".//{*}sp"):
        xy = shape.find(".//{*}off")
        wh = shape.find(".//{*}ext")
        x, y = (int(xy.get(k))/9525 for k in ("x","y"))
        w, h = (int(wh.get(k))/9525 for k in ("cx","cy"))
        if x == 1010 and h == 46:
            numbers[y] = shape.find(".//{*}t").text
        if h == 19:
            assert y-13 not in marks
            marks[y-13] = (x,w)
    assert numbers and any(all(n in p["values"] for n in numbers.values()) for p in panels)
    peak = max(.01, *[abs(float(n)) for n in numbers.values()])
    for y, n in numbers.items():
        v = float(n)
        if v:
            x, w = marks.pop(y)
            assert abs(w-271*abs(v)/peak) < .001
            assert abs(x+(w if v < 0 else 0)-716) < .001
    assert not marks


def verify(root, reports):
    target = root / "Studio-evidence.pptx"
    with ZipFile(target) as z:
        entries = z.namelist()
        assert len([v for v in entries if re.fullmatch(r"ppt/slides/slide\d+\.xml", v)]) == len(reports)
        for name in entries:
            assert name.endswith((".xml", ".rels")) and ".." not in name
            data = z.read(name)
            assert b"<!DOCTYPE" not in data and b'TargetMode="External"' not in data
            ET.fromstring(data)
        for i, report in enumerate(reports, 1):
            root_node = ET.fromstring(z.read("ppt/slides/slide" + str(i) + ".xml"))
            labels = [n.text for n in root_node.findall(".//{*}t")]
            assert any("Revision " in (s or "") for s in labels)
            if report.get("gap"):
                assert any("EVIDENCE GAP" in (s or "") for s in labels)
                assert any("Not verified" in (s or "") for s in labels)
            else:
                verify_bars(root_node, report["panels"])
                assert any(x in labels for p in report["panels"] for x in p["values"] if x != "—")
    # The profile and PDF are discarded with the synthetic Chrome session.
    subprocess.run(
        [
            "soffice",
            "-env:UserInstallation=" + (root / "lo").as_uri(),
            "--headless",
            "--convert-to",
            "pdf",
            "--outdir",
            str(root),
            str(target),
        ],
        timeout=65,
        check=True,
        capture_output=True,
    )
    data = target.with_suffix(".pdf").read_bytes()
    assert data.startswith(b"%PDF") and len(re.findall(rb"/Type\s*/Page\b", data)) == len(reports)
