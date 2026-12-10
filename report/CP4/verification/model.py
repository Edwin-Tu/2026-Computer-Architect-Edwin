from dataclasses import dataclass

MASK = 0xffffffff
SIGN = 0x80000000


@dataclass(frozen=True)
class Control:
    alu_op: str
    reg_write: bool = False
    alu_src: bool = False
    mem_read: bool = False
    mem_write: bool = False
    result_src: int = 0
    branch: bool = False
    jump: bool = False


@dataclass(frozen=True)
class Decoded:
    rd: int
    rs1: int
    rs2: int
    imm: int
    control: Control

    @property
    def sources(self):
        return (self.rs1,) if self.control.alu_src else (self.rs1, self.rs2)


def extend(value, bits):
    return value - (1 << bits) if value >> (bits - 1) else value


def decode(word):
    rd, a, b = ((word >> shift) & 31 for shift in (7, 15, 20))
    if word & 0xfe00707f == 0x0b:
        return Decoded(rd, a, b, 0, Control("CUSTOM_MIN", True))
    if word & 0xfe00707f == 0x33:
        return Decoded(rd, a, b, 0, Control("ADD", True))
    if word & 0x707f == 0x2003:
        return Decoded(rd, a, 0, extend(word >> 20, 12),
                       Control("ADD", True, True, True, False, 1))
    if word & 0x707f == 0x63:
        imm = ((word >> 31) << 12) | (((word >> 7) & 1) << 11)
        imm |= (((word >> 25) & 63) << 5) | (((word >> 8) & 15) << 1)
        return Decoded(0, a, b, extend(imm, 13), Control("EQ", branch=True))
    raise ValueError(f"Unsupported instruction {word:08x}")


def min_bits(a, b):
    lt = bool(a & SIGN) if (a ^ b) & SIGN else a < b
    return a if lt else b


@dataclass(frozen=True)
class IFID:
    pc: int
    word: int


@dataclass(frozen=True)
class IDEX:
    pc: int
    insn: Decoded
    a: int
    b: int


@dataclass(frozen=True)
class EXMEM:
    pc: int
    rd: int
    alu: int
    mem_read: bool
    mem_write: bool
    reg_write: bool
    result_src: int


@dataclass(frozen=True)
class MEMWB:
    pc: int
    rd: int
    alu: int
    data: int
    reg_write: bool
    result_src: int

    @property
    def value(self):
        return self.data if self.result_src == 1 else self.alu


class Pipeline:
    def __init__(self, program, regs, memory, pc=0):
        self.program = program
        self.regs = [0, *regs[1:]]
        self.memory = memory
        self.pc = pc
        self.ifid = self.idex = self.exmem = self.memwb = None
        self.retired = []
        self.events = []

    def operand(self, source, value):
        if source == 0:
            return 0
        if self.exmem and self.exmem.reg_write and self.exmem.rd == source:
            assert not self.exmem.mem_read, "load-use interlock failed"
            self.events.append(("EX/MEM", source))
            return self.exmem.alu
        if self.memwb and self.memwb.reg_write and self.memwb.rd == source:
            self.events.append(("MEM/WB", source))
            return self.memwb.value
        return value

    def step(self):
        if self.memwb:
            wb = self.memwb
            if wb.reg_write and wb.rd != 0:
                self.regs[wb.rd] = wb.value
            self.retired.append(wb.pc)

        next_wb = None
        if self.exmem:
            mem = self.exmem
            data = self.memory[mem.alu] if mem.mem_read else 0
            next_wb = MEMWB(mem.pc, mem.rd, mem.alu, data, mem.reg_write, mem.result_src)

        next_mem = target = None
        if self.idex:
            ex = self.idex
            insn = ex.insn
            ctl = insn.control
            a = self.operand(insn.rs1, ex.a)
            b = insn.imm if ctl.alu_src else self.operand(insn.rs2, ex.b)
            alu_control = "MIN" if ctl.alu_op == "CUSTOM_MIN" else ctl.alu_op
            if alu_control == "MIN":
                result = min_bits(a, b)
            elif alu_control == "ADD":
                result = (a + b) & MASK
            else:
                result = int(a == b)
            if ctl.branch and result:
                target = (ex.pc + insn.imm) & MASK
            next_mem = EXMEM(ex.pc, insn.rd, result, ctl.mem_read, ctl.mem_write,
                             ctl.reg_write, ctl.result_src)

        next_id = next_if = None
        if target is not None:
            self.pc = target
            self.events.append(("flush", target))
        else:
            insn = decode(self.ifid.word) if self.ifid else None
            stall = (insn and next_mem and next_mem.mem_read and next_mem.rd != 0
                     and next_mem.rd in insn.sources)
            if stall:
                next_if = self.ifid
                self.events.append(("stall", next_mem.rd))
            else:
                if insn:
                    next_id = IDEX(self.ifid.pc, insn, self.regs[insn.rs1], self.regs[insn.rs2])
                if self.pc in self.program:
                    next_if = IFID(self.pc, self.program[self.pc])
                    self.pc = (self.pc + 4) & MASK
        self.ifid, self.idex, self.exmem, self.memwb = next_if, next_id, next_mem, next_wb

    def run(self, limit=1024):
        cycles = 0
        while self.pc in self.program or any((self.ifid, self.idex, self.exmem, self.memwb)):
            if cycles == limit:
                raise RuntimeError("cycle limit reached")
            self.step()
            cycles += 1
        return cycles

