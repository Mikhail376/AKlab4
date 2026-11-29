from control_unit import ControlState, Opcode
from processor import Processor


def make_header(
    opcode,
    first_mode=7,
    first_reg=0,
    second_mode=7,
    second_reg=0,
    auxiliary=0,
):
    return (
        (opcode << 24)
        | (first_mode << 21)
        | (first_reg << 18)
        | (second_mode << 15)
        | (second_reg << 12)
        | auxiliary
    )


def make_binary(words):
    return b"".join(word.to_bytes(4, byteorder="little") for word in words)


def run_program(words):
    cpu = Processor()
    cpu.load_program(make_binary(words))
    cpu.run(max_cycles=1000)
    return cpu


def test_memory_load_uses_address_and_memory_phases():
    cpu = Processor()
    cpu.load_program(
        make_binary(
            [
                make_header(Opcode.MOV, 0, 1, 2, 0),
                0x200,
                make_header(Opcode.HALT),
            ]
        )
    )
    cpu.memory.write_u32(0x200, 0x12345678)

    cpu.run(max_cycles=1000)

    assert cpu.registers.read(1) == 0x12345678
    log = "\n".join(cpu.log)
    assert "MOV[ADDRESS]" in log
    assert "MOV[MEMORY_READ]" in log
    assert "MOV[WRITEBACK]" in log


def test_memory_store_uses_address_and_memory_phases():
    cpu = run_program(
        [
            make_header(Opcode.MOV, 0, 1, 1, 0),
            0xAABBCCDD,
            make_header(Opcode.MOV, 2, 0, 0, 1),
            0x300,
            make_header(Opcode.HALT),
        ]
    )

    assert cpu.memory.read_u32(0x300) == 0xAABBCCDD
    assert any("MOV[MEMORY_WRITE]" in line for line in cpu.log)


def test_alu_with_memory_source_uses_separate_read_phase():
    cpu = Processor()
    cpu.load_program(
        make_binary(
            [
                make_header(Opcode.MOV, 0, 1, 1, 0),
                2,
                make_header(Opcode.ADD, 0, 1, 2, 0),
                0x200,
                make_header(Opcode.HALT),
            ]
        )
    )
    cpu.memory.write_u32(0x200, 5)

    cpu.run(max_cycles=1000)

    assert cpu.registers.read(1) == 7
    log = "\n".join(cpu.log)
    assert "ADD[ADDRESS]" in log
    assert "ADD[MEMORY_READ]" in log
    assert "ADD[EXECUTE]" in log


def test_push_and_pop_have_separate_stack_write_and_read():
    initial_sp = 0x10000
    cpu = run_program(
        [
            make_header(Opcode.MOV, 0, 1, 1, 0),
            42,
            make_header(Opcode.PUSH, 0, 1),
            make_header(Opcode.MOV, 0, 1, 1, 0),
            0,
            make_header(Opcode.POP, 0, 2),
            make_header(Opcode.HALT),
        ]
    )

    assert cpu.registers.read(2) == 42
    assert cpu.registers.sp == initial_sp
    log = "\n".join(cpu.log)
    assert "PUSH[STACK_WRITE]" in log
    assert "POP[STACK_READ]" in log


def test_polynomial_executes_one_horner_step_per_cycle():
    cpu = run_program(
        [
            make_header(Opcode.MOV, 0, 2, 1, 0),
            3,
            make_header(Opcode.POLY, 0, 1, 0, 2, 2),
            7,
            5,
            4,
            make_header(Opcode.HALT),
        ]
    )

    assert cpu.registers.read(1) == 58
    assert sum("POLY[POLY_STEP]" in line for line in cpu.log) == 3


def test_call_and_return_use_stack_states():
    cpu = run_program(
        [
            make_header(Opcode.CALL, 2, 0),
            0x110,
            make_header(Opcode.HALT),
            make_header(Opcode.NOP),
            make_header(Opcode.MOV, 0, 2, 1, 0),
            9,
            make_header(Opcode.RET),
        ]
    )

    assert cpu.registers.read(2) == 9
    assert any("CALL[STACK_WRITE]" in line for line in cpu.log)
    assert any("RET[STACK_READ]" in line for line in cpu.log)


def test_halt_state_is_set_only_after_halt_reaches_writeback():
    cpu = Processor()
    cpu.load_program(make_binary([make_header(Opcode.HALT)]))

    for _ in range(10):
        if cpu.pipeline.halted:
            break
        cpu.tick()

    assert cpu.pipeline.halted
    assert cpu.control.state is ControlState.HALTED
