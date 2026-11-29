"""Интеграционные golden-тесты транслятора и процессора."""

import base64
import gzip
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from golden_utils import select_journal_excerpt

ROOT = Path(__file__).resolve().parents[1]
GOLDEN_DIR = ROOT / "golden"
GOLDEN_FILES = sorted(GOLDEN_DIR.glob("*.yaml"))


def run_command(command: list[str], *, cwd: Path) -> None:
    environment = os.environ.copy()
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["PYTHONUTF8"] = "1"
    result = subprocess.run(
        command,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=environment,
        check=False,
    )
    assert result.returncode == 0, (
        f"Команда завершилась с кодом {result.returncode}:\n"
        f"{' '.join(command)}\n{result.stdout}\n{result.stderr}"
    )


def read_summary(lines: list[str]) -> dict[str, str]:
    start = lines.index("SIMULATION SUMMARY")
    result = {}
    for line in lines[start + 1 :]:
        key, value = line.split("=", 1)
        result[key] = value
    return result


@pytest.mark.parametrize(
    "golden_path",
    GOLDEN_FILES,
    ids=[path.stem for path in GOLDEN_FILES],
)
def test_golden_program(golden_path: Path, tmp_path: Path) -> None:
    document = yaml.safe_load(golden_path.read_text(encoding="utf-8"))

    assert document["schema_version"] == 1
    assert document["name"] == golden_path.stem

    translator = document["configuration"]["translator"]
    simulator = document["configuration"]["simulator"]
    sources = document["algorithm"]["sources"]

    assert sources, "Golden-тест должен содержать исходный алгоритм"
    assert document["input"]["events"] == simulator["input_events"]

    source_dir = tmp_path / "sources"
    source_dir.mkdir()
    source_paths = []

    for source in sources:
        relative_path = Path(source["path"])
        repository_path = ROOT / relative_path
        assert repository_path.is_file(), f"Нет исходного файла {relative_path}"
        assert repository_path.read_text(encoding="utf-8") == source["content"], (
            f"Исходник {relative_path} отличается от сохранённого в golden-тесте. "
            "После намеренного изменения обнови эталон."
        )

        temporary_path = source_dir / relative_path.name
        temporary_path.write_text(source["content"], encoding="utf-8")
        source_paths.append(temporary_path)

    assert len({path.name for path in source_paths}) == len(source_paths), (
        "Имена файлов исходных модулей в одном golden-тесте должны быть уникальны"
    )

    binary_path = tmp_path / "program.bin"
    listing_path = tmp_path / "program.lst"
    map_path = tmp_path / "program.map"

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
        "--entry",
        translator["entry"],
    ]
    for vector in translator["vectors"]:
        build_command.extend(["--vector", vector])
    run_command(build_command, cwd=ROOT)

    machine_code = document["machine_code"]
    assert listing_path.read_text(encoding="utf-8") == machine_code["listing"]
    assert map_path.read_text(encoding="utf-8") == machine_code["symbols"]

    binary = binary_path.read_bytes()
    memory_image = machine_code["memory_image"]
    expected_binary = gzip.decompress(
        base64.b64decode("".join(memory_image["content"].split()))
    )
    assert len(binary) == memory_image["size_bytes"]
    assert hashlib.sha256(binary).hexdigest() == memory_image["sha256"]
    assert binary == expected_binary, "Бинарный образ или данные изменились"

    output_path = tmp_path / "output.bin"
    log_path = tmp_path / "processor.log"
    input_events = simulator["input_events"]
    command = [
        sys.executable,
        str(ROOT / "simulate.py"),
        str(binary_path),
        "--output",
        str(output_path),
        "--log",
        str(log_path),
        "--max-cycles",
        str(simulator["max_cycles"]),
    ]
    if input_events:
        input_path = tmp_path / "input.json"
        input_path.write_text(
            json.dumps({"events": input_events}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        command.extend(["--input", str(input_path)])
    if simulator["entry_point"] is not None:
        command.extend(["--entry", hex(simulator["entry_point"])])
    run_command(command, cwd=ROOT)

    actual_output = output_path.read_bytes()
    assert actual_output.hex() == document["output"]["hex"]
    if document["output"]["utf8"] is not None:
        assert actual_output.decode("utf-8") == document["output"]["utf8"]

    journal_lines = log_path.read_text(encoding="utf-8").splitlines()
    assert read_summary(journal_lines) == document["journal"]["summary"]
    assert select_journal_excerpt(journal_lines) == document["journal"]["excerpt"]

    if "performance" in document:
        performance = document["performance"]
        assert performance["pipeline_cycles"] == int(
            document["journal"]["summary"]["cycles"]
        )
        assert (
            performance["sequential_baseline_cycles"] > performance["pipeline_cycles"]
        )
        assert performance["speedup"] == round(
            performance["sequential_baseline_cycles"] / performance["pipeline_cycles"],
            2,
        )
