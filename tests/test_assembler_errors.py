import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_build(
    tmp_path: Path,
    source_text: str,
) -> subprocess.CompletedProcess[str]:
    """Запускает сборку тестового ASM-файла."""
    source = tmp_path / "invalid.asm"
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

    return subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )


def test_duplicate_label(tmp_path: Path) -> None:
    """Повторное объявление метки должно вызвать ошибку."""
    source = """
.section .TEXT
.org 0x0100

_start:
    HALT

_start:
    HALT
"""

    result = run_build(tmp_path, source)

    assert result.returncode != 0


def test_invalid_operand_count(tmp_path: Path) -> None:
    """Команда с неправильным количеством операндов."""
    source = """
.section .TEXT
.org 0x0100

_start:
    ADD R0
    HALT
"""

    result = run_build(tmp_path, source)

    assert result.returncode != 0


def test_undefined_external(tmp_path: Path) -> None:
    """Неопределённый внешний символ должен вызвать ошибку."""
    source = """
.section .TEXT
.org 0x0100

.global _start
.extern missing_function

_start:
    CALL missing_function
    HALT
"""

    result = run_build(tmp_path, source)

    assert result.returncode != 0

    error_text = result.stdout + result.stderr
    assert "missing_function" in error_text


def test_section_overflow(tmp_path: Path) -> None:
    """Выход за границы секции .DATA должен вызвать ошибку."""
    source = """
.section .TEXT
.org 0x0100

_start:
    HALT

.section .DATA
.org 0x9000

value:
    .byte 1
"""

    result = run_build(tmp_path, source)

    assert result.returncode != 0
