import unittest

from memory import Memory
from pipeline import (
    ExecutionResult,
    InstructionFetcher,
    Pipeline,
    PipelineEntry,
)
from registers import Registers


def make_header(opcode, first_mode=7, second_mode=7):
    return (opcode << 24) | (first_mode << 21) | (second_mode << 15)


class PipelineTests(unittest.TestCase):
    def test_variable_length_fetch(self):
        memory = Memory()

        memory.write_u32(
            0x100,
            make_header(0x10, 0, 1),
        )
        memory.write_u32(0x104, 10)

        fetcher = InstructionFetcher(memory, 0x100)

        self.assertIsNone(fetcher.tick())

        instruction = fetcher.tick()

        self.assertEqual(instruction.size_words, 2)
        self.assertEqual(instruction.next_address, 0x108)

    def test_single_word_fetch(self):
        memory = Memory()

        memory.write_u32(0x100, make_header(0x00))

        fetcher = InstructionFetcher(memory, 0x100)
        instruction = fetcher.tick()

        self.assertEqual(instruction.size_words, 1)
        self.assertEqual(instruction.address, 0x100)

    def test_forwarding(self):
        memory = Memory()
        registers = Registers()

        # Две операции и HALT
        memory.write_u32(0x100, make_header(0x10))
        memory.write_u32(0x104, make_header(0x11))
        memory.write_u32(0x108, make_header(0x01))

        committed = []

        def decode(fetched):
            opcode = fetched.words[0] >> 24

            if opcode == 0x10:
                return PipelineEntry(
                    instruction=fetched,
                    decoded="first",
                    destination_register=1,
                )

            if opcode == 0x11:
                return PipelineEntry(
                    instruction=fetched,
                    decoded="second",
                    source_registers=frozenset({1}),
                    destination_register=2,
                )

            if opcode == 0x01:
                return PipelineEntry(
                    instruction=fetched,
                    decoded="halt",
                )

            return PipelineEntry(
                instruction=fetched,
                decoded="nop",
            )

        def execute(entry, forwarding):
            if entry.decoded == "first":
                return ExecutionResult(value=10)

            if entry.decoded == "second":
                value = forwarding.get(1, 0)
                return ExecutionResult(value=value + 5)

            if entry.decoded == "halt":
                return ExecutionResult(halt=True)

            return ExecutionResult()

        def writeback(entry):
            committed.append(entry.result)

        pipeline = Pipeline(
            memory,
            registers,
            decode,
            execute,
            writeback,
        )

        for _ in range(20):
            if pipeline.halted:
                break

            pipeline.tick()

        self.assertTrue(pipeline.halted)
        self.assertEqual(committed, [10, 15])
        self.assertEqual(pipeline.stats.forwarding_events, 1)


if __name__ == "__main__":
    unittest.main()
