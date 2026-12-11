
"""Verify the student-added row and the five reasoning examples."""
import struct
from pathlib import Path
import unittest

from model import Pipeline, min_bits

path = Path(__file__).with_name("verify_design.py")
scope = {"__file__": str(path)}
exec(compile(path.read_text(encoding="utf-8").split("# Full discriminant space")[0], str(path), "exec"), scope)
step, signed_lt = scope["step"], scope["signed_lt"]

def bits(value):
    return int.from_bytes(struct.pack("<i", value), "little")

def signed(word):
    return struct.unpack("<i", word.to_bytes(4, "little"))[0]

class LearningExamples(unittest.TestCase):
    def check_pair(self, a, b, lt, result):
        aw,bw = bits(a),bits(b)
        self.assertEqual(a < b, lt)
        self.assertEqual(min(a,b), result)
        self.assertEqual(signed_lt(aw,bw), lt)
        self.assertEqual(min_bits(aw,bw), bits(result))
        word = 0x0B | (3<<7) | (1<<15) | (2<<20)
        registers = [0,aw,bw]+[0]*29
        written, _, trace, _ = step(word,registers,0,False,0,0)
        self.assertEqual(trace[3], aw if lt else bw)
        self.assertEqual(written[3], bits(result))
        cpu = Pipeline({0:word},registers,{})
        self.assertEqual(cpu.run(),5)
        self.assertEqual(cpu.regs[3],bits(result))

    def test_human_report_row_both_orders(self):
        self.assertEqual((bits(-7),bits(-12)),(0xFFFFFFF9,0xFFFFFFF4))
        self.assertEqual((bits(-7)>>31,bits(-12)>>31),(1,1))
        self.check_pair(-7,-12,False,-12)
        self.check_pair(-12,-7,True,-12)

    def test_why_1_signed_values(self):
        self.assertEqual(bits(-5),0xFFFFFFFB)
        self.assertEqual(min(bits(-5),bits(2)),2)
        self.check_pair(-5,2,True,-5)

    def test_why_2_msb_weight(self):
        self.assertEqual(bits(-(1<<31)),0x80000000)
        self.assertEqual(signed(0x80000000),-(1<<31))
        self.assertEqual(0x80000000,1<<31)

    def test_why_3_equal_sign_order(self):
        self.assertEqual((bits(-10),bits(-3)),(0xFFFFFFF6,0xFFFFFFFD))
        self.assertLess(bits(-10),bits(-3))
        self.check_pair(-10,-3,True,-10)
        self.check_pair(-3,-10,False,-10)

    def test_why_4_overflow(self):
        a,b = -(1<<31),1
        self.assertEqual(a-b,-2147483649)
        low = (a-b)&0xFFFFFFFF
        self.assertEqual(low,0x7FFFFFFF)
        self.assertEqual(low>>31,0)
        self.assertEqual((low>>31)^int(a-b < -(1<<31)),1)
        self.check_pair(a,b,True,a)

    def test_why_5_operand_selection(self):
        self.assertEqual(bits(-8),0xFFFFFFF8)
        self.check_pair(-8,3,True,-8)
        self.check_pair(3,-8,False,-8)
        self.check_pair(-8,-8,False,-8)

if __name__ == "__main__":
    unittest.main(verbosity=2)
