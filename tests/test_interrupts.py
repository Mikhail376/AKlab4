import unittest

from interrupts import (
    INPUT_PORT,
    OUTPUT_PORT,
    InterruptController,
    InterruptError,
    InterruptState,
    IOPorts,
)
from memory import Memory
from registers import Registers


class IOPortsTests(unittest.TestCase):
    def test_input(self):
        ports = IOPorts([(1, "A")])

        ports.tick(1)

        self.assertTrue(ports.input_ready)
        self.assertTrue(ports.interrupt_pending)
        self.assertEqual(ports.read_port(INPUT_PORT), 65)
        self.assertFalse(ports.input_ready)
        self.assertFalse(ports.interrupt_pending)

    def test_input_overrun(self):
        ports = IOPorts(
            [
                (1, "A"),
                (2, "B"),
            ]
        )

        ports.tick(1)
        ports.tick(2)

        self.assertTrue(ports.input_overrun)
        self.assertEqual(ports.overrun_count, 1)
        self.assertEqual(ports.input_data, ord("A"))

    def test_output(self):
        ports = IOPorts()

        ports.write_port(OUTPUT_PORT, ord("A"))
        ports.write_port(OUTPUT_PORT, ord("B"))

        self.assertEqual(ports.output_text, "AB")


class InterruptControllerTests(unittest.TestCase):
    def setUp(self):
        self.memory = Memory()
        self.registers = Registers()
        self.ports = IOPorts([(1, "A")])

        self.memory.write_u32(0x0004, 0x0200)

        self.registers.pc = 0x0120
        self.registers.set_interrupts(True)

        self.controller = InterruptController(
            self.memory,
            self.registers,
            self.ports,
        )

    def test_interrupt_entry(self):
        self.controller.tick(1, pipeline_empty=False)

        self.assertEqual(
            self.controller.state,
            InterruptState.DRAIN,
        )

        self.controller.tick(2, pipeline_empty=True)
        self.controller.tick(3)
        self.controller.tick(4)
        self.controller.tick(5)

        self.assertEqual(
            self.controller.state,
            InterruptState.HANDLER,
        )

        self.assertEqual(self.registers.pc, 0x0200)
        self.assertEqual(self.registers.sp, 0xFFF8)
        self.assertFalse(self.registers.interrupt_enabled)

        self.assertEqual(self.memory.read_u32(0xFFFC), 0x0120)
        self.assertEqual(self.memory.read_u32(0xFFF8), 0x10)

    def test_iret(self):
        self.controller.tick(1)
        self.controller.tick(2)
        self.controller.tick(3)
        self.controller.tick(4)
        self.controller.tick(5)

        self.controller.request_return()

        self.controller.tick(6)
        self.controller.tick(7)

        self.assertEqual(
            self.controller.state,
            InterruptState.IDLE,
        )

        self.assertEqual(self.registers.pc, 0x0120)
        self.assertEqual(self.registers.sp, 0x10000)
        self.assertTrue(self.registers.interrupt_enabled)

    def test_delayed_interrupt(self):
        self.ports = IOPorts(
            [
                (1, "A"),
                (6, "B"),
            ]
        )

        self.controller = InterruptController(
            self.memory,
            self.registers,
            self.ports,
        )

        self.controller.tick(1)
        self.controller.tick(2)
        self.controller.tick(3)
        self.controller.tick(4)
        self.controller.tick(5)

        self.ports.read_port(INPUT_PORT)

        self.controller.tick(6)

        self.assertTrue(self.ports.interrupt_pending)

        self.controller.request_return()
        self.controller.tick(7)
        self.controller.tick(8)

        self.controller.tick(9)

        self.assertEqual(
            self.controller.state,
            InterruptState.DRAIN,
        )

    def test_memory_stall(self):
        self.controller.tick(1)
        self.controller.tick(2)

        self.controller.tick(3, memory_available=False)

        self.assertEqual(self.registers.sp, 0x10000)
        self.assertEqual(self.controller.memory_stalls, 1)

    def test_iret_outside_handler(self):
        with self.assertRaises(InterruptError):
            self.controller.request_return()

    def test_nested_interrupts(self):
        self.ports = IOPorts([(1, "A"), (10, "B")])
        self.controller = InterruptController(
            self.memory,
            self.registers,
            self.ports,
        )

        self.controller.tick(1)
        self.controller.tick(2)
        self.controller.tick(3)
        self.controller.tick(4)
        self.controller.tick(5)

        self.assertEqual(self.controller.handler_depth, 1)
        self.assertEqual(self.controller.max_handler_depth, 1)

        self.ports.read_port(INPUT_PORT)
        self.registers.pc = 0x0204
        self.registers.set_interrupts(True)

        self.controller.tick(10)
        self.controller.tick(11, pipeline_empty=True)
        self.controller.tick(12)
        self.controller.tick(13)
        self.controller.tick(14)

        self.assertEqual(self.controller.state, InterruptState.HANDLER)
        self.assertEqual(self.controller.handler_depth, 2)
        self.assertEqual(self.controller.max_handler_depth, 2)
        self.assertEqual(self.registers.sp, 0xFFF0)

        self.controller.request_return()
        self.controller.tick(15)
        self.controller.tick(16)

        self.assertEqual(self.controller.state, InterruptState.HANDLER)
        self.assertEqual(self.controller.handler_depth, 1)
        self.assertEqual(self.registers.pc, 0x0204)
        self.assertEqual(self.registers.sp, 0xFFF8)
        self.assertTrue(self.registers.interrupt_enabled)

        self.controller.request_return()
        self.controller.tick(17)
        self.controller.tick(18)

        self.assertEqual(self.controller.state, InterruptState.IDLE)
        self.assertEqual(self.controller.handler_depth, 0)
        self.assertEqual(self.registers.pc, 0x0120)
        self.assertEqual(self.registers.sp, 0x10000)
        self.assertTrue(self.registers.interrupt_enabled)


if __name__ == "__main__":
    unittest.main()
