import subprocess
import sys
from pathlib import Path

import pytest

from processor import Processor

ROOT = Path(__file__).resolve().parents[1]


def build_image(
    source: str,
    output: Path,
    vector: bool = False,
) -> bytes:
    command = [
        sys.executable,
        str(ROOT / "build.py"),
        str(ROOT / "src" / source),
        "-o",
        str(output),
    ]

    if vector:
        command.extend(["--vector", "1=input_handler"])

    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

    assert result.returncode == 0, (
        f"Ошибка сборки {source}:\n{result.stdout}\n{result.stderr}"
    )

    return output.read_bytes()


@pytest.fixture(scope="module")
def demo_images(
    tmp_path_factory: pytest.TempPathFactory,
) -> dict[str, bytes]:
    directory = tmp_path_factory.mktemp("demos")

    return {
        "hello": build_image("hello.asm", directory / "hello.bin"),
        "cat": build_image("cat.asm", directory / "cat.bin", True),
        "hello_user_name": build_image(
            "hello_user_name.asm",
            directory / "hello_user_name.bin",
            True,
        ),
        "sort": build_image("sort.asm", directory / "sort.bin", True),
        "arithmetic64": build_image("arithmetic64.asm", directory / "arithmetic64.bin"),
    }


def test_hello(demo_images: dict[str, bytes]) -> None:
    cpu = Processor()
    cpu.load_image(demo_images["hello"])
    cpu.run(max_cycles=10000)

    assert bytes(cpu.ports.output_buffer) == b"Hello, World!"
    assert cpu.pipeline.halted


def test_cat(demo_images: dict[str, bytes]) -> None:
    data = b"Hello, cat!\n"

    schedule = [(20 + index * 200, byte) for index, byte in enumerate(data)]

    cpu = Processor(input_schedule=schedule)
    cpu.load_image(demo_images["cat"])

    for _ in range(3000):
        cpu.tick()

    assert bytes(cpu.ports.output_buffer) == data
    assert cpu.interrupts.accepted_count == len(data)
    assert cpu.ports.overrun_count == 0


def test_hello_user_name(
    demo_images: dict[str, bytes],
) -> None:
    name = b"Mikhail\n"

    schedule = [(250 + index * 200, byte) for index, byte in enumerate(name)]

    cpu = Processor(input_schedule=schedule)
    cpu.load_image(demo_images["hello_user_name"])
    cpu.run(max_cycles=20000)

    assert bytes(cpu.ports.output_buffer) == (b"What is your name?\nHello, Mikhail!")
    assert cpu.interrupts.accepted_count == len(name)
    assert cpu.ports.overrun_count == 0
    assert cpu.pipeline.halted


def run_sort(
    image: bytes,
    values: list[int],
) -> Processor:
    data = [len(values), *values]
    schedule = [(20 + index * 200, value) for index, value in enumerate(data)]

    cpu = Processor(input_schedule=schedule)
    cpu.load_image(image)
    cpu.run(max_cycles=30000)
    return cpu


def test_sort_reads_length_prefixed_input(
    demo_images: dict[str, bytes],
) -> None:
    cpu = run_sort(demo_images["sort"], [5, 2, 9, 1, 4])

    assert bytes(cpu.ports.output_buffer) == b"1, 2, 4, 5, 9\n"
    assert cpu.interrupts.accepted_count == 6
    assert cpu.ports.overrun_count == 0
    assert cpu.pipeline.halted


def test_sort_handles_unsigned_byte_values(
    demo_images: dict[str, bytes],
) -> None:
    cpu = run_sort(demo_images["sort"], [255, 0, 10, 99])

    assert bytes(cpu.ports.output_buffer) == b"0, 10, 99, 255\n"
    assert cpu.interrupts.accepted_count == 5
    assert cpu.ports.overrun_count == 0
    assert cpu.pipeline.halted


def test_sort_handles_empty_input(
    demo_images: dict[str, bytes],
) -> None:
    cpu = run_sort(demo_images["sort"], [])

    assert bytes(cpu.ports.output_buffer) == b"\n"
    assert cpu.interrupts.accepted_count == 1
    assert cpu.ports.overrun_count == 0
    assert cpu.pipeline.halted


def test_sort_accepts_maximum_length(
    demo_images: dict[str, bytes],
) -> None:
    values = list(range(31, -1, -1))
    cpu = run_sort(demo_images["sort"], values)

    expected = ", ".join(str(value) for value in range(32)) + "\n"
    assert cpu.ports.output_text == expected
    assert cpu.interrupts.accepted_count == 33
    assert cpu.ports.overrun_count == 0
    assert cpu.pipeline.halted


def test_sort_rejects_oversized_length(
    demo_images: dict[str, bytes],
) -> None:
    cpu = Processor(input_schedule=[(20, 33)])
    cpu.load_image(demo_images["sort"])
    cpu.run(max_cycles=30000)

    assert bytes(cpu.ports.output_buffer) == b"-1\n"
    assert cpu.interrupts.accepted_count == 1
    assert cpu.ports.overrun_count == 0
    assert cpu.pipeline.halted


def test_arithmetic64(
    demo_images: dict[str, bytes],
) -> None:
    cpu = Processor()
    cpu.load_image(demo_images["arithmetic64"])
    cpu.run(max_cycles=20000)

    assert bytes(cpu.ports.output_buffer) == b"00000004:00000020\n"
    assert cpu.pipeline.halted
