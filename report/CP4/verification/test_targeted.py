
import unittest

from model import EXMEM, MEMWB, Pipeline
from test_pipeline import exercise


class TargetedRegression(unittest.TestCase):
    def test_memory_negative_control(self):
        memory = {0: 17}
        snapshot = dict(memory)
        cpu, _, _ = exercise([("LW", 1, 0, 0)], [0] * 32, memory)
        self.assertIs(cpu.memory, memory)
        self.assertIsNot(cpu.memory, snapshot)
        self.assertEqual(cpu.memory, snapshot)
        cpu.memory[0] = 99
        self.assertEqual(cpu.memory, memory)  # Baseline alias incorrectly passes.
        with self.assertRaises(AssertionError):
            self.assertEqual(cpu.memory, snapshot)

    def test_newest_ready_producer_wins(self):
        cpu = Pipeline({}, [0] * 32, {})
        cpu.exmem = EXMEM(4, 4, 9, False, False, True, 0)
        cpu.memwb = MEMWB(0, 4, 3, 0, True, 0)
        self.assertEqual(cpu.operand(4, 0), 9)
        self.assertEqual(cpu.events, [("EX/MEM", 4)])
        self.assertEqual(cpu.operand(0, 42), 0)

    def test_unavailable_load_blocks_older_match(self):
        cpu = Pipeline({}, [0] * 32, {})
        cpu.exmem = EXMEM(4, 4, 0, True, False, True, 1)
        cpu.memwb = MEMWB(0, 4, 3, 0, True, 0)
        with self.assertRaisesRegex(AssertionError, "load-use interlock failed"):
            cpu.operand(4, 0)
        self.assertEqual(cpu.events, [])

        regs = [0] * 32
        regs[2:4] = [3, 7]
        program = [("ADD", 4, 2, 2), ("LW", 4, 0, 0), ("MIN", 5, 4, 3)]
        cpu, cycles, expected = exercise(program, regs, {0: 11})
        self.assertEqual(cycles, 8)
        self.assertEqual(cpu.events, [("stall", 4), ("MEM/WB", 4)])
        self.assertEqual(cpu.regs[5], 7)
        self.assertEqual((cpu.regs, cpu.pc, cpu.retired), expected)


if __name__ == "__main__":
    unittest.main(verbosity=2)
