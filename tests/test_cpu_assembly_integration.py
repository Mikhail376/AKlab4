import os
import subprocess
import sys
from pathlib import Path

import pytest

from processor import Processor

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (0, 0xFFFFFFFF),
        (1, 0),
        (2, 1),
        (3, 1),
        (4, 0),
        (17, 1),
        (21, 0),
        (25, 0),
        (29, 1),
    ],
)
def test_assembled_program_execution(
    tmp_path: Path,
    value: int,
    expected: int,
) -> None:
    """Проверяет исполнение программы для разных чисел."""

    # Создаём исходник с заданным числом
    main_source = (ROOT / "src" / "main.asm").read_text(encoding="utf-8")

    assert ".equ VALUE, 17" in main_source

    main_source = main_source.replace(
        ".equ VALUE, 17",
        f".equ VALUE, {value}",
        1,
    )

    source = tmp_path / f"main_{value}.asm"
    source.write_text(main_source, encoding="utf-8")

    output = tmp_path / "program.bin"

    # Собираем программу
    command = [
        sys.executable,
        str(ROOT / "build.py"),
        str(source),
        str(ROOT / "src" / "prime.asm"),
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

    # Загружаем программу в процессор
    image = output.read_bytes()

    cpu = Processor()
    cpu.load_image(image, entry_point=0x0100)

    # Выполняем программу
    cpu.run(max_cycles=5000)

    # Проверяем результат
    assert cpu.registers.read(0) == expected
    assert cpu.pipeline.halted
