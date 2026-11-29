import os
import subprocess
import sys
from pathlib import Path

import pytest

from processor import Processor

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("number", "expected"),
    [
        (-1, -1),
        (0, -1),
        (1, 0),
        (2, 1),
        (4, 0),
        (5, 1),
        (17, 1),
        (283, 1),
        (284, 0),
        (293, 1),
    ],
)
def test_is_prime_io(
    tmp_path: Path,
    number: int,
    expected: int,
) -> None:
    """Проверяет is_prime через реальные порты процессора."""

    output = tmp_path / "is_prime.bin"

    command = [
        sys.executable,
        str(ROOT / "build.py"),
        str(ROOT / "src" / "is_prime_demo.asm"),
        str(ROOT / "src" / "prime.asm"),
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

    # Передаём 32-битное число четырьмя байтами
    raw = (number & 0xFFFFFFFF).to_bytes(4, "little")

    schedule = [(20 + index * 200, byte) for index, byte in enumerate(raw)]

    cpu = Processor(input_schedule=schedule)
    cpu.load_image(output.read_bytes())

    cpu.run(max_cycles=20000)

    # Проверяем результат через выходной порт
    assert cpu.ports.output_buffer == bytes([expected & 0xFF])

    # Проверяем обработку всех четырёх байтов
    assert cpu.interrupts.accepted_count == 4
    assert cpu.ports.overrun_count == 0

    # Проверяем восстановление стека и остановку
    assert cpu.registers.sp == 0x10000
    assert cpu.pipeline.halted
