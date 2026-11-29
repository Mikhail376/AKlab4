import subprocess
import sys
from pathlib import Path

import pytest

from interrupts import IOPorts, PortAccessError
from processor import Processor

ROOT = Path(__file__).resolve().parents[1]


def test_port_group(tmp_path: Path) -> None:
    """Проверяет ввод, вывод и ошибки портов."""

    output = tmp_path / "port_demo.bin"

    command = [
        sys.executable,
        str(ROOT / "build.py"),
        str(ROOT / "src" / "port_demo.asm"),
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

    image = output.read_bytes()

    # Проверяем разные входные символы
    for symbol in ("A", "z", "0", "\n", "ÿ"):
        cpu = Processor(input_schedule=[(1, symbol)])
        cpu.load_image(image)

        cpu.run(max_cycles=200)

        assert cpu.ports.output_text == symbol + "A", (
            f"Ошибка передачи символа {symbol!r}"
        )

        assert cpu.registers.read(1) == 321
        assert cpu.pipeline.halted
        assert not cpu.ports.input_ready

    # Проверяем ошибки обращения к портам
    ports = IOPorts()

    with pytest.raises(PortAccessError):
        ports.read_port(0x81)

    with pytest.raises(PortAccessError):
        ports.read_port(0x80)

    with pytest.raises(PortAccessError):
        ports.write_port(0x83, 65)

    with pytest.raises(PortAccessError):
        ports.write_port(0x84, -1)

    # Проверяем преобразование в выходной байт
    ports.write_port(0x84, 321)

    assert ports.output_buffer == b"A"
