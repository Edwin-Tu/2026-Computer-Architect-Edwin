"""Controlled Yosys and Icarus experiments. Every artifact stays in the run directory."""
import collections
import csv
import hashlib
import json
import os
import re
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

def sha(path):
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()

def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Expected one exact occurrence of {old!r}")
    return text.replace(old, new)

def integrated_variants():
    data = (ROOT / "rtl/cp4_min_execute.sv").read_text()
    a = data
    min_lines = (
        "            HISTORICAL_MIN: begin\n                alu_op = OP_CUSTOM_MIN;\n"
        "                alu_control = CTRL_MIN;\n            end\n",
        "    logic [31:0] min_value;\n",
        "    assign min_value = signed_lt ? operand_a : operand_b;\n",
        "            CTRL_MIN: wb_data = min_value;\n",
    )
    for line in min_lines:
        a = replace_once(a, line, "")
    return {"A": a, "B": data, "C": separately_expressed(data)}

def separately_expressed(text):
    # The SLT expression is deliberately separate, but algebraically and
    # structurally identical. The normal synthesis passes are unchanged.
    separate = """    wire [31:0] slt_difference = operand_a - operand_b;
    wire slt_overflow = (operand_a[31] ^ operand_b[31])
                      & (slt_difference[31] ^ operand_a[31]);
    wire slt_compare = slt_difference[31] ^ slt_overflow;
    assign slt_value = {31'b0, slt_compare};"""
    return replace_once(text, "    assign slt_value = {31'b0, signed_lt};", separate)

def alu_variants(verified):
    source = """`timescale 1ns/1ps
`default_nettype none
module cp4_alu_experiment (
    input wire [31:0] operand_a, operand_b,
    input wire [1:0] alu_control,
    output wire signed_lt,
    output logic [31:0] wb_data
);
    logic [31:0] difference, min_value, slt_value;
    logic subtraction_overflow;
"""
    core = verified[verified.index("    assign difference"):verified.index("    assign supported")]
    for name, value in (("CTRL_ADD", "2'd1"), ("CTRL_SLT", "2'd2"), ("CTRL_MIN", "2'd3")):
        core = core.replace(name, value)
    b = source + core + "endmodule\n`default_nettype wire\n"
    a = b.replace("difference, min_value, slt_value", "difference, slt_value")
    a = replace_once(a, "    assign min_value = signed_lt ? operand_a : operand_b;\n", "")
    a = replace_once(a, "            2'd3: wb_data = min_value;\n", "")
    return {"A": a, "B": b, "C": separately_expressed(b)}

