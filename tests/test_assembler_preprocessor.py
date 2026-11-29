import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("flag", "expected"),
    [
        (1, 7),
        (0, 9),
    ],
)
def test_macro_and_conditional_compilation(
    tmp_path: Path,
    flag: int,
    expected: int,
) -> None:
    """Проверяет макросы и условную компиляцию."""

    source_text = f"""
.equ USE_FIRST, {flag}

.macro load_value reg, value
    MOV $reg, #$value
.endm

.section .TEXT
.org 0x0100

_start:
.if USE_FIRST
    load_value R0, 7
.else
    load_value R0, 9
.endif

HALT
"""

    source = tmp_path / "preprocessor.asm"
    output = tmp_path / "program.bin"

    source.write_text(source_text, encoding="utf-8")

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

    # Проверяем выбранную ветку
    actual = int.from_bytes(
        binary[0x104:0x108],
        byteorder="little",
    )

    assert actual == expected

    # Проверяем, что программа действительно собрана
    assert output.with_suffix(".lst").is_file()
    assert output.with_suffix(".map").is_file()
