"""Check only a fresh, locally generated export in our disposable driver directory."""

import re
import subprocess
from xml.etree import ElementTree as ET
from zipfile import ZipFile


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
