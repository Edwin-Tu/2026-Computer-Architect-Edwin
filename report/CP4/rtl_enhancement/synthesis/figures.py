"""Create engineering figures from Phase 3 VCD and the synthesized DUT."""
import json
import re
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
matplotlib.rcParams.update({"font.family": "DejaVu Sans", "svg.fonttype": "none"})
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch, Circle, Rectangle, PathPatch
from matplotlib.path import Path as MplPath
from reference import expected, waveform_cases

ROOT = Path(__file__).resolve().parent.parent
IN = ROOT / "results"
NAVY="#122842"
INK="#1b3048"
GRAY="#53687d"
TEAL="#087f82"
BLUE="#246ab5"
PURPLE="#7551a8"
GRID="#dae4ec"
PAPER="#f7fafc"

SIGNALS = ("instr","valid","operand_a","operand_b","signed_lt","min_value","wb_data","alu_control",
           "rd","reg_write","wb_enable","pc","pc_plus4")
ONE_BIT = {"valid","signed_lt","reg_write","wb_enable"}

def read_vcd(path):
    scope=[]; ids={}; time=0; states={0:{}}; values={}; timescale=""
    for raw in path.read_text(encoding="ascii").splitlines():
        line=raw.strip()
        if line.startswith("$scope "):scope.append(line.split()[2])
        elif line.startswith("$upscope"):scope.pop()
        elif line.startswith("$var "):
            tokens=line.split();ids[".".join([*scope,tokens[4]])]=tokens[3]
        elif line=="1ps":timescale=line
        elif line.startswith("#"):
            states[time]=values.copy();time=int(line[1:])
        elif re.fullmatch(r"[01xXzZ]\S+",line):values[line[1:]]=line[0]
        elif re.fullmatch(r"b[01xXzZ]+ \S+",line):
            val,code=line[1:].split();values[code]=val
    states[time]=values.copy()
    assert timescale=="1ps"
    mapping={
        n:ids["tb_phase3."+("dut." if n=="min_value" else "")+n]
        for n in SIGNALS}
    width={n:set(len(v[mapping[n]]) for v in states.values() if mapping[n] in v) for n in SIGNALS}
    assert all(width.values())
    return states,mapping

def revalidate_vcd():
    verified=json.loads((IN/"waveform-verified.json").read_text())
    assert len(verified["samples"])==11 and tuple(verified["samples"][0]["signals"])==SIGNALS
    expected_rows=waveform_cases()
    for case,row in zip(expected_rows,verified["samples"],strict=True):
        v,word,a,b,pc=case.inputs()
        out=expected(case)
        signals=row["signals"]
        assert row["case"]==case.name and (signals["valid"],signals["instr"],signals["operand_a"],signals["operand_b"],signals["pc"])==(v,word,a,b,pc)
        assert (signals["rd"],signals["alu_control"],signals["reg_write"],signals["signed_lt"],signals["wb_data"],signals["wb_enable"],signals["pc_plus4"])==tuple(out[i] for i in (3,5,6,14,15,16,17))
    states,ids=read_vcd(IN/"wave-a.vcd")
    time_points=[row["time_ps"] for row in verified["samples"]]
    measured=[{n:int(states[t][code],2) for n,code in ids.items()} for t in time_points]
    assert measured==[row["signals"] for row in verified["samples"]]
    # Reject unaccounted mid-interval transitions of these signals.
    for t,values in states.items():
        if t not in time_points:
            prior=max((i for i in time_points if i<t),default=None)
            if prior is not None:
                assert all(values[code]==states[prior][code] for code in ids.values())
    changes={n:sum(a[n]!=b[n] for a,b in zip(measured,measured[1:])) for n in SIGNALS}
    assert changes==verified["transitions"] and all(changes.values())
    return verified

def save(fig, root, name):
    fig.savefig(root/(name+".svg"), facecolor="white", metadata={"Date":None})
    fig.savefig(root/(name+".png"), dpi=135, facecolor="white")
    plt.close(fig)

