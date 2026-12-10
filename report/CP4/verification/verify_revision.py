"""Compare electrical contracts and verify visible junctions against route topology."""
from collections import defaultdict
from itertools import combinations
import json
from pathlib import Path
from xml.etree import ElementTree as ET

HERE = Path(__file__).resolve().parent
FORMAL = HERE.parent
previous = json.loads((HERE / "single_baseline_contract.json").read_text(encoding="utf-8"))
revised = json.loads((HERE / "PHASE2_CONNECTIVITY_SPEC.json").read_text(encoding="utf-8"))
FIELDS = ("id","source","destination","signal","width","classification","active")

def contract(spec):
    return {f["file"]: sorted(tuple(w[k] for k in FIELDS) for w in f["connections"])
            for f in spec["figures"]}

assert contract(previous) == contract(revised), "Electrical contract changed"
assert previous["muxes"] == revised["muxes"], "Selector mappings changed"
counts = {}
for figure in revised["figures"]:
    # Enumerate the union of axis-aligned unit segments per signal. Shared
    # portions collapse, so degree three identifies each real electrical branch.
    neighbors = defaultdict(set)
    visited = defaultdict(set)
    vertices = defaultdict(set)
    for wire in figure["connections"]:
        signal = wire["signal"]
        pts = wire["points"]
        for a,b in zip(pts,pts[1:]):
            step = tuple((end > start) - (end < start) for start,end in zip(a,b))
            assert abs(step[0]) + abs(step[1]) == 1
            here = tuple(a)
            while here != tuple(b):
                nxt = (here[0]+step[0],here[1]+step[1])
                neighbors[(signal,here)].add(nxt)
                neighbors[(signal,nxt)].add(here)
                visited[here].add(signal)
                here = nxt
            visited[here].add(signal)
        for point in pts:
            vertices[tuple(point)].add(signal)
    # Crossings may share a coordinate, but another signal must never touch
    # a route endpoint or bend. True branches only match the same signal.
    assert not [point for point in vertices if len(visited[point]) > 1], figure["file"]
    expected = {(signal,*point) for (signal,point),edges in neighbors.items() if len(edges)>=3}
    root = ET.parse(FORMAL / figure["file"]).getroot()
    circles = [(n.attrib["data-junction"],int(n.attrib["cx"]),int(n.attrib["cy"]))
               for n in root.iter("{http://www.w3.org/2000/svg}circle")]
    assert len(circles)==len(set(circles)) and set(circles)==expected, figure["file"]
    assert {(j["signal"],*j["point"]) for j in figure["junctions"]} == expected
    counts[figure["file"]] = len(expected)
    if "SINGLE_CYCLE" in figure["file"]:
        assert ("PC4",444,115) in expected and len(neighbors["PC4",(444,115)])==3
        assert {(w["destination"],w["width"]) for w in figure["connections"] if w["signal"]=="PC4"} == {("NEXT.PC4",32),("WB.PC4",32)}
    else:
        output_labels = [n.text for n in root.iter("{http://www.w3.org/2000/svg}text")]
        assert "ALUResult ·32" in output_labels and "Result ·32" not in output_labels
assert revised["muxes"]["NEXT"]["0"]==revised["muxes"]["WB"]["10"]=="PC4"
md = (FORMAL / "CP4_REPORT.md").read_text(encoding="utf-8")
assert "(instr & 0xFE00707F) == 0x0000000B" in md
ref = "before-mid-term/custom0_encoding_plan.csv#L1-L7"
assert ref in md and ref.encode() in (FORMAL/"CP4_REPORT.pdf").read_bytes()
out = {"unchanged_connections":sum(map(len,contract(revised).values())),
       "junctions":counts,"pc4_junction":[444,115],"errors":[]}

print(json.dumps(out,indent=2))
