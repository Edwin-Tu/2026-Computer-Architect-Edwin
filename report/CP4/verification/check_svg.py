import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from geometry import clearance_masks, segments

FIG = Path(__file__).resolve().parents[1] / "figures"
NS = "{http://www.w3.org/2000/svg}"

# Independently specified endpoint pairs, in drawing order; repeated pairs are intentional.
EXPECTED = [
    ("MIN_FIVE_STAGE_DATAPATH",
     "pc>im im>IF-ID pc>plus pc>IF-ID plus>IF-ID redirect>npc plus>npc npc>pc IF-ID>rf IF-ID>decode rf>ID-EX "
     "decode>ID-EX ID-EX>forward forward>alu ID-EX>operand forward>operand operand>alu "
     "ID-EX>aluctl aluctl>alu alu>EX-MEM ID-EX>EX-MEM EX-MEM>MEM-WB EX-MEM>mem EX-MEM>mem "
     "mem>MEM-WB EX-MEM>MEM-WB MEM-WB>wb MEM-WB>wb MEM-WB>wb wb>commit MEM-WB>commit commit>rf"),
    ("MIN_PIPELINE_CONTROL", "r0>local0 r1>local1 r0>r1 r2>local2 r1>r2 r3>local3 r2>r3"),
    ("MIN_PIPELINE_EX_DETAIL",
     "idex>fwd idex>asrc idex>asrc idex>decoder exf>fwd wbf>fwd fwd>slt fwd>asrc "
     "asrc>slt fwd>minmux asrc>minmux slt>minmux minmux>sel other>sel decoder>sel sel>exmem"),
    ("MIN_PIPELINE_TIMING", "cell2-2>cell3-3 cell4-4>cell5-4")]


def port(point, toward, rect):
    x,y = point
    a,b,w,h = rect
    return ((x == a and toward[0] < x or x == a+w and toward[0] > x) and b < y < b+h
            or (y == b and toward[1] < y or y == b+h and toward[1] > y) and a < x < a+w)


def enters(p, q, rect):
    x, y, w, h = rect
    if p[0] == q[0]:
        return x < p[0] < x+w and max(min(p[1],q[1]),y) < min(max(p[1],q[1]),y+h)
    return y < p[1] < y+h and max(min(p[0],q[0]),x) < min(max(p[0],q[0]),x+w)


spec = json.loads(Path(__file__).with_name("connectivity.json").read_text(encoding="utf-8"))
total = gap_count = 0
for title, expected in EXPECTED:
    graph = spec[title]
    root = ET.parse(FIG / f"{title}.svg").getroot()
    indexed = {e.attrib["id"]: e for e in root.iter() if "id" in e.attrib}
    assert len(indexed) == sum("id" in e.attrib for e in root.iter())
    assert [int(root.attrib[k]) for k in ("width","height")] == graph["size"]
    nodes = {name: [int(indexed[name].attrib[k]) for k in ("x","y","width","height")]
             for name in graph["nodes"]}
    assert nodes == graph["nodes"]
    svg_nets = root.findall(NS+"polyline")
    assert [e.attrib["id"] for e in svg_nets] == list(graph["nets"])
    assert [n["from"]+">"+n["to"] for n in graph["nets"].values()] == expected.split()
    actual = {}
    for e in svg_nets:
        name = e.attrib["id"]
        net = graph["nets"][name]
        pts = [[int(t) for t in xy.split(",")] for xy in e.attrib["points"].split()]
        actual[name] = pts
        assert pts == net["points"]
        assert e.attrib["marker-end"] == f'url(#{net["kind"]})'
        assert indexed[net["kind"]].attrib["orient"] == "auto"
        assert port(pts[0], pts[1], nodes[net["from"]]), (title,name,"source")
        assert port(pts[-1], pts[-2], nodes[net["to"]]), (title,name,"destination")
        for p,q in segments(pts):
            assert (p[0] == q[0]) != (p[1] == q[1]), (name,p,q)
            for label, rect in nodes.items():
                assert not enters(p,q,rect), (title,name,label,p,q)
    masks = clearance_masks(actual)
    for e in svg_nets:
        name = e.attrib["id"]
        if name in masks:
            assert e.attrib["mask"] == f"url(#gap-{name})"
            mask = indexed["gap-"+name]
            assert mask.attrib["maskUnits"] == "userSpaceOnUse"
            circles = [(int(c.attrib["cx"]),int(c.attrib["cy"]))
                       for c in mask.findall(NS+"circle") if c.attrib["r"] == "5"]
            assert circles == masks[name]
        else:
            assert "mask" not in e.attrib
    gaps = sum(map(len,masks.values()))
    total += len(actual)
    gap_count += gaps
    print(f"{title}: {len(actual)} directed connections, {gaps} isolated crossings, {len(nodes)} boxes")
print(f"PASS: {total} directed connections, {gap_count} isolated crossings, 0 failures")

