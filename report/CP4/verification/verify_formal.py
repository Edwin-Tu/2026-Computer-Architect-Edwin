"""Audit visible SVG wires against the frozen architecture and verify report examples."""
from itertools import combinations
from pathlib import Path
import json
import re
from xml.etree import ElementTree as ET

HERE=Path(__file__).resolve().parent
FORMAL=HERE.parent
spec=json.loads((HERE/"PHASE2_CONNECTIVITY_SPEC.json").read_text(encoding="utf-8"))
baseline=json.loads((HERE/"MIN_DATAPATH_CONNECTIVITY.json").read_text(encoding="utf-8"))
main,alu=spec["figures"]

def canonical(endpoint):
    block,port=endpoint.split(".",1)
    if block in {"FIELDS","RF","MAIN","BR"}:
        port=port.split(" ",1)[0]
    return f"{block}.{port}"

expected_main=set()
internal={"LT","MINSEL","ALUOUT"}
for net in baseline["nets"]:
    source=net["source"]
    for dst in net["destinations"]:
        target=dst["port"]
        sb,tb=source.split(".")[0],target.split(".")[0]
        if sb in internal and tb in internal:
            continue
        if sb in internal:
            source_endpoint="ALU."+source.split(".")[1]
        else:
            source_endpoint=canonical(source)
        if tb in internal:
            target_endpoint="ALU."+target.split(".")[1]
        else:
            target_endpoint=canonical(target)
        active=dst["path"]!="inactive"
        classification="control" if "min_value" in net else "data"
        expected_main.add((source_endpoint,target_endpoint,net["signal"],net["width"],classification,active))
expected_main={entry for entry in expected_main
               if entry[-1] or (*entry[:-1],True) not in expected_main}

expected_alu={
    ("IN.A","LT.A","A",32,"data",True),
    ("IN.A","MINSEL.A","A",32,"data",True),
    ("IN.A","OTHER.A","A",32,"data",False),
    ("IN.ALUB","LT.ALUB","ALUB",32,"data",True),
    ("IN.ALUB","MINSEL.ALUB","ALUB",32,"data",True),
    ("IN.ALUB","OTHER.ALUB","ALUB",32,"data",False),
    ("LT.LT","MINSEL.LT","LT",1,"control",True),
    ("LT.LT","SLTVAL.LT","LT",1,"control",False),
    ("SLTVAL.SLTValue","ALUOUT.SLTValue","SLTValue",32,"data",False),
    ("MINSEL.MinValue","ALUOUT.MinValue","MinValue",32,"data",True),
    ("OTHER.BaseValue","ALUOUT.BaseValue","BaseValue",32,"data",False),
    ("IN.ALUControl","ALUOUT.ALUControl","ALUControl","symbolic","control",True),
    ("ALUOUT.ALUResult","OUT.ALUResult","ALUResult",32,"data",True),
}
keys="source destination signal width classification active".split()
errors=[]
counts={}
def check(ok, error):
    if not ok:
        errors.append(error)

def boundary(point, rect):
    x,y,w,h=rect
    a,b=point
    return (a in (x,x+w) and y<=b<=y+h) or (b in (y,y+h) and x<=a<=x+w)

def inward(point, adjacent, rect):
    x,y,w,h=rect
    a,b=point
    c,d=adjacent
    # Adjacent route point must lie outside the boundary side.
    return (a==x and c<x) or (a==x+w and c>x+w) or (b==y and d<y) or (b==y+h and d>y+h)

