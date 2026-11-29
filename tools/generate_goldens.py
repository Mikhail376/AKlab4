"""Создаёт YAML-эталоны из текущих ASM-программ и симулятора."""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
GOLDEN_DIR = ROOT / "golden"
WORK_DIR = ROOT / "build" / "golden_generation"
sys.path.insert(0, str(ROOT))
from golden_utils import select_journal_excerpt  # noqa: E402


class LiteralDumper(yaml.SafeDumper):
    """Сохраняет многострочный текст в читаемом блочном формате."""


def represent_string(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


LiteralDumper.add_representer(str, represent_string)


def byte_events(data: bytes, start: int = 20, step: int = 200) -> list[dict]:
    return [
        {"cycle": start + index * step, "value": value}
        for index, value in enumerate(data)
    ]


def sort_events(values: list[int]) -> list[dict]:
    return byte_events(bytes([len(values), *values]))


def run(command: list[str]) -> None:
    environment = os.environ.copy()
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["PYTHONUTF8"] = "1"
    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=environment,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Команда завершилась с кодом {result.returncode}:\n"
            f"{' '.join(command)}\n{result.stdout}\n{result.stderr}"
        )


def cases() -> list[dict]:
    format_payload = b"%5d\n42\n"
    return [
        {
            "name": "hello",
            "description": "Печать статической Pascal-строки через порт вывода.",
            "sources": ["src/hello.asm"],
            "vectors": [],
            "events": [],
            "max_cycles": 10000,
        },
        {
            "name": "cat",
            "description": "Бесконечное эхо входного потока через обработчик прерывания.",
            "sources": ["src/cat.asm"],
            "vectors": ["1=input_handler"],
            "events": byte_events(b"Golden cat\n"),
            "max_cycles": 2200,
        },
        {
            "name": "hello_user_name",
            "description": "Запрос имени, чтение символов через TRAP и печать приветствия.",
            "sources": ["src/hello_user_name.asm"],
            "vectors": ["1=input_handler"],
            "events": byte_events(b"Alice\n", start=250),
            "max_cycles": 20000,
        },
        {
            "name": "sort",
            "description": "Сортировка массива байтов, загруженного в формате длина + элементы.",
            "sources": ["src/sort.asm"],
            "vectors": ["1=input_handler"],
            "events": sort_events([5, 2, 9, 1, 4]),
            "max_cycles": 30000,
        },
        {
            "name": "arithmetic64",
            "description": "Сложение двух 64-битных чисел на 32-битном процессоре.",
            "sources": ["src/arithmetic64.asm"],
            "vectors": [],
            "events": [],
            "max_cycles": 20000,
        },
        {
            "name": "is_prime",
            "description": "Алгоритм is_prime: ввод 32-битного числа и вызов внешней процедуры calculate.",
            "sources": ["src/is_prime_demo.asm", "src/prime.asm"],
            "vectors": ["1=input_handler"],
            "events": byte_events((29).to_bytes(4, "little")),
            "max_cycles": 50000,
        },
        {
            "name": "format_string",
            "description": "Алгоритм format_string: раздельная компоновка демонстрации и модуля форматирования.",
            "sources": ["src/format_string_demo.asm", "src/format_string.asm"],
            "vectors": ["1=input_handler"],
            "events": byte_events(
                len(format_payload).to_bytes(4, "little") + format_payload
            ),
            "max_cycles": 50000,
        },
        {
            "name": "interrupt_demo",
            "description": "Внешние прерывания, обработчик ввода, вложенное прерывание и возврат контекста.",
            "sources": ["src/interrupt_demo.asm"],
            "vectors": ["1=input_handler"],
            "events": [
                {"cycle": 20, "value": "A"},
                {"cycle": 120, "value": "B"},
                {"cycle": 220, "value": "C"},
            ],
            "max_cycles": 600,
        },
        {
            "name": "port_demo",
            "description": "Инструкции IN/OUT для специальных портов ввода и вывода.",
            "sources": ["src/port_demo.asm"],
            "vectors": [],
            "events": [{"cycle": 1, "value": "P"}],
            "max_cycles": 1000,
        },
        {
            "name": "pstr_demo",
            "description": "Процедуры работы со статическими Pascal-строками в памяти данных.",
            "sources": ["src/pstr_demo.asm"],
            "vectors": [],
            "events": [],
            "max_cycles": 30000,
        },
        {
            "name": "pipeline_demo",
            "description": "Демонстрация конвейера на независимых и зависимых инструкциях.",
            "sources": ["src/pipeline_demo.asm"],
            "vectors": [],
            "events": [],
            "max_cycles": 10000,
        },
        {
            "name": "poly_demo",
            "description": "Вычисление многочлена командой POLY переменной длины и вывод результата.",
            "sources": ["src/poly_demo.asm"],
            "vectors": [],
            "events": [],
            "max_cycles": 1000,
        },
    ]


