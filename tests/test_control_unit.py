import unittest

from alu import ALUOp
from control_unit import (
    ControlState,
    ControlUnit,
    Opcode,
)
from memory import Memory


def make_header(
    opcode: int,
    first_mode: int = 7,
    first_reg: int = 0,
    second_mode: int = 7,
    second_reg: int = 0,
    auxiliary: int = 0,
) -> int:
    """Формирует заголовок инструкции."""
    return (
        (opcode << 24)
        | (first_mode << 21)
        | (first_reg << 18)
        | (second_mode << 15)
        | (second_reg << 12)
        | auxiliary
    )


class ControlUnitTests(unittest.TestCase):
    def setUp(self):
        self.memory = Memory()
        self.control = ControlUnit(self.memory)

    def test_decode_add_immediate(self):
        self.memory.write_u32(
            0x100,
            make_header(Opcode.ADD, 0, 1, 1, 0),
        )
        self.memory.write_u32(0x104, 10)

        instruction = self.control.decode_at(0x100)

        self.assertEqual(instruction.opcode, Opcode.ADD)
        self.assertEqual(instruction.first.register, 1)
        self.assertEqual(instruction.second.value, 10)
        self.assertEqual(instruction.size_words, 2)
        self.assertEqual(instruction.next_address, 0x108)

    def test_add_signals(self):
        self.memory.write_u32(
            0x100,
            make_header(Opcode.ADD, 0, 1, 0, 2),
        )

        instruction = self.control.decode_at(0x100)
        signals = self.control.signals_for(instruction)

        self.assertTrue(signals.alu_enable)
        self.assertEqual(signals.alu_operation, ALUOp.ADD)
        self.assertTrue(signals.register_write)
        self.assertTrue(signals.flags_write)

    def test_memory_read_signals(self):
        self.memory.write_u32(
            0x100,
            make_header(Opcode.MOV, 0, 1, 2, 0),
        )
        self.memory.write_u32(0x104, 0x200)

        instruction = self.control.decode_at(0x100)
        signals = self.control.signals_for(instruction)

        self.assertTrue(signals.memory_read)
        self.assertTrue(signals.register_write)

    def test_decode_poly(self):
        self.memory.write_u32(
            0x100,
            make_header(Opcode.POLY, 0, 1, 0, 2, 2),
        )

        self.memory.write_u32(0x104, 7)
        self.memory.write_u32(0x108, 5)
        self.memory.write_u32(0x10C, 4)

        instruction = self.control.decode_at(0x100)

        self.assertEqual(
            instruction.coefficients,
            (7, 5, 4),
        )
        self.assertEqual(instruction.size_words, 4)

    def test_halt(self):
        self.memory.write_u32(
            0x100,
            make_header(Opcode.HALT),
        )

        instruction = self.control.decode_at(0x100)
        signals = self.control.signals_for(instruction)

        self.assertTrue(signals.halt)
        self.assertEqual(self.control.state, ControlState.ISSUE)

        self.control.finish_instruction(halted=True)
        self.assertEqual(self.control.state, ControlState.HALTED)

    def test_memory_load_control_sequence(self):
        self.memory.write_u32(
            0x100,
            make_header(Opcode.MOV, 0, 1, 2, 0),
        )
        self.memory.write_u32(0x104, 0x200)

        instruction = self.control.decode_at(0x100)
        states = self.control.states_for(instruction)

        self.assertEqual(
            states,
            (ControlState.ADDRESS, ControlState.MEMORY_READ),
        )

    def test_memory_alu_control_sequence(self):
        self.memory.write_u32(
            0x100,
            make_header(Opcode.ADD, 0, 1, 2, 0),
        )
        self.memory.write_u32(0x104, 0x200)

        instruction = self.control.decode_at(0x100)

        self.assertEqual(
            self.control.states_for(instruction),
            (
                ControlState.ADDRESS,
                ControlState.MEMORY_READ,
                ControlState.EXECUTE,
            ),
        )


if __name__ == "__main__":
    unittest.main()
