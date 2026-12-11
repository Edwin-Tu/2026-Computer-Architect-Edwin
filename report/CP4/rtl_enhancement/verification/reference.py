"""Independent two-state contract for the CP4 register-to-register interface."""
from dataclasses import dataclass
from itertools import product
from random import Random

MASK32 = (1 << 32) - 1
# (opcode, funct3, funct7) from the historical CP4 and base RV32I specifications.
INSTRUCTIONS = {(11, 0, 0): "MIN", (51, 0, 0): "ADD", (51, 2, 0): "SLT"}
ENCODINGS = {name: fields for fields, name in INSTRUCTIONS.items()}
CONTROLS = {"MIN": (2, 3), "ADD": (1, 1), "SLT": (1, 2)}
OUTPUTS = (
    ("supported", 1), ("rs1", 5), ("rs2", 5), ("rd", 5), ("alu_op", 2),
    ("alu_control", 2), ("reg_write", 1), ("alu_src", 1), ("result_src", 2),
    ("mem_read", 1), ("mem_write", 1), ("branch", 1), ("jump", 1), ("pc_src", 1),
    ("signed_lt", 1), ("wb_data", 32), ("wb_enable", 1), ("pc_plus4", 32),
)
BOUNDARIES = (-(1 << 31), -(1 << 31) + 1, -65536, -32768, -2, -1, 0,
              1, 2, 32767, 65535, (1 << 31) - 2, (1 << 31) - 1)
SEEDS = (1114405029, 0x13579BDF, 0xC04F2026)
RANDOM_PER_SEED = 4096

@dataclass(frozen=True, slots=True)
class Case:
    name: str
    valid: int
    word: int
    a: int
    b: int
    pc: int
    seed: int | None = None
    mode: str = ""

    def inputs(self):
        return self.valid, self.word & MASK32, self.a & MASK32, self.b & MASK32, self.pc & MASK32

def signed32(value):
    value &= MASK32
    return value if value < (1 << 31) else value - (1 << 32)

def fields(word):
    return word % 128, (word // 4096) % 8, (word // (1 << 25)) % 128

def operation(word):
    return INSTRUCTIONS.get(fields(word), "UNSUPPORTED")

def encode(fields, rs1=10, rs2=11, rd=10):
    opcode, funct3, funct7 = fields
    return opcode + 128 * rd + 4096 * funct3 + (1 << 15) * rs1 + (1 << 20) * rs2 + (1 << 25) * funct7

def expected(case):
    valid, word, a, b, pc = case.inputs()
    name = operation(word)
    signed_a, signed_b = signed32(a), signed32(b)
    lt = int(signed_a < signed_b)
    supported = int(name in CONTROLS)
    rs1 = (word >> 15) % 32
    rs2 = (word >> 20) % 32
    rd = (word >> 7) % 32
    alu_op, alu_control = CONTROLS.get(name, (0, 0))
    result = {"MIN": min(signed_a, signed_b), "ADD": a + b, "SLT": lt}.get(name, 0) & MASK32
    return (supported, rs1, rs2, rd, alu_op, alu_control, supported, 0, 0, 0, 0, 0, 0, 0,
            lt, result, int(bool(valid and supported and rd)), (pc + 4) & MASK32)

def pack(values):
    packed = 0
    for value, (_, width) in zip(values, OUTPUTS, strict=True):
        assert 0 <= value < (1 << width)
        packed = (packed << width) | value
    return f"{packed:024x}"

def unpack(text):
    try:
        value = int(text, 16)
    except ValueError:
        return {"raw_with_unknown": text}
    outputs = {}
    for name, width in reversed(OUTPUTS):
        outputs[name], value = value % (1 << width), value >> width
    return outputs

def decoder_cases():
    return [Case(f"{o:02x}/{f3:x}/{f7:02x}", 1, encode((o, f3, f7)),
                 -(1 << 31), 1, 0x80000000)
            for o, f3, f7 in product(range(128), range(8), range(128))]

def register_cases():
    def reg_value(index):
        if index == 0:
            return 0
        return 7919 * index if index % 2 else -65537 * index
    return [Case(f"x{x}/x{y}/x{d}", 1, encode(ENCODINGS["MIN"], x, y, d),
                 reg_value(x), reg_value(y), 0x1000)
            for x, y, d in product(range(32), repeat=3)]

def boundary_cases():
    return [Case(f"{name}/{a}/{b}", 1, encode(ENCODINGS[name]), a, b, 0xFFFFFFFC)
            for name, a, b in product(ENCODINGS, BOUNDARIES, BOUNDARIES)]

def randomized_cases():
    cases = []
    kinds = ("MIN", "ADD", "SLT", "UNSUPPORTED")
    modes = ("uniform", "boundary", "equal", "mixed_sign", "mixed_sign_swapped")
    for seed in SEEDS:
        rng = Random(seed)
        for i in range(RANDOM_PER_SEED):
            name = kinds[i % len(kinds)]
            mode = modes[(i // 20) % len(modes)]
            fields = ENCODINGS.get(name)
            if fields is None:
                while True:
                    fields = (rng.randrange(128), rng.randrange(8), rng.randrange(128))
                    if fields not in INSTRUCTIONS:
                        break
            rs1, rs2, rd = (rng.randrange(32) for _ in range(3))
            if (i // 4) % 11 == 0:
                rd = 0
            a, b = rng.getrandbits(32), rng.getrandbits(32)
            if mode == "boundary":
                a, b = rng.choice(BOUNDARIES), rng.choice(BOUNDARIES)
            elif mode == "equal":
                b = a
            elif mode == "mixed_sign":
                a, b = a | (1 << 31), b & ((1 << 31) - 1)
            elif mode == "mixed_sign_swapped":
                a, b = a & ((1 << 31) - 1), b | (1 << 31)
            pc = 0xFFFFFFFC if (i // 4) % 13 == 0 else rng.getrandbits(32)
            cases.append(Case(f"{seed:08x}/{i}", int((i // 4) % 5 != 0),
                              encode(fields, rs1, rs2, rd), a, b, pc, seed, mode))
    assert len({c.inputs() for c in cases}) == len(cases)
    return cases

def waveform_cases():
    def row(label, op, a, b, *, valid=1, rd=10, pc=0x1000):
        return Case(label, valid, encode(ENCODINGS.get(op, (11, 2, 0)), rd=rd), a, b, pc)
    return [row("positive_min", "MIN", 3, 9),
            row("negative_min", "MIN", -7, -12),
            row("mixed_min", "MIN", 3, -2),
            row("equal_min", "MIN", 5, 5),
            row("int_min", "MIN", -(1 << 31), (1 << 31) - 1),
            row("slt", "SLT", -1, 0),
            row("add_wrap", "ADD", -1, 1),
            row("x0_suppressed", "MIN", 3, 9, rd=0),
            row("invalid_slot", "MIN", 3, 9, valid=0),
            row("official_min_unsupported", "UNSUPPORTED", 5, 5),
            row("pc_wrap", "MIN", 9, 3, pc=0xFFFFFFFC)]

def mutation_cases():
    return [Case("unequal_min_select_a", 1, 0x00B5050B, 3, 9, 0),
            Case("mixed_negative_lt_unsigned_counterexample", 1, 0x00B5050B, -1, 0, 4),
            Case("official_min_must_remain_unsupported", 1, 0x00B5250B, 3, 9, 8),
            Case("rd_zero_never_commits", 1, encode(ENCODINGS["MIN"], rd=0), 3, 9, 12),
            Case("invalid_slot_never_commits", 0, 0x00B5050B, 3, 9, 16)]