for fig,expected in [(main,expected_main),(alu,expected_alu)]:
    name=Path(fig["file"]).stem
    routes=fig["connections"]
    actual={tuple(c[k] for k in keys) for c in routes}
    check(actual==expected,f"{name} contract missing={expected-actual}, extra={actual-expected}")
    check(len(actual)==len(routes),f"{name} duplicate connection")
    svg=ET.parse(FORMAL/fig["file"]).getroot()
    ids=[n.attrib["id"] for n in svg.iter() if "id" in n.attrib]
    check(len(ids)==len(set(ids)),f"{name} duplicate SVG ID")
    nodes={n.attrib["id"]:n for n in svg.iter() if "id" in n.attrib}
    check(set(nodes)=={n for c in routes for n in (c["svg_wire_id"],c["svg_wire_id"]+"-arrow")},
          f"{name} missing or unexpected attributed SVG wire or arrow")
    pincoords={}
    segments=[]
    for c in routes:
        uid=c["svg_wire_id"]
        pts=c["points"]
        check(nodes[uid].attrib["data-signal"]==c["signal"],f"{uid} SVG signal")
        coordinates=[int(x) for x in re.findall(r"\d+",(nodes[uid].get("data-logical-d") or nodes[uid].attrib["d"]))]
        check(coordinates==[part for xy in pts for part in xy],f"{uid} SVG route")
        arrow=[int(x) for x in re.findall(r"-?\d+",nodes[uid+"-arrow"].attrib["points"])]
        xp,yp=pts[-2]
        xe,ye=pts[-1]
        check(arrow[:2]==[xe,ye] and all(
            (xe-xp)*(xe-x)+(ye-yp)*(ye-y)>0 for x,y in zip(arrow[2::2],arrow[3::2])),f"{uid} arrow direction")
        for port,point,neighbor,side in ((c["source"],pts[0],pts[1],"out"),(c["destination"],pts[-1],pts[-2],"in")):
            check(fig["ports"][port]==dict(xy=point,direction=side,signal=c["signal"],width=c["width"]),
                  f"{uid} pin {port}")
            coord=tuple(point)
            check(pincoords.setdefault(coord,port)==port,f"{uid} competing endpoints")
            block=port.split(".")[0]
            if block in fig["components"]:
                rect=fig["components"][block]["rect"]
                check(boundary(point,rect) and inward(point,neighbor,rect),f"{uid} bad port boundary: {port}")
            else:
                check(fig is alu and (block,side) in {("IN","out"),("OUT","in")},f"{uid} unknown boundary")
        for (a,b) in zip(pts,pts[1:]):
            check((a[0]==b[0]) != (a[1]==b[1]), f"{uid} invalid orthogonal segment")
            segments.append((a,b,c["signal"]))
            for key,box in fig["components"].items():
                x,y,w,h=box["rect"]
                intrudes=(a[0]==b[0] and x<a[0]<x+w and max(min(a[1],b[1]),y)<min(max(a[1],b[1]),y+h)
                          or a[1]==b[1] and y<a[1]<y+h and max(min(a[0],b[0]),x)<min(max(a[0],b[0]),x+w))
                check(not intrudes,f"{uid} pierces {key}")
    for (a,b,n),(c,d,m) in combinations(segments,2):
        if n==m:
            continue
        for axis in (0,1):
            check(not (a[axis]==b[axis]==c[axis]==d[axis] and
                      max(min(a[1-axis],b[1-axis]),min(c[1-axis],d[1-axis]))<
                      min(max(a[1-axis],b[1-axis]),max(c[1-axis],d[1-axis]))),
                  f"{name} collinear different nets: {n}, {m}")
    counts[name]=len(routes)

for component,signal in [("NEXT","PCSrc"),("SRC","ALUSrc"),("WB","ResultSrc"),("MINSEL","LT"),("ALUOUT","ALUControl")]:
    old=baseline["selectors"][component][signal]
    new=spec["muxes"][component]
    check(set(new)==set(old)-({"11"} if component=="WB" else set())
          and all(old[k]==v or (k=="SLT" and old[k]=="zero_extend(LT)" and v=="SLTValue") for k,v in new.items()),
          f"{component} MUX mapping")
main_interface={p.split(".")[1]:(v["direction"],v["signal"],v["width"])
                for p,v in main["ports"].items() if p.startswith("ALU.")}
alu_interface={p.split(".")[1]:("in" if p.startswith("IN.") else "out",v["signal"],v["width"])
               for p,v in alu["ports"].items() if p.startswith(("IN.","OUT."))}
check(main_interface==alu_interface,"Main/ALU interface mismatch")

# Independent numeric reconstruction for report examples.
for f3,expected in [(0,0x00B5050B),(2,0x00B5250B)]:
    word=0x0B+10*2**7+f3*2**12+10*2**15+11*2**20
    check(word==expected,f"Example machine word {f3}")
for a,b,lt,expected in [(7,4,0,4),(3,-2,0,-2),(-2147483648,1,1,-2147483648),(-5,-5,0,-5),(-7,-12,0,-12),(-12,-7,1,-12)]:
    check((int(a<b),min(a,b))==(lt,expected),f"Example values {a}, {b}")
check((0x100+4,(-2)%2**32,(-2147483648-1)%2**32)==(0x104,0xFFFFFFFE,0x7FFFFFFF),"Example PC/hex")

result={"connections":counts,"selectors":5,"interface_matches":len(main_interface),
        "execution_example_checks":9,"errors":errors}

print(json.dumps(result,indent=2))
raise SystemExit(bool(errors))
