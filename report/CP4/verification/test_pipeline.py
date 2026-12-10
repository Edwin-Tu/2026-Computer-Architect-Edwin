import itertools
import random
import struct
import unittest

from model import Pipeline, decode, min_bits

MASK = 0xffffffff


def rr(op, rd, a, b):
    return (b << 20) | (a << 15) | (rd << 7) | {"MIN": 11, "ADD": 51}[op]


def lw(rd, a, imm=0):
    return ((imm & 4095) << 20) | (a << 15) | (2 << 12) | (rd << 7) | 3


def beq(a, b, imm):
    return (((imm >> 12) & 1) << 31) | (((imm >> 5) & 63) << 25) | (b << 20) | (
        a << 15) | (((imm >> 1) & 15) << 8) | (((imm >> 11) & 1) << 7) | 99


def signed_min(a, b):
    av, bv = struct.unpack("<ii", struct.pack("<II", a, b))
    return min(av, bv) & MASK


def reference(operations, registers, memory, start):
    regs = [0, *registers[1:]]
    pc = start
    retired = []
    while pc in operations:
        retired.append(pc)
        op, rd, a, b = operations[pc]
        pc = (pc + 4) & MASK
        if op == "BEQ":
            if regs[a] == regs[b]:
                pc = (pc + rd - 4) & MASK
        else:
            value = {"MIN": lambda: signed_min(regs[a], regs[b]),
                     "ADD": lambda: (regs[a] + regs[b]) % (1 << 32),
                     "LW": lambda: memory[(regs[a] + b) % (1 << 32)]}[op]()
            if rd:
                regs[rd] = value
    return regs, pc, retired


def exercise(ops, regs, memory, start=0):
    addresses = [(start + 4 * i) & MASK for i in range(len(ops))]
    words = []
    for op, rd, a, b in ops:
        words.append(beq(a, b, rd) if op == "BEQ" else
                     lw(rd, a, b) if op == "LW" else rr(op, rd, a, b))
    cpu = Pipeline(dict(zip(addresses, words)), regs, memory, start)
    cycles = cpu.run()
    return cpu, cycles, reference(dict(zip(addresses, ops)), regs, memory, start)


