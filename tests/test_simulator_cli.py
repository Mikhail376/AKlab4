import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_simulator(command: list[str]) -> subprocess.CompletedProcess[str]:
    """Запускает CLI в детерминированной UTF-8 среде."""
    environment = os.environ.copy()
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["PYTHONUTF8"] = "1"
    return subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=environment,
    )


def build_program(source: str, output: Path) -> None:
    command = [
        sys.executable,
        str(ROOT / "build.py"),
        str(ROOT / "src" / source),
        "-o",
        str(output),
        "--vector",
        "1=input_handler",
    ]
    environment = os.environ.copy()
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["PYTHONUTF8"] = "1"
    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=environment,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_simulator_cli_runs_binary_and_writes_detailed_log(
    tmp_path: Path,
) -> None:
    binary = tmp_path / "hello_user_name.bin"
    input_file = tmp_path / "input.json"
    output_file = tmp_path / "output.bin"
    log_file = tmp_path / "processor.log"

    build_program("hello_user_name.asm", binary)
    input_file.write_text(
        json.dumps(
            {
                "events": [
                    {"cycle": 250, "value": "M"},
                    {"cycle": 450, "value": "i"},
                    {"cycle": 650, "value": "k"},
                    {"cycle": 850, "value": "h"},
                    {"cycle": 1050, "value": "a"},
                    {"cycle": 1250, "value": "i"},
                    {"cycle": 1450, "value": "l"},
                    {"cycle": 1650, "value": "\n"},
                ]
            }
        ),
        encoding="utf-8",
    )

    command = [
        sys.executable,
        str(ROOT / "simulate.py"),
        str(binary),
        "--input",
        str(input_file),
        "--output",
        str(output_file),
        "--log",
        str(log_file),
        "--max-cycles",
        "20000",
    ]
    result = run_simulator(command)

    assert result.returncode == 0, result.stdout + result.stderr
    assert output_file.read_bytes() == b"What is your name?\nHello, Mikhail!"

    log = log_file.read_text(encoding="utf-8")
    assert "CYCLE " in log
    assert "CODE=" in log
    assert "HALT[" in log
    assert "REGISTERS:" in log
    assert "PC=" in log and "SP=" in log and "FLAGS=" in log
    assert "DATAPATH: MAR=" in log and "MDR=" in log
    assert "INTERRUPTS: state=" in log
    assert "IO: INPUT" in log
    assert "IO: IN port=0x80" in log
    assert "IO: OUT port=0x84" in log
    assert "max_interrupt_depth=" in log
    assert "halted=true" in log
    assert "stop_reason=halted" in log


def test_simulator_cli_rejects_invalid_schedule(tmp_path: Path) -> None:
    binary = tmp_path / "invalid.bin"
    binary.write_bytes(bytes(0x10000))
    input_file = tmp_path / "input.json"
    input_file.write_text(
        json.dumps(
            {
                "events": [
                    {"cycle": 20, "value": "A"},
                    {"cycle": 10, "value": "B"},
                ]
            }
        ),
        encoding="utf-8",
    )

    command = [
        sys.executable,
        str(ROOT / "simulate.py"),
        str(binary),
        "--input",
        str(input_file),
        "--output",
        str(tmp_path / "output.bin"),
        "--log",
        str(tmp_path / "processor.log"),
    ]
    result = run_simulator(command)

    assert result.returncode == 1
    assert "должны быть отсортированы" in result.stderr


def test_simulator_cli_stops_non_halting_program_at_cycle_limit(
    tmp_path: Path,
) -> None:
    binary = tmp_path / "cat.bin"
    input_file = tmp_path / "input.json"
    output_file = tmp_path / "output.bin"
    log_file = tmp_path / "processor.log"

    build_program("cat.asm", binary)
    input_file.write_text(
        json.dumps({"events": [{"cycle": 20, "value": "X"}]}),
        encoding="utf-8",
    )

    command = [
        sys.executable,
        str(ROOT / "simulate.py"),
        str(binary),
        "--input",
        str(input_file),
        "--output",
        str(output_file),
        "--log",
        str(log_file),
        "--max-cycles",
        "300",
    ]
    result = run_simulator(command)

    assert result.returncode == 0, result.stdout + result.stderr
    assert output_file.read_bytes() == b"X"

    log = log_file.read_text(encoding="utf-8")
    assert "halted=false" in log
    assert "stop_reason=max_cycles" in log