def waveform(rows, dest, stem, title, subtitle):
    fig,ax=plt.subplots(figsize=(14,8.0))
    fig.subplots_adjust(left=.11,right=.978,bottom=.11,top=.82)
    fig.text(.068,.936,title,fontsize=23,weight="bold",color=NAVY)
    fig.text(.068,.893,subtitle,fontsize=11.5,color=GRAY)
    labels={"instr":"Instruction","valid":"Valid","operand_a":"Operand A","operand_b":"Operand B",
            "signed_lt":"Signed LT","min_value":"MIN MUX","wb_data":"ALU result","alu_control":"ALU control",
            "rd":"Destination","reg_write":"RegWrite","wb_enable":"WB enable","pc":"PC","pc_plus4":"PC + 4"}
    case_labels={"positive_min":"Positive MIN", "negative_min":"Negative MIN", "mixed_min":"Mixed-sign MIN",
                 "equal_min":"Equal MIN", "int_min":"INT32_MIN", "slt":"SLT", "add_wrap":"ADD wrap",
                 "x0_suppressed":"rd = x0", "invalid_slot":"Invalid slot",
                 "official_min_unsupported":"Official MIN rejected","pc_wrap":"PC wrap"}
    xs=[r["time_ps"]/1000 for r in rows]
    end=xs[-1]+1
    for j,row in enumerate(rows):
        x=xs[j]
        if j%2==0:ax.axvspan(x,x+1,color=PAPER,zorder=0)
        ax.axvline(x,color=GRID,lw=.8,zorder=1)
        ax.text(x+.5,-.58,case_labels[row["case"]],ha="center",va="center",
                fontsize=10,color=BLUE,weight="bold",clip_on=False)
    ax.axvline(end,color=GRID,lw=.8)
    for idx,n in enumerate(SIGNALS):
        ax.axhline(idx+.8,color=GRID,lw=.65,zorder=1)
        color=TEAL if n in ("signed_lt","min_value","wb_data","wb_enable") else NAVY
        ys=[row["signals"][n] for row in rows]
        if n in ONE_BIT:
            ax.step([*xs,end],[idx+(.08 if v else .57) for v in [*ys,ys[-1]]],
                    where="post",color=color,lw=1.45,zorder=3)
            for x,v in zip(xs,ys):
                ax.text(x+.50,idx+(.29 if v else .37),str(v),ha="center",va="center",
                        fontsize=9,color=color)
        else:
            ax.hlines([idx+.14,idx+.63],xs[0],end,color=color,alpha=.55,lw=.65)
            for j,(x,v) in enumerate(zip(xs,ys)):
                if j and ys[j-1]!=v:
                    ax.plot([x-.035,x+.035],[idx+.14,idx+.63],lw=1,color=color)
                    ax.plot([x-.035,x+.035],[idx+.63,idx+.14],lw=1,color=color)
                label=(f"x{v}" if n=="rd" else {0:"NONE",1:"ADD",2:"SLT",3:"MIN"}[v]
                       if n=="alu_control" else f"{v:08X}")
                ax.text(x+.5,idx+.395,label,ha="center",va="center",fontfamily="DejaVu Sans Mono",
                        fontsize=9.2,color=color)
    ax.set_xlim(xs[0],end)
    ax.set_ylim(len(SIGNALS)-.2,-.25)
    ax.set_yticks([i+.36 for i in range(len(SIGNALS))],[labels[n] for n in SIGNALS],
                  color=INK,fontsize=10)
    ax.set_xticks([*xs,end], [str(int(x)) for x in [*xs,end]],color=GRAY,fontsize=9)
    ax.tick_params(length=0,pad=7)
    ax.set_xlabel("Simulation time (ns)",color=GRAY,fontsize=10)
    for spine in ax.spines.values():spine.set_visible(False)
    fig.text(.068,.033,"Sampled after input changes. Hex buses are shown without 0x. Intervals are combinational test stimulus.",fontsize=9.4,color=GRAY)
    save(fig,dest,stem)

