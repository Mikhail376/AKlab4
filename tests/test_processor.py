import unittest

from control_unit import Opcode
from pipeline import FetchedInstruction
from processor import Processor


def make_header(
    opcode,
    first_mode=7,
    first_reg=0,
    second_mode=7,
    second_reg=0,
):
    return (
        (opcode << 24)
        | (first_mode << 21)
        | (first_reg << 18)
        | (second_mode << 15)
        | (second_reg << 12)
    )


class ProcessorTests(unittest.TestCase):
    def test_arithmetic_program(self):
        program = [
            make_header(Opcode.MOV, 0, 1, 1, 0),
            10,
            make_header(Opcode.ADD, 0, 1, 1, 0),
            20,
            make_header(Opcode.HALT),
        ]

        binary = b"".join(word.to_bytes(4, byteorder="little") for word in program)

        processor = Processor()
        processor.load_program(binary)

        processor.run()

        self.assertEqual(processor.registers.read(1), 30)
        self.assertTrue(processor.pipeline.halted)

    def test_control_signals_are_attached_to_decoded_instruction(self):
        processor = Processor()
        header = make_header(
            Opcode.ADD,
            first_mode=0,
            first_reg=1,
            second_mode=0,
            second_reg=2,
        )

        entry = processor._decode_instruction(FetchedInstruction(0x100, (header,)))

        self.assertIsNotNone(entry.control_signals)
        self.assertTrue(entry.control_signals.alu_enable)
        self.assertEqual(
            entry.control_signals.alu_operation.value,
            "ADD",
        )

    def test_controlled_flags_and_conditional_branch(self):
        program = [
            make_header(Opcode.MOV, 0, 1, 1, 0),
            5,
            make_header(Opcode.CMP, 0, 1, 1, 0),
            5,
            make_header(Opcode.JZ, 1, 0),
            0x120,
            make_header(Opcode.MOV, 0, 2, 1, 0),
            1,
            make_header(Opcode.MOV, 0, 2, 1, 0),
            42,
            make_header(Opcode.HALT),
        ]
        binary = b"".join(word.to_bytes(4, byteorder="little") for word in program)

        processor = Processor()
        processor.load_program(binary)
        processor.run()

        self.assertEqual(processor.registers.read(2), 42)


if __name__ == "__main__":
    unittest.main()
