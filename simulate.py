"""Запуск бинарного образа процессора CISC-32."""

import argparse
import json
import sys
from pathlib import Path

from processor import Processor


def configure_console_encoding() -> None:
    """Настраивает единый UTF-8 для вывода CLI на всех платформах."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def parse_address(value: str) -> int:
    try:
        return int(value, 0)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "Адрес должен быть числом, например 0x100"
        ) from error


def load_input_schedule(
    path: Path | None,
) -> list[tuple[int, int | str | bytes]]:
    """Загружает расписание входных событий из JSON."""
    if path is None:
        return []

    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(
            f"Некорректный JSON во входном файле {path}: {error}"
        ) from error

    if not isinstance(document, dict):
        raise ValueError("Входной JSON должен содержать объект с events")

    events = document.get("events")
    if not isinstance(events, list):
        raise ValueError("Поле events должно быть массивом")

    schedule: list[tuple[int, int | str | bytes]] = []
    previous_cycle = -1

    for index, event in enumerate(events):
        if not isinstance(event, dict):
            raise ValueError(f"Событие {index} должно быть объектом cycle/value")

        cycle = event.get("cycle")
        value = event.get("value")

        if isinstance(cycle, bool) or not isinstance(cycle, int) or cycle < 0:
            raise ValueError(f"Некорректный номер такта у события {index}")

        if cycle < previous_cycle:
            raise ValueError("События должны быть отсортированы по номеру такта")

        if isinstance(value, bool) or not isinstance(value, (int, str)):
            raise ValueError(f"Некорректное значение у события {index}")

        if isinstance(value, int) and not 0 <= value <= 0xFF:
            raise ValueError(f"Значение события {index} должно помещаться в байт")

        if isinstance(value, str) and len(value) != 1:
            raise ValueError(
                f"Событие {index}: строковое значение должно быть одним символом"
            )

        schedule.append((cycle, value))
        previous_cycle = cycle

    return schedule


def run_simulation(
    binary_path: Path,
    input_path: Path | None,
    output_path: Path,
    log_path: Path,
    entry_point: int | None,
    max_cycles: int,
) -> Processor:
    """Выполняет бинарный образ и сохраняет результаты."""
    if max_cycles <= 0:
        raise ValueError("Лимит тактов должен быть положительным")

    binary = binary_path.read_bytes()
    schedule = load_input_schedule(input_path)

    if entry_point is None:
        if len(binary) < 4:
            raise ValueError("Бинарный образ слишком мал для таблицы векторов")
        entry_point = int.from_bytes(binary[:4], byteorder="little")

    cpu = Processor(input_schedule=schedule)
    cpu.load_image(binary, entry_point=entry_point)

    # Программы вроде cat могут работать бесконечно.
    # Лимит тактов завершает такой прогон без потери частичного вывода.
    while not cpu.pipeline.halted and cpu.cycle < max_cycles:
        cpu.tick()

    output_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    output_path.write_bytes(bytes(cpu.ports.output_buffer))

    summary = [
        "SIMULATION SUMMARY",
        f"entry_point=0x{entry_point:04X}",
        f"cycles={cpu.cycle}",
        f"instructions_completed={cpu.pipeline.stats.instructions_completed}",
        f"fetched_words={cpu.pipeline.stats.fetched_words}",
        f"memory_stalls={cpu.pipeline.stats.memory_stalls}",
        f"execution_stalls={cpu.pipeline.stats.execution_stalls}",
        f"data_hazard_stalls={cpu.pipeline.stats.data_hazard_stalls}",
        f"branch_flushes={cpu.pipeline.stats.branch_flushes}",
        f"forwarding_events={cpu.pipeline.stats.forwarding_events}",
        f"interrupts_accepted={cpu.interrupts.accepted_count}",
        f"max_interrupt_depth={cpu.interrupts.max_handler_depth}",
        f"input_overruns={cpu.ports.overrun_count}",
        f"output_bytes={len(cpu.ports.output_buffer)}",
        f"halted={str(cpu.pipeline.halted).lower()}",
        f"stop_reason={'halted' if cpu.pipeline.halted else 'max_cycles'}",
        f"output={cpu.ports.output_text!r}",
    ]
    log_path.write_text(
        "\n".join([*cpu.log, *summary]) + "\n",
        encoding="utf-8",
    )

    return cpu


def main() -> int:
    configure_console_encoding()
    parser = argparse.ArgumentParser(description="Симулятор процессора CISC-32")
    parser.add_argument(
        "binary",
        type=Path,
        help="Бинарный образ памяти размером 64 KiB",
    )
    parser.add_argument(
        "-i",
        "--input",
        type=Path,
        help="JSON-файл с расписанием входных событий",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("build/output.bin"),
        help="Файл для байтов вывода процессора",
    )
    parser.add_argument(
        "-l",
        "--log",
        type=Path,
        default=Path("build/processor.log"),
        help="Файл подробного журнала процессора",
    )
    parser.add_argument(
        "--entry",
        type=parse_address,
        default=None,
        help="Переопределить адрес точки входа (по умолчанию берётся из вектора 0)",
    )
    parser.add_argument(
        "--max-cycles",
        type=int,
        default=100000,
        help="Максимальное количество тактов",
    )

    args = parser.parse_args()

    try:
        cpu = run_simulation(
            binary_path=args.binary,
            input_path=args.input,
            output_path=args.output,
            log_path=args.log,
            entry_point=args.entry,
            max_cycles=args.max_cycles,
        )
    except (OSError, ValueError, RuntimeError, TimeoutError) as error:
        print(f"[ERROR] {error}", file=sys.stderr)
        return 1

    print("[OUTPUT]")
    print(cpu.ports.output_text, end="\n" if cpu.ports.output_text else "")
    print(f"[OK] Тактов: {cpu.cycle}")
    print(f"[OK] Вывод: {args.output}")
    print(f"[OK] Журнал: {args.log}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
