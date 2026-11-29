import subprocess
import sys
from pathlib import Path

from processor import Processor

ROOT = Path(__file__).resolve().parents[1]


def read_symbols(map_path: Path) -> dict[str, int]:
    """Читает адреса символов из карты памяти."""
    symbols = {}

    for line in map_path.read_text(encoding="utf-8").splitlines():
        parts = line.split(maxsplit=1)

        if len(parts) != 2:
            continue

        try:
            address = int(parts[0], 16)
        except ValueError:
            continue

        symbols[parts[1]] = address

    return symbols


def test_pstr_group(tmp_path: Path) -> None:
    """Проверяет основные операции с Pascal-строками."""

    output = tmp_path / "pstr_demo.bin"

    command = [
        sys.executable,
        str(ROOT / "build.py"),
        str(ROOT / "src" / "pstr_demo.asm"),
        "-o",
        str(output),
    ]

    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

    assert result.returncode == 0, f"Ошибка сборки:\n{result.stdout}\n{result.stderr}"

    # Загружаем программу
    cpu = Processor()
    cpu.load_image(output.read_bytes(), entry_point=0x0100)

    # Выполняем программу
    cpu.run(max_cycles=5000)

    symbols = read_symbols(output.with_suffix(".map"))

    # Проверяем длину исходной строки
    assert cpu.memory.read_u32(symbols["length_result"]) == 5

    # Проверяем копирование
    copied = cpu.memory.dump(
        symbols["copy_buffer"],
        8,
    )
    assert copied == b"\x06HELLO!\x00"

    # Проверяем сравнение
    assert cpu.memory.read_u32(symbols["equal_result"]) == 1
    assert cpu.memory.read_u32(symbols["different_result"]) == 0

    # Проверяем конкатенацию
    assert cpu.memory.read_u32(symbols["concat_result"]) == 1

    # Проверяем вывод
    assert cpu.ports.output_text == "HELLO!"

    # Проверяем завершение программы и стек
    assert cpu.pipeline.halted
    assert cpu.registers.sp == 0x10000
