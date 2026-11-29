import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_two_module_build(tmp_path: Path) -> None:
    """Проверяет сборку двух ASM-модулей и релокацию."""
    output = tmp_path / "program.bin"

    command = [
        sys.executable,
        str(ROOT / "build.py"),
        str(ROOT / "src" / "main.asm"),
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

    assert result.returncode == 0, (
        f"Сборка завершилась с ошибкой:\n{result.stdout}\n{result.stderr}"
    )

    # Проверяем выходные файлы
    assert output.is_file()
    assert output.stat().st_size == 0x10000
    assert output.with_suffix(".lst").is_file()
    assert output.with_suffix(".map").is_file()

    object_dir = tmp_path / "objects"
    main_object = object_dir / "1_main.o.json"
    prime_object = object_dir / "2_prime.o.json"

    assert main_object.is_file()
    assert prime_object.is_file()

    # Проверяем внешний символ и релокацию
    main_data = json.loads(main_object.read_text(encoding="utf-8"))

    assert "calculate" in main_data["externals"]

    relocation = next(
        item for item in main_data["relocations"] if item["symbol"] == "calculate"
    )

    assert relocation["kind"] == "ABS32"

    # Читаем таблицу символов
    map_text = output.with_suffix(".map").read_text(encoding="utf-8")

    symbols = {}

    for line in map_text.splitlines():
        parts = line.split(maxsplit=1)

        if len(parts) == 2:
            symbols[parts[1]] = int(parts[0], 16)

    assert "calculate" in symbols

    # Проверяем адрес в машинном коде
    listing = output.with_suffix(".lst").read_text(encoding="utf-8")

    call_line = next(
        line for line in listing.splitlines() if line.strip().endswith("CALL calculate")
    )

    address_text, code_text, _ = [part.strip() for part in call_line.split("-", 2)]

    call_address = int(address_text, 16)
    machine_code = bytes.fromhex(code_text)

    assert len(machine_code) == 8

    binary = output.read_bytes()

    assert binary[call_address : call_address + len(machine_code)] == machine_code

    relocated_address = int.from_bytes(
        binary[call_address + 4 : call_address + 8],
        byteorder="little",
    )

    assert relocated_address == symbols["calculate"]
