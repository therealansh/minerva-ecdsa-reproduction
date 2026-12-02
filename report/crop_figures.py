"""Crop the web titles off results/*.svg and convert them to PDF for the report (needs rsvg-convert)."""
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

ET.register_namespace("", "http://www.w3.org/2000/svg")
HERE = Path(__file__).parent
CROPS = {  # name: (top, bottom) in SVG user units; the report's captions replace the cropped titles
    "success_vs_signatures_vs_paper": (92, 805),
    "success_heatmaps_vs_paper": (0, 556),  # already titleless (Minerva Fig. 5 style)
    "noise_tolerance": (84, 420),
    "success_by_dimension_and_block_size": (78, 615),
}

for name, (top, bottom) in CROPS.items():
    root = ET.parse(HERE.parent / "results" / f"{name}.svg").getroot()
    width = root.get("width")
    root.set("viewBox", f"0 {top} {width} {bottom - top}")
    root.set("height", str(bottom - top))
    out = HERE / "figures" / f"{name}.pdf"
    out.parent.mkdir(exist_ok=True)
    subprocess.run(["rsvg-convert", "-f", "pdf", "-o", str(out)], input=ET.tostring(root), check=True)
    print("wrote", out)
