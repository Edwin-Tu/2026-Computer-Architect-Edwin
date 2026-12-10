"""Verify the Phase 1 design contract; no CPU/RTL simulator is involved."""
from collections import Counter
from itertools import product
import json
from pathlib import Path
from random import Random
import sys
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent
SPEC = json.loads((ROOT / "MIN_DATAPATH_CONNECTIVITY.json").read_text(encoding="utf-8"))
MASK = 0xFFFFFFFF
rng = Random(1114405029)
passed, failed = Counter(), Counter()
first_failures = []

def check(suite, ok, detail=""):
    (passed if ok else failed)[suite] += 1
    if not ok and len(first_failures) < 15:
        first_failures.append({"suite": suite, "case": detail})

def decode(word):
    return (word & 0xFE00707F) == 0x0000000B

def encode(op, f3, f7, rd, rs1, rs2):
    # Concatenate bit fields, independently of the decoder's mask.
    return int(f"{f7:07b}{rs2:05b}{rs1:05b}{f3:03b}{rd:05b}{op:07b}", 2)

def signed_lt(a, b):
    sa, sb = a >> 31, b >> 31
    return bool(sa) if sa != sb else a < b

def reference_min(a, b):
    def signed(word):
        return int.from_bytes(word.to_bytes(4, "little"), "little", signed=True)
    return min(signed(a), signed(b)) & MASK

N = {net["signal"]: net for net in SPEC["nets"]}
SELECT = SPEC["selectors"]

def pick(component, signal, code, values):
    return values[SELECT[component][signal][code]]

def step(word, old, pc, taken, mem_data, target):
    """Exercise the MIN datapath and its architectural outputs."""
    if not decode(word):
        raise ValueError("Outside the model's instruction scope")
    rd, rs1, rs2 = ((word >> offset) & 31 for offset in (7, 15, 20))
    read = lambda index: old[index] if index else 0
    ctrl = {name: net["min_value"] for name, net in N.items() if "min_value" in net}
    a, b = read(rs1), read(rs2)
    rhs = pick("SRC", "ALUSrc", str(ctrl["ALUSrc"]), {"B": b, "Imm": 0})
    lt = signed_lt(a, rhs)
    chosen = pick("MINSEL", "LT", str(int(lt)), {"A": a, "ALUB": rhs})
    operation = {"CUSTOM_MIN": "MIN"}[ctrl["ALUOp"]]
    alu = pick("ALUOUT", "ALUControl", operation, {"MinValue": chosen})
    pc4 = (pc + 4) & MASK
    value = pick("WB", "ResultSrc", ctrl["ResultSrc"],
                 {"ALUResult": alu, "MemData": mem_data, "PC4": pc4})
    pcsrc = int(bool(ctrl["Jump"] or (ctrl["Branch"] and taken)))
    next_pc = pick("NEXT", "PCSrc", str(pcsrc), {"PC4": pc4, "Target": target})
    updated = list(old)
    updated[0] = 0
    if ctrl["RegWrite"] and rd:
        updated[rd] = value
    return updated, next_pc, (a, b, rhs, chosen, value, operation, pcsrc), ctrl

def exercise(rd, rs1, rs2, old, pc, taken):
    word = encode(11, 0, 0, rd, rs1, rs2)
    new, next_pc, trace, ctrl = step(word, old, pc, taken, 0xDEADBEEF, 0x80000000)
    a, b = (old[index] if index > 0 else 0 for index in (rs1, rs2))
    want = reference_min(a, b)
    expected_regs = [0] + [want if index == rd else old[index] for index in range(1, 32)]
    controls_ok = all(ctrl[key] == value for key, value in {
        "RegWrite": 1, "ALUSrc": 0, "MemRead": 0, "MemWrite": 0,
        "Branch": 0, "Jump": 0, "ResultSrc": "00", "ALUControl": "MIN", "PCSrc": 0,
    }.items())
    return (new == expected_regs and trace == (a, b, b, want, want, "MIN", 0)
            and want in (a, b) and next_pc == (pc + 4) % (2**32) and controls_ok)

# Full discriminant space and every register triple, with separate literal examples.
for op, f3, f7 in product(range(128), range(8), range(128)):
    check("decoder tuples", decode(encode(op, f3, f7, 10, 10, 11)) == (
        (op, f3, f7) == (11, 0, 0)), [op, f3, f7])
for rd, rs1, rs2 in product(range(32), repeat=3):
    check("decoder register triples", decode(encode(11, 0, 0, rd, rs1, rs2)), [rd, rs1, rs2])