def main() -> int:
    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    WORK_DIR.mkdir(parents=True, exist_ok=True)

    for case in cases():
        name = case["name"]
        case_dir = WORK_DIR / name
        case_dir.mkdir(parents=True, exist_ok=True)

        binary_path = case_dir / f"{name}.bin"
        listing_path = binary_path.with_suffix(".lst")
        map_path = binary_path.with_suffix(".map")
        output_path = case_dir / "output.bin"
        log_path = case_dir / "processor.log"
        input_path = case_dir / "input.json"

        source_paths = [ROOT / relative for relative in case["sources"]]
        build_command = [
            sys.executable,
            str(ROOT / "build.py"),
            *(str(path) for path in source_paths),
            "-o",
            str(binary_path),
            "--listing",
            str(listing_path),
            "--map",
            str(map_path),
        ]
        for vector in case["vectors"]:
            build_command.extend(["--vector", vector])
        run(build_command)

        if case["events"]:
            input_path.write_text(
                json.dumps({"events": case["events"]}, ensure_ascii=False, indent=2)
                + "\n",
                encoding="utf-8",
            )

        simulation_command = [
            sys.executable,
            str(ROOT / "simulate.py"),
            str(binary_path),
            "--output",
            str(output_path),
            "--log",
            str(log_path),
            "--max-cycles",
            str(case["max_cycles"]),
        ]
        if case["events"]:
            simulation_command.extend(["--input", str(input_path)])
        run(simulation_command)

        binary = binary_path.read_bytes()
        output = output_path.read_bytes()
        log_lines = log_path.read_text(encoding="utf-8").splitlines()
        summary_start = log_lines.index("SIMULATION SUMMARY")
        summary = {}
        for line in log_lines[summary_start + 1 :]:
            key, value = line.split("=", 1)
            summary[key] = value

        try:
            output_text = output.decode("utf-8")
        except UnicodeDecodeError:
            output_text = None

        compressed = gzip.compress(binary, compresslevel=9, mtime=0)
        sources = [
            {
                "path": relative,
                "content": (ROOT / relative).read_text(encoding="utf-8"),
            }
            for relative in case["sources"]
        ]
        input_events_for_config = [dict(event) for event in case["events"]]
        input_events_for_output = [dict(event) for event in case["events"]]

        document = {
            "schema_version": 1,
            "name": name,
            "description": case["description"],
            "algorithm": {"sources": sources},
            "configuration": {
                "translator": {
                    "entry": "_start",
                    "vectors": list(case["vectors"]),
                },
                "simulator": {
                    "entry_point": None,
                    "max_cycles": case["max_cycles"],
                    "input_events": input_events_for_config,
                },
            },
            "machine_code": {
                "format": "CISC-32; 32-bit words; little-endian; address/hex/mnemonic listing",
                "listing": listing_path.read_text(encoding="utf-8"),
                "symbols": map_path.read_text(encoding="utf-8"),
                "memory_image": {
                    "size_bytes": len(binary),
                    "sha256": hashlib.sha256(binary).hexdigest(),
                    "encoding": "gzip+base64",
                    "content": base64.encodebytes(compressed).decode("ascii").strip(),
                },
            },
            "input": {"events": input_events_for_output},
            "output": {
                "hex": output.hex(),
                "utf8": output_text,
            },
            "journal": {
                "summary": summary,
                "excerpt": select_journal_excerpt(log_lines),
            },
        }
        if name == "pipeline_demo":
            instruction_count = int(summary["instructions_completed"])
            machine_words = sum(
                len(line.split(" - ", 2)[1]) // 8
                for line in listing_path.read_text(encoding="utf-8").splitlines()
                if len(line.split(" - ", 2)) == 3
                and not line.split(" - ", 2)[2].startswith(".")
            )
            sequential_cycles = machine_words + 3 * instruction_count
            pipeline_cycles = int(summary["cycles"])
            document["performance"] = {
                "instructions": instruction_count,
                "machine_words": machine_words,
                "sequential_baseline_cycles": sequential_cycles,
                "pipeline_cycles": pipeline_cycles,
                "speedup": round(sequential_cycles / pipeline_cycles, 2),
                "cpi_sequential": round(sequential_cycles / instruction_count, 2),
                "cpi_pipeline": round(pipeline_cycles / instruction_count, 2),
            }

        output_file = GOLDEN_DIR / f"{name}.yaml"
        output_file.write_text(
            yaml.dump(
                document,
                Dumper=LiteralDumper,
                allow_unicode=True,
                sort_keys=False,
                width=110,
            ),
            encoding="utf-8",
        )
        print(
            f"{name}: output={output!r}, "
            f"cycles={summary['cycles']}, "
            f"instructions={summary['instructions_completed']}"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
