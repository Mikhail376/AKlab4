import unittest

from alu import ALUOp
from datapath import (
    AddressMode,
    DataPath,
    DataPathError,
    Operand,
)
from memory import Memory
from registers import FLAG_Z, Registers


class DataPathTests(unittest.TestCase):
    def setUp(self):
        self.memory = Memory()
        self.registers = Registers()
        self.dp = DataPath(self.memory, self.registers)

    def test_register_move(self):
        self.dp.move(
            Operand(AddressMode.REG, register=1),
            Operand(AddressMode.IMM, value=25),
        )

        self.assertEqual(self.registers.read(1), 25)

    def test_memory_move(self):
        self.dp.move(
            Operand(AddressMode.ABS, value=0x200),
            Operand(AddressMode.IMM, value=100),
        )

        self.assertEqual(self.memory.read_u32(0x200), 100)

    def test_indirect_addressing(self):
        self.registers.write(1, 0x200)
        self.memory.write_u32(0x200, 50)

        value = self.dp.read_operand(Operand(AddressMode.IND, register=1))

        self.assertEqual(value, 50)

    def test_base_displacement(self):
        self.registers.write(1, 0x200)
        self.memory.write_u32(0x204, 75)

        value = self.dp.read_operand(
            Operand(
                AddressMode.BASE_DISP,
                register=1,
                displacement=4,
            )
        )

        self.assertEqual(value, 75)

    def test_add(self):
        self.registers.write(1, 10)

        result = self.dp.execute_alu(
            ALUOp.ADD,
            Operand(AddressMode.REG, register=1),
            Operand(AddressMode.IMM, value=5),
        )

        self.assertEqual(result.value, 15)
        self.assertEqual(self.registers.read(1), 15)

    def test_compare(self):
        self.registers.write(1, 10)

        self.dp.execute_alu(
            ALUOp.CMP,
            Operand(AddressMode.REG, register=1),
            Operand(AddressMode.IMM, value=10),
        )

        self.assertEqual(self.registers.read(1), 10)
        self.assertTrue(self.registers.flags & FLAG_Z)

    def test_byte_write(self):
        self.dp.write_operand(
            Operand(AddressMode.ABS, value=0x200),
            0x41,
            width=1,
        )

        self.assertEqual(self.memory.read_u8(0x200), 0x41)

    def test_lea(self):
        self.registers.write(1, 0x200)

        address = self.dp.load_effective_address(
            2,
            Operand(
                AddressMode.BASE_DISP,
                register=1,
                displacement=4,
            ),
        )

        self.assertEqual(address, 0x204)
        self.assertEqual(self.registers.read(2), 0x204)

    def test_stack(self):
        self.dp.push(123)

        self.assertEqual(self.registers.sp, 0xFFFC)
        self.assertEqual(self.dp.pop(), 123)
        self.assertEqual(self.registers.sp, 0x10000)

    def test_empty_stack(self):
        with self.assertRaises(DataPathError):
            self.dp.pop()

    def test_register_forwarding(self):
        self.registers.write(1, 10)

        value = self.dp.read_operand(
            Operand(AddressMode.REG, register=1),
            register_values={1: 25},
        )

        self.assertEqual(value, 25)
        self.assertEqual(self.registers.read(1), 10)

    def test_forwarded_base_address(self):
        self.registers.write(1, 0x200)
        self.memory.write_u32(0x304, 75)

        value = self.dp.read_operand(
            Operand(
                AddressMode.BASE_DISP,
                register=1,
                displacement=4,
            ),
            register_values={1: 0x300},
        )

        self.assertEqual(value, 75)
        self.assertEqual(self.dp.mar, 0x304)

    def test_calculate_alu_does_not_commit(self):
        self.registers.write(1, 10)
        old_flags = self.registers.flags

        result = self.dp.calculate_alu(
            ALUOp.ADD,
            Operand(AddressMode.REG, register=1),
            Operand(AddressMode.IMM, value=5),
        )

        self.assertEqual(result.value, 15)
        self.assertEqual(self.registers.read(1), 10)
        self.assertEqual(self.registers.flags, old_flags)


if __name__ == "__main__":
    unittest.main()
