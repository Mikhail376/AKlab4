import os
import subprocess
import sys
from pathlib import Path

from control_unit import Opcode
from processor import Processor
from registers import FLAG_Z

ROOT = Path(__file__).resolve().parents[1]


def build_interrupt_demo(tmp_path: Path) -> bytes:
    """Собирает демонстрационную программу."""
    output = tmp_path / "interrupt_demo.bin"

    command = [
        sys.executable,
        str(ROOT / "build.py"),
        str(ROOT / "src" / "interrupt_demo.asm"),
        "-o",
        str(output),
        "--vector",
        "1=input_handler",
    ]

    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"

    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )

    assert result.returncode == 0, f"Ошибка сборки:\n{result.stdout}\n{result.stderr}"

    return output.read_bytes()


def run_cpu(
    image: bytes,
    schedule: list[tuple[int, str]],
    cycles: int = 600,
) -> Processor:
    """Загружает программу и выполняет заданное число тактов."""
    cpu = Processor(input_schedule=schedule)
    cpu.load_image(image, entry_point=0x0100)

    for _ in range(cycles):
        cpu.tick()

    return cpu


def check_context(cpu: Processor, expected_interrupts: int) -> None:
    """Проверяет восстановление состояния процессора."""
    assert cpu.registers.read(0) == 123
    assert cpu.registers.flags & FLAG_Z
    assert cpu.registers.interrupt_enabled

    assert cpu.registers.sp == 0x10000
    assert cpu.interrupts.accepted_count == expected_interrupts

    assert cpu.ports.buffered_count == 0
    assert cpu.ports.overrun_count == 0
    assert not cpu.ports.input_overrun

    assert not cpu.pipeline.halted


def test_trap_group(tmp_path: Path) -> None:
    """Проверяет очередь ввода, повторные IRQ и контекст."""

    image = build_interrupt_demo(tmp_path)

    # Сценарий 1: символы приходят последовательно
    cpu = run_cpu(
        image,
        [
            (20, "A"),
            (120, "B"),
            (220, "C"),
        ],
    )

    assert cpu.ports.output_text == "ABC"
    check_context(cpu, expected_interrupts=3)

    # Сценарий 2: несколько символов приходят одновременно
    cpu = run_cpu(
        image,
        [
            (20, "A"),
            (20, "B"),
            (20, "C"),
        ],
    )

    assert cpu.ports.output_text == "A"
    assert cpu.interrupts.accepted_count == 1
    assert cpu.ports.overrun_count == 2
    assert cpu.ports.input_overrun
    assert cpu.registers.sp == 0x10000

    # Сценарий 2: новый символ приходит во время обработчика
    probe = Processor(input_schedule=[(20, "A")])
    probe.load_image(image)

    second_event_cycle = None

    for _ in range(300):
        probe.tick()

        entry = probe.pipeline.ex_mem_stage

        if (
            probe.interrupts.handler_active
            and entry is not None
            and entry.decoded.opcode is Opcode.OUT
        ):
            second_event_cycle = probe.cycle + 1
            break

    assert second_event_cycle is not None

    cpu = run_cpu(
        image,
        [
            (20, "A"),
            (second_event_cycle, "B"),
        ],
    )

    assert cpu.ports.output_text == "AB"
    check_context(cpu, expected_interrupts=2)
    assert cpu.interrupts.max_handler_depth == 2

    iret_count = sum("IRET" in line for line in cpu.log)
    assert iret_count >= 2