for word, expected in [(0x00B5050B, True), (0x00B5250B, False), (0x00B52533, False),
                       (0x00000013, False), (0x00002003, False), (0x00000063, False)]:
    check("decoder literal words", decode(word) == expected, hex(word))

edges = [0, 1, 4, 7, 0x7FFFFFFF, 0x80000000, 0x80000001, 0xFFFFFFF0, 0xFFFFFFFF]
for a, b in product(edges, repeat=2):
    result = a if signed_lt(a, b) else b
    check("directed comparisons", result == reference_min(a, b) and result in (a, b), [a, b])
for a, b in [(0x80000000, 1), (0x7FFFFFFF, 0xFFFFFFFF)]:
    check("overflow negative controls", signed_lt(a, b) != bool(((a-b) & MASK) >> 31), [a, b])

for _ in range(50000):
    a, b = rng.getrandbits(32), rng.getrandbits(32)
    check("random comparisons", (a if signed_lt(a, b) else b) == reference_min(a, b), [a, b])

directed = [(3, 1, 2), (1, 1, 2), (2, 1, 2), (1, 1, 1),
            (3, 0, 2), (3, 1, 0), (0, 1, 2), (0, 0, 0), (3, 0, 0)]
for rd, rs1, rs2 in directed:
    for a, b in product(edges, repeat=2):
        # Keep x0 backing slot nonzero to test literal architectural read-zero.
        check("directed architectural steps",
              exercise(rd, rs1, rs2, [0xBAD, a, b] + [0x5678] * 29, 0xFFFFFFFC, True),
              [rd, rs1, rs2, a, b])
for _ in range(10000):
    rd, rs1, rs2 = [rng.randrange(32) for _ in range(3)]
    check("random architectural steps", exercise(
          rd, rs1, rs2, [rng.getrandbits(32) for _ in range(32)],
          rng.getrandbits(30) << 2, bool(rng.getrandbits(1))), [rd, rs1, rs2])

components = {entry["id"]: entry for entry in SPEC["components"]}
svg_groups = {el.attrib["id"] for el in ElementTree.parse(
    ROOT / "MIN_DATAPATH_REVIEW.svg").iter("{http://www.w3.org/2000/svg}g") if "id" in el.attrib}
check("structural assertions", svg_groups == set(components), "SVG component IDs")
check("structural assertions", len(N) == len(SPEC["nets"]), "unique nets")
for name, net in N.items():
    drivers = {f"{key}.{name}" for key, item in components.items() if name in item["outputs"]}
    loads = {f"{key}.{name}" for key, item in components.items() if name in item["inputs"]}
    check("structural assertions", drivers == {net["source"]} and loads and
          loads == {dst["port"] for dst in net["destinations"]}, name)
for name, driver, destination, width in [
    ("PC", "PC", "IMEM", 32), ("PC", "PC", "ADD4", 32), ("PC4", "ADD4", "NEXT", 32),
    ("NextPC", "NEXT", "PC", 32), ("Instr", "IMEM", "FIELDS", 32),
    ("rs1 [19:15]", "FIELDS", "RF", 5), ("rs2 [24:20]", "FIELDS", "RF", 5),
    ("rd [11:7]", "FIELDS", "RF", 5), ("A", "RF", "LT", 32),
    ("B", "RF", "SRC", 32), ("ALUB", "SRC", "LT", 32), ("LT", "LT", "MINSEL", 1),
    ("A", "RF", "MINSEL", 32), ("ALUB", "SRC", "MINSEL", 32),
    ("ALUOp", "MAIN", "ALUCTL", "symbolic"), ("ALUControl", "ALUCTL", "ALUOUT", "symbolic"),
    ("MinValue", "MINSEL", "ALUOUT", 32), ("ALUResult", "ALUOUT", "WB", 32),
    ("WBData", "WB", "RF", 32), ("RegWrite", "MAIN", "RF", 1),
]:
    net = N[name]
    check("structural assertions", net["source"] == f"{driver}.{name}" and
          net["width"] == width and any(d["port"] == f"{destination}.{name}"
                                       for d in net["destinations"]), name)
check("structural assertions", SPEC["encoding"] == {"opcode": 11, "funct3": 0, "funct7": 0},
      "JSON encoding")
results = {
    "command": "python -B verification/run_verification.py",
    "python": sys.version.split()[0], "seed": 1114405029,
    "suites": {name: {"pass": passed[name], "fail": failed[name]}
               for name in sorted(passed.keys() | failed.keys())},
    "total_pass": sum(passed.values()), "total_fail": sum(failed.values()),
    "first_failures": first_failures,
}
output = json.dumps(results, indent=2)

print(output)
sys.exit(bool(failed))