def validate_netlist(path):
    m=json.loads(path.read_text())["modules"]["cp4_min_execute"]
    p={k:v["bits"] for k,v in m["ports"].items()}
    n={k:v["bits"] for k,v in m["netnames"].items()}
    c=list(m["cells"].values())
    width={"instr":32,"operand_a":32,"operand_b":32,"pc":32,"valid":1,"rs1":5,"rs2":5,"rd":5,
           "alu_op":2,"alu_control":2,"reg_write":1,"alu_src":1,"result_src":2,"mem_read":1,
           "mem_write":1,"branch":1,"jump":1,"pc_src":1,"signed_lt":1,"wb_data":32,
           "wb_enable":1,"pc_plus4":32,"supported":1}
    assert {k:len(v) for k,v in p.items()}==width
    assert m["ports"]["rd"]["direction"]=="output"
    assert p["rs1"]==p["instr"][15:20] and p["rs2"]==p["instr"][20:25] and p["rd"]==p["instr"][7:12]
    assert p["supported"]==p["reg_write"]
    assert all(set(p[n])=={"0"} for n in ("alu_src","result_src","mem_read","mem_write","branch","jump","pc_src"))
    def driver(bits,kind):
        found=[cell for cell in c if cell["type"]==kind and cell["connections"]["Y"]==bits]
        assert len(found)==1,(kind,bits)
        return found[0]["connections"]
    minimum=driver(n["min_value"],"$mux")
    assert minimum["A"]==p["operand_b"] and minimum["B"]==p["operand_a"] and minimum["S"]==p["signed_lt"]
    assert n["slt_value"]==p["signed_lt"]+["0"]*31
    result=driver(p["wb_data"],"$pmux")
    assert result["A"]==["0"]*32
    words=[result["B"][i:i+32] for i in range(0,len(result["B"]),32)]
    assert len(words)==3 and n["min_value"] in words and n["slt_value"] in words
    add=next(cell["connections"] for cell in c if cell["type"]=="$add" and cell["connections"]["Y"] in words)
    assert {tuple(add[k]) for k in ("A","B")}=={tuple(p["operand_a"]),tuple(p["operand_b"])}
    pc=driver(p["pc_plus4"],"$add")
    other=pc["B"] if pc["A"]==p["pc"] else pc["A"]
    assert p["pc"] in (pc["A"],pc["B"]) and int("".join(reversed(other)),2)==4
    drv={b:cell for cell in c for port,bits in cell["connections"].items()
         if cell["port_directions"][port]=="output" for b in bits}
    def reachable(bits, stop=()):
        seen=set();todo=list(bits)
        while todo:
            bit=todo.pop()
            if bit in seen:continue
            seen.add(bit)
            if bit not in stop and bit in drv:
                cell=drv[bit]
                todo.extend(b for k,v in cell["connections"].items()
                            if cell["port_directions"][k]=="input" for b in v)
        return seen
    qualification=reachable(p["wb_enable"],p["reg_write"])
    assert set(p["valid"]+p["reg_write"]+p["rd"])<=qualification
    selection=reachable(result["S"],p["alu_control"])
    assert set(p["alu_control"])<=selection
    decode=reachable(p["alu_control"]+p["alu_op"])
    instruction_fixed=p["instr"][:7]+p["instr"][12:15]+p["instr"][25:]
    assert set(instruction_fixed)<=decode
    return dict(port_widths=width, min_mux="LT true A / false B", slt="LT + 31 zero bits",
                alu_result="ADD/MIN/SLT word mux with alu_control cone and 32-bit zero default",
                fields="rs1[19:15], rs2[24:20], rd[11:7]", wb_enable="valid + RegWrite + rd cone",
                pc_plus4="PC + 32'd4", decoder="opcode + funct3 + funct7 cone", fixed_control_outputs="zero")

