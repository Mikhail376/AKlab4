import subprocess
import sys
from pathlib import Path

from processor import Processor

ROOT = Path(__file__).resolve().parents[1]

PROGRAM_INSTRUCTIONS = 33
PROGRAM_WORDS = 65


def test_pipeline_performance(tmp_path: Path) -> None:
    output = tmp_path / "pipeline_demo.bin"

    command = [
        sys.executable,
        str(ROOT / "build.py"),
        str(ROOT / "src" / "pipeline_demo.asm"),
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

    cpu = Processor()
    cpu.load_image(output.read_bytes())
    cpu.run(max_cycles=10000)

    stats = cpu.pipeline.stats

    sequential_cycles = PROGRAM_WORDS + 3 * PROGRAM_INSTRUCTIONS
    pipeline_cycles = stats.cycles
    speedup = sequential_cycles / pipeline_cycles

    assert cpu.registers.read(0) == 25
    assert cpu.registers.read(7) == 32
    assert stats.instructions_completed == PROGRAM_INSTRUCTIONS
    assert stats.data_hazard_stalls == 0
    assert stats.memory_stalls == 0
    assert pipeline_cycles < sequential_cycles

    report = (
        "PIPELINE PERFORMANCE\n"
        "====================\n"
        f"Instructions: {PROGRAM_INSTRUCTIONS}\n"
        f"Machine words: {PROGRAM_WORDS}\n"
        f"Sequential baseline: {sequential_cycles} cycles\n"
        f"Pipeline: {pipeline_cycles} cycles\n"
        f"Speedup: {speedup:.2f}x\n"
        f"CPI sequential: "
        f"{sequential_cycles / PROGRAM_INSTRUCTIONS:.2f}\n"
        f"CPI pipeline: "
        f"{pipeline_cycles / PROGRAM_INSTRUCTIONS:.2f}\n"
        f"Execution stalls: {stats.execution_stalls}\n"
        f"Data hazard stalls: {stats.data_hazard_stalls}\n"
        f"Memory stalls: {stats.memory_stalls}\n"
        f"Forwarding events: {stats.forwarding_events}\n"
        f"Flushed instructions: {stats.flushed_instructions}\n"
    )

    report_path = ROOT / "build" / "pipeline-performance.txt"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report, encoding="utf-8")

    print(report)