class Verification(unittest.TestCase):
    def test_boundary_pairs(self):
        values = [0, 1, 4, 0x7ffffffe, 0x7fffffff, 0x80000000, 0x80000001, 0xfffffffe, MASK]
        for a, b in itertools.product(values, repeat=2):
            self.assertEqual(min_bits(a, b), signed_min(a, b))

    def test_random_pairs(self):
        rng = random.Random(0x5A)
        for _ in range(10000):
            a, b = (rng.getrandbits(32) for _ in range(2))
            self.assertEqual(min_bits(a, b), signed_min(a, b))

    def test_decode(self):
        for rd, a, b in itertools.product(range(32), repeat=3):
            result = decode(rr("MIN", rd, a, b))
            self.assertEqual((result.rd, result.rs1, result.rs2), (rd, a, b))
            self.assertEqual(result.control.alu_op, "CUSTOM_MIN")
        for bit in (0, 1, 2, 3, 4, 5, 6, 12, 13, 14, *range(25, 32)):
            with self.assertRaises(ValueError):
                decode(rr("MIN", 0, 0, 0) ^ (1 << bit))

    def test_latches_and_writeback(self):
        regs = [0, 3, MASK, *([0] * 29)]
        cpu = Pipeline({0xfffffffc: rr("MIN", 1, 1, 2)}, regs, {}, 0xfffffffc)
        cpu.step()
        self.assertEqual((cpu.pc, cpu.ifid.pc), (0, 0xfffffffc))
        cpu.step()
        ex = cpu.idex
        self.assertEqual((ex.a, ex.b, ex.insn.rd), (3, MASK, 1))
        self.assertEqual(tuple(vars(ex.insn.control).values()),
                         ("CUSTOM_MIN", True, False, False, False, 0, False, False))
        cpu.step()
        self.assertEqual(tuple(vars(cpu.exmem).values()),
                         (0xfffffffc, 1, MASK, False, False, True, 0))
        cpu.step()
        self.assertEqual(tuple(vars(cpu.memwb).values()), (0xfffffffc, 1, MASK, 0, True, 0))
        self.assertEqual(cpu.regs[1], 3)
        cpu.step()
        self.assertEqual(cpu.regs[1], MASK)
        self.assertEqual(cpu.retired, [0xfffffffc])
        self.assertFalse(any((cpu.ifid, cpu.idex, cpu.exmem, cpu.memwb)))

    def test_timing_scenarios(self):
        m = ("MIN", 4, 1, 2)
        independent = ("MIN", 5, 1, 3)
        dep = ("MIN", 5, 4, 3)
        add = ("ADD", 4, 1, 3)
        consumer = ("ADD", 6, 4, 3)
        zero = ("MIN", 0, 1, 2)
        use_zero = ("MIN", 5, 0, 3)
        cases = [
            ([m], 5, []),
            ([m, independent, ("MIN", 6, 2, 3)], 7, []),
            ([add, dep], 6, [("EX/MEM", 4)]),
            ([m, consumer], 6, [("EX/MEM", 4)]),
            ([m, dep], 6, [("EX/MEM", 4)]),
            ([("LW", 4, 0, 0), dep], 7, [("stall", 4), ("MEM/WB", 4)]),
            ([zero, use_zero], 6, []),
            ([("BEQ", 12, 0, 0), m, independent, use_zero], 8, [("flush", 12)]),
            ([m, independent, consumer], 7, [("MEM/WB", 4)]),
            ([m, add, dep], 7, [("EX/MEM", 4)]),
            ([m, independent, zero, consumer], 8, []),
            ([("LW", 0, 0, 0), use_zero], 6, []),
        ]
        for ops, cycles, events in cases:
            with self.subTest(ops=ops):
                cpu, actual, expected = exercise(ops, [9, 3, MASK, 1] + [0] * 28, {0: 17})
                self.assertEqual((cpu.regs, cpu.pc, cpu.retired), expected)
                self.assertEqual((actual, cpu.events), (cycles, events))

    def test_bubble_flush_state(self):
        regs = [0] * 32
        consumer = rr("MIN", 2, 1, 0)
        cpu = Pipeline({0: lw(1, 0), 4: consumer}, regs, {0: MASK})
        cpu.step()
        cpu.step()
        held = cpu.ifid
        cpu.step()
        self.assertIs(cpu.ifid, held)
        self.assertIsNone(cpu.idex)
        self.assertEqual(cpu.pc, 8)
        self.assertTrue(cpu.exmem.mem_read)
        cpu = Pipeline({0: beq(0, 0, 12), 4: 0xffffffff, 8: consumer, 12: consumer}, regs, {})
        for _ in range(3):
            cpu.step()
        self.assertEqual(cpu.pc, 12)
        self.assertIsNone(cpu.ifid)
        self.assertIsNone(cpu.idex)
        self.assertEqual(cpu.exmem.pc, 0)
        cpu.run()
        self.assertEqual(cpu.retired, [0, 12])

    def test_random_programs(self):
        rng = random.Random(0x20265A)
        for _ in range(500):
            regs = [rng.getrandbits(32) for _ in range(32)]
            mem = {4 * i: rng.getrandbits(32) for i in range(8)}
            ops = []
            for i in range(32):
                rd, a, b = (rng.randrange(8) for _ in range(3))
                op = rng.choice(("MIN", "MIN", "ADD", "LW", "BEQ"))
                if op == "LW":
                    a, b = 0, 4 * b
                if op == "BEQ":
                    rd = (8 if i < 30 else 4)
                    b = a if rng.randrange(2) else b
                ops.append((op, rd, a, b))
            initial_memory = dict(mem)
            cpu, _, expected = exercise(ops, regs, mem)
            self.assertEqual((cpu.regs, cpu.pc, cpu.retired), expected)
            self.assertIsNot(cpu.memory, initial_memory)
            self.assertEqual(cpu.memory, initial_memory)


if __name__ == "__main__":
    unittest.main(verbosity=2)

