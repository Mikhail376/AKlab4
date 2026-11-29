import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


SOURCE = """
.equ RESULT, 2 + 3

.section .TEXT
.org 0x0100

_start:
    MOV R0, #RESULT
    HALT

.section .DATA

message:
    .pstr "OK"

    .align 4

bytes:
    .byte 0x11, 0x22

    .align 4

word_value:
    .word RESULT
"""


def test_assembler_directives(tmp_path: Path) -> None:
    """Проверяет основные директивы ассемблера."""
    source = tmp_path / "directives.asm"
    output = tmp_path / "program.bin"

    source.write_text(SOURCE, encoding="utf-8")

    command = [
        sys.executable,
        str(ROOT / "build.py"),
        str(source),
        "-o",
        str(output),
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

    binary = output.read_bytes()

    # Проверяем размер памяти
    assert len(binary) == 0x10000

    # Проверяем вычисление константы RESULT = 5
    assert binary[0x104:0x108] == (5).to_bytes(4, byteorder="little")

    # Проверяем Pascal-строку
    assert binary[0x4000:0x4003] == b"\x02OK"

    # Проверяем выравнивание и байты
    assert binary[0x4004:0x4006] == b"\x11\x22"

    # Проверяем выравнивание и 32-битное число
    assert binary[0x4008:0x400C] == (5).to_bytes(4, byteorder="little")