def architecture(dest):
    fig,ax=plt.subplots(figsize=(15.5,8.2))
    fig.subplots_adjust(left=.025,right=.98,bottom=.04,top=.85)
    ax.set_xlim(0,16);ax.set_ylim(8.6,0);ax.axis("off")
    fig.text(.047,.945,"CP4 MIN execution subsystem",fontsize=26,color=NAVY,weight="bold")
    fig.text(.048,.899,"Historical MIN configuration  /  combinational RTL  /  32-bit data and instruction",fontsize=12,color=GRAY)
    def block(x,y,w,h,main,detail,typ="rtl"):
        face,edge=("#eaf5f7",TEAL) if typ=="rtl" else ("#f4f7fb",BLUE)
        ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle="round,pad=.035,rounding_size=.09",
                                   edgecolor=edge,facecolor=face,lw=1.22,zorder=5))
        ax.text(x+w/2,y+h*.38,main,ha="center",va="center",fontsize=11,color=NAVY,weight="bold",zorder=6)
        ax.text(x+w/2,y+h*.73,detail,ha="center",va="center",fontsize=8.7,color=GRAY,zorder=6)
    def path(points,color=NAVY,arrow=True):
        ax.plot(*zip(*points),color=color,lw=1.35,solid_capstyle="round",zorder=2)
        if arrow:
            ax.add_patch(FancyArrowPatch(points[-2],points[-1],arrowstyle="-|>",mutation_scale=12,
                                         color=color,lw=1.25,shrinkA=0,shrinkB=0,zorder=4))
    def label(x,y,n,color=NAVY,ha="center"):
        ax.text(x,y,n,ha=ha,va="center",fontsize=8.8,color=color,
                bbox={"facecolor":"white","edgecolor":"none","pad":1.4},zorder=7)
    def joint(x,y,color=NAVY):ax.add_patch(Circle((x,y),.045,color=color,zorder=4))
    def bridge(x,y,color=PURPLE):
        ax.add_patch(Rectangle((x-.08,y-.14),.30,.28,facecolor="white",edgecolor="none",zorder=3))
        verts=[(x,y-.14),(x+.21,y-.112),(x+.21,y+.112),(x,y+.14)]
        ax.add_patch(PathPatch(MplPath(verts,[MplPath.MOVETO,MplPath.CURVE4,MplPath.CURVE4,MplPath.CURVE4]),
                               edgecolor=color,facecolor="none",lw=1.35,zorder=4))
    # Upper plane: packed instruction, independent register fields and WB qualification.
    block(.45,1.03,1.7,.67,"Instruction","instr [32]","port")
    block(3.05,.85,2.1,.77,"Instruction decoder","opcode / funct3 / funct7")
    block(3.05,1.85,2.1,.74,"Field extraction","rs1 [5] · rs2 [5] · rd [5]")
    block(5.75,1.70,1.9,.60,"rs1, rs2","two index ports","port")
    block(6.12,2.66,1.82,.50,"rd [5]","from instr[11:7]","port")
    block(9.35,.43,1.45,.62,"Valid","valid [1]","port")
    block(12.0,1.0,2.0,1.57,"Write qualification","valid ∧ RegWrite ∧ rd ≠ 0")
    block(14.42,1.46,1.42,.67,"WB enable","wb_enable [1]","port")
    path([(2.15,1.37),(2.63,1.37),(3.05,1.37)])
    path([(2.63,1.37),(2.63,2.21),(3.05,2.21)]);joint(2.63,1.37)
    path([(5.15,2.04),(5.75,2.04)])
    path([(5.15,2.45),(12.0,2.45)],arrow=True);label(9.72,2.31,"rd [5]")
    path([(7.03,2.45),(7.03,2.66)]);joint(7.03,2.45)
    path([(10.8,.74),(12.96,.74),(12.96,1.0)],PURPLE)
    path([(5.15,1.06),(8.9,1.06),(8.9,1.38),(12.0,1.38)],PURPLE)
    label(7.5,.91,"RegWrite [1] (supported)",PURPLE)
    path([(14,1.79),(14.42,1.79)],PURPLE)
    path([(5.15,1.45),(8.15,1.45),(8.15,2.83),(10.55,2.83),(10.55,4.76),(11.6,4.76)],PURPLE)
    label(6.68,1.32,"ALUControl [2]",PURPLE)
    bridge(8.15,2.45)
    path([(7.8,2.45),(8.52,2.45)],arrow=False)
    ax.text(3.02,2.88,"Also exposes ALUOp [2] and supported [1]",fontsize=8.6,color=GRAY)

    # Lower plane: 64-bit operand bundle fan-out and a shared, single-bit LT fan-out.
    block(.45,4.05,1.85,.82,"Operands A, B","external [32 each]","port")
    block(3.55,3.3,2.52,.80,"Signed compare","subtract + overflow correction")
    block(6.65,4.88,2.08,.77,"MIN select MUX","LT ? A : B")
    block(7.68,3.28,2.02,.76,"SLT zero extend","31 zeros + LT")
    block(3.55,5.9,2.52,.73,"ADD","A + B mod 2³²")
    block(11.6,4.03,2.13,1.83,"ALU result MUX","ADD / SLT / MIN")
    ax.text(12.665,5.65,"Default: 32'h00000000",ha="center",va="center",
            fontsize=8.7,color=GRAY,zorder=6)
    block(14.24,4.77,1.60,.73,"WB data","wb_data [32]","port")
    path([(2.30,4.48),(2.82,4.48),(2.82,3.69),(3.55,3.69)])
    path([(2.82,4.48),(2.82,5.29),(6.65,5.29)])
    path([(2.82,5.29),(2.82,6.27),(3.55,6.27)])
    joint(2.82,4.48);joint(2.82,5.29);label(4.67,5.14,"A, B [64 total]")
    path([(6.07,3.69),(7.68,3.69)],TEAL)
    path([(7.08,3.69),(7.08,4.88)],TEAL);joint(7.08,3.69,TEAL)
    label(6.87,3.50,"signed_lt [1]",TEAL)
    path([(9.70,3.69),(10.12,3.69),(10.12,4.35),(11.6,4.35)])
    bridge(10.55,4.35);path([(10.25,4.35),(10.90,4.35)],arrow=False)
    path([(8.73,5.29),(11.6,5.29)]);label(9.57,5.13,"MIN [32]")
    path([(6.07,6.27),(11.08,6.27),(11.08,5.61),(11.6,5.61)])
    label(8.90,6.10,"ADD [32]")
    label(11.22,4.19,"SLT [32]")
    path([(13.73,5.12),(14.24,5.12)])

    # PC is an independent combinational candidate, no architectural state.
    block(.45,7.19,1.7,.68,"PC","pc [32]","port")
    block(3.55,7.14,2.52,.77,"Increment","+4 mod 2³²")
    block(7.02,7.18,2.0,.70,"Sequential PC","pc_plus4 [32]","port")
    path([(2.15,7.52),(3.55,7.52)]);path([(6.07,7.52),(7.02,7.52)])
    ax.text(9.72,7.25,"Other output controls",fontsize=10.5,color=NAVY,weight="bold")
    ax.text(9.72,7.55,"ALUSrc=0 · ResultSrc=00 · MemRead/Write=0",fontsize=8.9,color=GRAY)
    ax.text(9.72,7.81,"Branch=0 · Jump=0 · PCSrc=0",fontsize=8.9,color=GRAY)
    ax.text(.45,8.36,"Blue box: interface port    Teal box: implemented logic    ●: wire junction    Arch: crossing without contact",fontsize=9.6,color=GRAY)
    ax.text(15.74,8.36,"[n] denotes signal width",fontsize=8.6,color=GRAY,ha="right")
    save(fig,dest,"cp4_execution_architecture")

def produce(out, word_level):
    out.mkdir()
    checked=revalidate_vcd()
    net=validate_netlist(word_level)
    (out/"figure-validation.json").write_text(json.dumps({"waveform":checked,"netlist":net},indent=2))
    rows=checked["samples"]
    waveform(rows[:7],out,"cp4_waveform_min_alu","MIN and shared SLT comparison",
             "Signed comparisons, operand selection and wraparound ADD from the verified VCD")
    waveform(rows[7:],out,"cp4_waveform_writeback_pc","Write-back suppression and PC + 4",
             "Zero destination, invalid slot, unsupported official MIN word and 32-bit PC wrap")
    architecture(out)