class Runner:
    def __init__(self, suite, out):
        self.suite = suite.resolve()
        self.out = out
        self.commands = []
        self.env = dict(os.environ)
        self.env.update(PATH=os.pathsep.join([str(self.suite/"bin"), str(self.suite/"lib"),
                                              self.env.get("PATH","")]),
                        TEMP=str(out), TMP=str(out))

    def tool(self, name):
        return self.suite/"bin"/(name + (".exe" if os.name=="nt" else ""))

    def run(self, directory, label, argv, limit=45):
        cmd = [str(x) for x in argv]
        start = time.perf_counter()
        try:
            p = subprocess.run(cmd, cwd=directory, env=self.env, timeout=limit,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            code, data = p.returncode, p.stdout
        except subprocess.TimeoutExpired as err:
            code, data = "timeout", (err.stdout or b"") + b"\nTIMEOUT\n"
        except OSError as err:
            code, data = "launch_error", str(err).encode()
        (directory/(label+".log")).write_bytes(data)
        self.commands.append(dict(cwd=str(directory), label=label, argv=cmd, exit_code=code,
                                  seconds=round(time.perf_counter()-start, 4)))
        (self.out/"commands.json").write_text(json.dumps(self.commands, indent=2))
        if code != 0:
            raise RuntimeError(f"{directory.name}/{label}: {code}")
        return data

def mul_free_statistics(design):
    c = collections.Counter(v["type"] for v in design["cells"].values())
    return dict(cells=sum(c.values()), cell_types=dict(c),
                wires=len(design["netnames"]),
                wire_bits=sum(len(w["bits"]) for w in design["netnames"].values()),
                latch=sum(n for t,n in c.items() if "latch" in t.lower()),
                flop=sum(n for t,n in c.items() if "dff" in t.lower()),
                memory=sum(n for t,n in c.items() if "mem" in t.lower())+len(design.get("memories",{})))

def connectivity(module):
    names = module["netnames"]
    lt = names["signed_lt"]["bits"][0]
    slt = names["slt_value"]["bits"][0] if "slt_value" in names else None
    min_w = names.get("min_value",{}).get("bits")
    min_candidates = [
        cell["connections"]["S"][0] for cell in module["cells"].values()
        if min_w and cell["type"] == "$mux" and cell["connections"]["Y"] == min_w
    ]
    counts = collections.Counter(c["type"] for c in module["cells"].values())
    fans = sum(lt in bits for c in module["cells"].values()
               for p,bits in c["connections"].items() if c["port_directions"][p]=="input")
    return dict(observed_lt_bit=lt, slt_lsb=slt, min_mux_selector=min_candidates,
                same_lt=(slt==lt and min_candidates==[lt]), subtractors=counts["$sub"], separate_slt_bit=names.get("slt_compare",{}).get("bits",[None])[0],
                xor_cells=counts["$xor"], mapped_or_word_lt_fanout=fans)


def mapped_lt_sensitivity(module, scope):
    """Cut the named LT net for one unequal pair and observe both output paths."""
    ports = module["ports"]
    cells = module["cells"].values()
    lt = ports["signed_lt"]["bits"][0]
    drivers = {bit: cell for cell in cells for name, bits in cell["connections"].items()
               if cell["port_directions"][name] == "output" for bit in bits}
    binary = {"AND": lambda a,b:a&b, "NAND":lambda a,b:1^(a&b),
              "OR":lambda a,b:a|b, "NOR":lambda a,b:1^(a|b),
              "ANDNOT":lambda a,b:a&(1^b), "ORNOT":lambda a,b:a|(1^b),
              "XOR":lambda a,b:a^b, "XNOR":lambda a,b:1^a^b}
    values = {}
    for op, control, instruction in (("MIN", 3, 0x00b5050b), ("SLT", 2, 0x00b52533)):
        results = []
        for override in (0, 1):
            inputs = {"operand_a":3, "operand_b":9}
            inputs.update({"instr":instruction,"pc":0,"valid":1} if scope=="integrated"
                          else {"alu_control":control})
            known = {"0":0,"1":1}
            for name, integer in inputs.items():
                for i, bit in enumerate(ports[name]["bits"]):
                    known[bit] = (integer >> i) & 1
            known[lt]=override
            def bit_value(bit):
                if bit not in known:
                    cell=drivers[bit]
                    con=cell["connections"]
                    tag=cell["type"][2:-1]
                    a=bit_value(con["A"][0])
                    if tag=="NOT":
                        result=1^a
                    else:
                        b=bit_value(con["B"][0])
                        result=(b if bit_value(con["S"][0]) else a) if tag=="MUX" else binary[tag](a,b)
                    known[bit]=result
                return known[bit]
            results.append(sum(bit_value(bit)<<i for i,bit in enumerate(ports["wb_data"]["bits"])))
        values[op]=results
    assert values=={"MIN":[9,3],"SLT":[0,1]},values
    return values


def miter_text(scope, has_min):
    common = """`timescale 1ns/1ps
`default_nettype none
module comparison_miter #(
    parameter HAS_MIN = @MIN@
)(
    input wire [31:0] operand_a, operand_b@PORTS@,
    output wire correct
);
    wire ref_lt = $signed(operand_a) < $signed(operand_b);
    wire [31:0] ref_min_data = ref_lt ? operand_a : operand_b;
"""
    common = common.replace("@MIN@", "1'b1" if has_min else "1'b0")
    if scope=="alu":
        return common.replace("@PORTS@", ", input wire [1:0] alu_control") + """
    wire signed_lt;
    wire [31:0] wb_data;
    cp4_alu_experiment dut(.*);
    wire [31:0] ref_data = alu_control == 2'd1 ? operand_a + operand_b :
                           alu_control == 2'd2 ? {31'b0,ref_lt} :
                           HAS_MIN && alu_control == 2'd3 ? ref_min_data : 32'b0;
    assign correct = wb_data == ref_data && signed_lt == ref_lt;
endmodule
`default_nettype wire
"""
    return common.replace("@PORTS@", ", input wire [31:0] instr, pc, input wire valid") + """
    wire supported, reg_write, alu_src, mem_read, mem_write, branch, jump, pc_src;
    wire signed_lt, wb_enable;
    wire [4:0] rs1, rs2, rd;
    wire [1:0] alu_op, alu_control, result_src;
    wire [31:0] wb_data, pc_plus4;
    cp4_min_execute dut(.*);
    wire ref_min = HAS_MIN && instr[6:0] == 7'd11 && instr[14:12] == 0 && instr[31:25] == 0;
    wire ref_add = instr[6:0] == 7'd51 && instr[14:12] == 0 && instr[31:25] == 0;
    wire ref_slt = instr[6:0] == 7'd51 && instr[14:12] == 2 && instr[31:25] == 0;
    wire ref_supported = ref_add || ref_slt || ref_min;
    wire [31:0] ref_data = ref_min ? ref_min_data :
                           ref_add ? operand_a + operand_b :
                           ref_slt ? {31'b0,ref_lt} : 32'b0;
    assign correct = supported == ref_supported && reg_write == ref_supported
                  && signed_lt == ref_lt && wb_data == ref_data && pc_plus4 == pc + 32'd4
                  && {rs2,rs1,rd} == {instr[24:15],instr[11:7]}
                  && alu_op == (ref_min ? 2'd2 : (ref_supported ? 2'd1 : 2'd0))
                  && alu_control == (ref_min ? 2'd3 : (ref_slt ? 2'd2 : (ref_add ? 2'd1 : 2'd0)))
                  && {alu_src,result_src,mem_read,mem_write,branch,jump,pc_src} == 8'b0
                  && wb_enable == (valid && ref_supported && instr[11:7] != 5'd0);
endmodule
`default_nettype wire
"""

def directed(scope):
    if scope=="alu":
        args = "logic [1:0] alu_control; comparison_miter dut(.*);"
        stimulus = "for (integer op=0; op<4; op++) begin alu_control=2'(op); run_ops(); end"
    else:
        args = ("logic [31:0] instr, pc=32'hffff_fffc; logic valid=1;"
                " comparison_miter dut(.*);")
        stimulus = """
        instr=32'h00b50533; run_ops();
        instr=32'h00b52533; run_ops();
        instr=32'h00b5050b; run_ops();
        instr=32'h00b5250b; run_ops();
        instr=32'h00b5000b; run_ops();
        instr=32'h00b5050b; valid=0; run_ops();
"""
    return """`timescale 1ns/1ps
module tb;
    logic [31:0] operand_a, operand_b;
    wire correct;
    integer count=0;
    @ARGS@
    task automatic check(input logic [31:0] a,b);
        operand_a=a; operand_b=b; #1; count=count+1;
        if (correct !== 1'b1) $fatal(1,"directed failure row=%0d a=%h b=%h",count,a,b);
    endtask
    task automatic run_ops;
        check(3,9); check(-32'd7,-32'd12); check(32'h80000000,32'h7fffffff);
        check(32'h7fffffff,32'h80000000); check(5,5); check(32'hffffffff,1);
    endtask
    initial begin
        @STIMULUS@
        $display("PASS transactions=%0d",count);
        $finish;
    end
endmodule
""".replace("@ARGS@",args).replace("@STIMULUS@",stimulus)

def write_text(path, text):
    path.write_text(text, encoding="ascii", newline="\n")

def evaluate_one(run, scope, variant, source):
    d=run.out/(scope+"-"+variant)
    d.mkdir()
    top = "cp4_min_execute" if scope=="integrated" else "cp4_alu_experiment"
    if scope=="integrated" and variant=="B":
        (d/"dut.sv").write_bytes((ROOT/"rtl/cp4_min_execute.sv").read_bytes())
    else:
        write_text(d/"dut.sv",source)
    write_text(d/"miter.sv",miter_text(scope,variant!="A"))
    write_text(d/"tb.sv",directed(scope))
    write_text(d/"synth.ys", f"""read_verilog -sv dut.sv
hierarchy -check -top {top}
write_rtlil elaborated.rtlil
proc
write_json lowered.json
opt
check -assert
write_json word-level.json
synth -top {top}
check -assert
stat
write_json generic.json
""")
    result = run.run(d,"synthesis",[run.tool("yosys"),"-s","synth.ys"])
    assert b"Found and reported 0 problems." in result
    for name, read in (("rtl","read_verilog -sv dut.sv miter.sv"),
                       ("mapped","read_json generic.json\nread_verilog -sv miter.sv")):
        write_text(d/(name+"-proof.ys"),read+"\nprep -top comparison_miter -flatten\n"
                   "check -assert\nsat -verify -prove correct 1 -show-inputs -show-outputs\n")
        result = run.run(d,name+"-proof",[run.tool("yosys"),"-s",name+"-proof.ys"])
        assert b"no model found: SUCCESS!" in result
    run.run(d,"compile",[run.tool("iverilog"),"-g2012","-Wall","-s","tb","-o","directed.vvp",
                         "dut.sv","miter.sv","tb.sv"])
    result = run.run(d,"directed",[run.tool("vvp"),"directed.vvp"])
    appropriate = 36 if scope=="integrated" else 24
    assert f"PASS transactions={appropriate}".encode() in result
    (d/"directed.vvp").unlink()
    modules={key:json.loads((d/(file+".json")).read_text())["modules"][top]
             for key,file in (("lowered","lowered"),("word","word-level"),("mapped","generic"))}
    stat=mul_free_statistics(modules["mapped"])
    assert not (stat["latch"] or stat["flop"] or stat["memory"])
    return dict(scope=scope,variant=variant,top=top,source_sha256=sha(d/"dut.sv"),
                proof_rtl=True,proof_mapped=True,directed=appropriate,**stat,
                lowered=connectivity(modules["lowered"]),word=connectivity(modules["word"]),
                mapped=connectivity(modules["mapped"]), mapped_lt_cut=mapped_lt_sensitivity(modules["mapped"],scope) if variant!="A" else None)

def synthesize(suite, out):
    run=Runner(suite,out)
    version=run.run(out,"yosys-version",[run.tool("yosys"),"-V"]).decode().strip()
    run.run(out,"iverilog-version",[run.tool("iverilog"),"-V"])
    run.run(out,"vvp-version",[run.tool("vvp"),"-V"])
    variants=integrated_variants()
    alu=alu_variants(variants["B"])
    results=[evaluate_one(run,scope,k,v) for scope,group in (("alu",alu),("integrated",variants))
             for k,v in group.items()]
    original=out/"original-flow";original.mkdir()
    # Same commands as Phase 2, including the post-proc opt and same mapping.
    write_text(original/"synth.ys",(ROOT/"synthesis/synth.ys").read_text().replace("@ROOT@",ROOT.as_posix()))
    run.run(original,"synthesis",[run.tool("yosys"),"-s","synth.ys"])
    baseline=mul_free_statistics(json.loads((original/"generic.json").read_text())["modules"]["cp4_min_execute"])
    write_text(original/"prove.ys",(ROOT/"verification/prove.ys").read_text().replace("@ROOT@",ROOT.as_posix()))
    proof=run.run(original,"proof",[run.tool("yosys"),"-s","prove.ys"])
    assert b"no model found: SUCCESS!" in proof
    main=next(i for i in results if (i["scope"],i["variant"])==("integrated","B"))
    assert baseline["cells"]==main["cells"]==569
    for item in results:
        ref=next(i for i in results if i["scope"]==item["scope"] and i["variant"]=="A")
        item["delta_cells_from_A"]=item["cells"]-ref["cells"]
        item["delta_percent_from_A"]=round(100*item["delta_cells_from_A"]/ref["cells"],4)
    keys=("scope","variant","top","source_sha256","cells","delta_cells_from_A","delta_percent_from_A",
          "wires","wire_bits","latch","flop","memory","directed","proof_rtl","proof_mapped","cell_types")
    with (out/"CP4_SYNTHESIS_COMPARISON.csv").open("w",newline="",encoding="utf-8-sig") as f:
        w=csv.DictWriter(f,fieldnames=keys,extrasaction="ignore");w.writeheader(); w.writerows(results)
    summary=dict(yosys=version,original_flow_baseline=baseline,original_proof=True,variants=results)
    (out/"synthesis-results.json").write_text(json.dumps(summary,indent=2))
    return summary

