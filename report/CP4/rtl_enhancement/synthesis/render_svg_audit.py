"""Rasterize and audit the SVG subset emitted by the Phase 4 figures."""
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
import matplotlib.pyplot as plt
from matplotlib.colors import to_rgba
from matplotlib.patches import PathPatch, Rectangle
from matplotlib.path import Path as PlotPath
from PIL import Image

SVG="{http://www.w3.org/2000/svg}"

def parse_path(d):
    tokens=re.findall(r"[MLCQz]|[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][-+]?[0-9]+)?",d)
    unsupported=re.sub(r"[MLCQz]|[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][-+]?[0-9]+)?|[\s,]+","",d)
    if unsupported:
        raise ValueError(f"SVG path uses unhandled syntax: {unsupported}")
    points=[];codes=[];i=0;start=None
    sizes={"M":(1,PlotPath.MOVETO),"L":(1,PlotPath.LINETO),
           "Q":(2,PlotPath.CURVE3),"C":(3,PlotPath.CURVE4)}
    while i<len(tokens):
        cmd=tokens[i];i+=1
        if cmd=="z":
            points.append(start);codes.append(PlotPath.CLOSEPOLY)
            continue
        count,kind=sizes[cmd]
        for _ in range(count):
            pos=(float(tokens[i]),float(tokens[i+1]));i+=2
            points.append(pos);codes.append(kind)
            if cmd=="M":
                start=pos
    return PlotPath(points,codes)

def rasterize(path, output):
    doc=ET.parse(path).getroot()
    x,y,w,h=map(float,doc.attrib["viewBox"].split())
    assert x==y==0
    fig,ax=plt.subplots(figsize=(w/72,h/72),dpi=135)
    fig.subplots_adjust(0,0,1,1)
    ax.set_xlim(0,w);ax.set_ylim(h,0);ax.axis("off")
    clips={}
    for cp in doc.iter(SVG+"clipPath"):
        rec=cp.find(SVG+"rect")
        assert rec is not None
        x1,y1,rw,rh=[float(rec.attrib[k]) for k in ("x","y","width","height")]
        clips[cp.attrib["id"]]=Rectangle((x1,y1),rw,rh,transform=ax.transData)
    text_objs=[]
    sequence=0
    def visit(node):
        nonlocal sequence
        kind=node.tag.removeprefix(SVG)
        if kind in ("metadata","defs"):
            return
        if kind in ("svg","g"):
            for child in node:
                visit(child)
            return
        sequence+=1
        style=dict(item.strip().split(":",1) for item in node.attrib.get("style","").split(";") if item.strip())
        style={k:v.strip() for k,v in style.items()}
        unknown=set(style)-{"fill","stroke","stroke-opacity","stroke-width","stroke-linecap",
                            "stroke-linejoin","font-family","font-size","font-weight","text-anchor"}
        assert not unknown, unknown
        if kind=="path":
            assert not node.attrib.get("transform")
            face=style.get("fill","black")
            stroke=style.get("stroke","none")
            if stroke!="none":
                stroke=to_rgba(stroke,float(style.get("stroke-opacity","1")))
            item=PathPatch(parse_path(node.attrib["d"]),facecolor=face,edgecolor=stroke,
                           linewidth=float(style.get("stroke-width","1")),
                           capstyle={"square":"projecting"}.get(style.get("stroke-linecap","butt"),
                                                              style.get("stroke-linecap","butt")),
                           joinstyle=style.get("stroke-linejoin","round"),zorder=sequence)
            ax.add_patch(item)
            clip=node.attrib.get("clip-path")
            if clip:
                item.set_clip_path(clips[re.fullmatch(r"url\(#([^)]+)\)",clip)[1]])
        elif kind=="text":
            transform=node.attrib.get("transform","rotate(0)")
            assert re.match(r"rotate\(-?0(?:[ .)]|$)",transform),transform
            obj=ax.text(float(node.attrib["x"]),float(node.attrib["y"]),node.text,
                        ha={"start":"left","middle":"center","end":"right"}[style.get("text-anchor","start")],
                        va="baseline",fontfamily=style["font-family"].strip("'"),
                        fontsize=float(style["font-size"].removesuffix("px")),
                        weight=style.get("font-weight","normal"),color=style.get("fill","black"),
                        zorder=sequence)
            text_objs.append(obj)
        else:
            raise ValueError(f"SVG element outside the audit renderer subset: {kind}")
    visit(doc)
    fig.canvas.draw()
    draw=fig.canvas.get_renderer()
    ww,hh=fig.canvas.get_width_height()
    for item in text_objs:
        box=item.get_window_extent(draw)
        if not (0<=box.x0<=box.x1<=ww and 0<=box.y0<=box.y1<=hh):
            raise ValueError(f"Text outside SVG viewport: {item.get_text()}")
    fig.savefig(output,facecolor="white")
    plt.close(fig)
    return {"svg_text_objects":len(text_objs),"svg_raster_dimensions":[ww,hh],"all_text_inside_canvas":True}

def audit_path(figures, out):
    out.mkdir()
    checked={}
    for path in sorted(figures.glob("*.svg")):
        png=path.with_suffix(".png")
        with Image.open(png) as image:
            dimensions=image.size
            image.verify()
        preview=out/(path.stem+"-svg-render.png")
        result=rasterize(path,preview)
        assert abs(dimensions[0]-result["svg_raster_dimensions"][0])<=1
        assert abs(dimensions[1]-result["svg_raster_dimensions"][1])<=1
        with Image.open(preview) as image:
            image.verify()
        checked[path.stem]={**result,"png_dimensions":dimensions}
    assert len(checked)==3
    (out/"raster-audit.json").write_text(json.dumps(checked,indent=2))

