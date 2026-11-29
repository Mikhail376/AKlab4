import os
import subprocess
import sys
from pathlib import Path

import pytest

from processor import Processor

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def format_string_image(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    output = tmp_path_factory.mktemp("format_string") / "format_string.bin"

    command = [
        sys.executable,
        str(ROOT / "build.py"),
        str(ROOT / "src" / "format_string_demo.asm"),
        str(ROOT / "src" / "format_string.asm"),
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


@pytest.mark.parametrize(
    ("source", "expected_status", "expected_output", "expected_remaining"),
    [
        ("Num: %d\n42\n", 0, b"Num: 42", b""),
        ("%5d\n42\n", 0, b"   42", b""),
        ("%-5d\n42\n", 0, b"42   ", b""),
        ("Foo %d bar %d\n232\n43\n", 0, b"Foo 232 bar 43", b""),
        ("Just text\n", 0, b"Just text", b""),
        ("%d\n+42\n", 0, b"42", b""),
        ("%d\n-2147483648\n", 0, b"-2147483648", b""),
        ("%d\n2147483647\n", 0, b"2147483647", b""),
        ("%d\n2147483648\n", -1, b"", b"\n"),
        ("%d\n-2147483649\n", -1, b"", b"\n"),
        ("%d\n12x\n", -1, b"", b"\n"),
        ("%d\n", -1, b"", b""),
        ("%d %d\n42", -1, b"", b"%d %d\n42"),
        ("%q%d\n7\n", -1, b"", b""),
        ("%d\n42\nextra\n", 0, b"42", b"extra\n"),
        ("Just text\n123\n", 0, b"Just text", b"123\n"),
        ("A" * 32 + "\n", 0, b"A" * 32, b""),
        ("A" * 33 + "\n", -1, b"", b"\n"),
    ],
)
def test_format_string_io(
    format_string_image: bytes,
    source: str,
    expected_status: int,
    expected_output: bytes,
    expected_remaining: bytes,
) -> None:
    payload = source.encode("utf-8")
    packet = len(payload).to_bytes(4, "little") + payload

    schedule = [(20 + index * 200, byte) for index, byte in enumerate(packet)]

    cpu = Processor(input_schedule=schedule)
    cpu.load_image(format_string_image)
    cpu.run(max_cycles=50000)

    assert cpu.registers.read(0) == (expected_status & 0xFFFFFFFF)
    assert bytes(cpu.ports.output_buffer) == expected_output

    remaining_ptr = cpu.registers.read(3)
    remaining_length = cpu.registers.read(4)

    remaining = bytes(
        cpu.memory.read_u8(remaining_ptr + index) for index in range(remaining_length)
    )

    assert remaining == expected_remaining
    assert cpu.interrupts.accepted_count == len(packet)
    assert cpu.ports.overrun_count == 0
    assert cpu.registers.sp == 0x10000
    assert cpu.pipeline.halted
