import argparse
import sys
from pathlib import Path

from assembler.assembler import Assembler, AssemblyError
from assembler.linker import Linker, LinkerError


def configure_console_encoding() -> None:
    """Настраивает единый UTF-8 для вывода CLI на всех платформах."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def parse_vectors(values: list[str]) -> dict[int, str]:
    """Разбирает таблицу векторов прерываний."""
    vectors = {}

    for value in values:
        if "=" not in value:
            raise ValueError(
                f"Неверный формат вектора: {value}. Ожидается номер=имя_обработчика"
            )

        number, handler = value.split("=", 1)
        vector_number = int(number, 0)

        if vector_number < 0:
            raise ValueError("Номер вектора не может быть отрицательным")

        if not handler:
            raise ValueError("Не указано имя обработчика")

        vectors[vector_number] = handler

    return vectors


def build(
    sources: list[Path],
    output: Path,
    entry: str,
    vector_args: list[str],
    listing: Path | None = None,
    map_file: Path | None = None,
) -> None:
    """Транслирует исходники и компоновывает объектные файлы."""
    output.parent.mkdir(parents=True, exist_ok=True)

    object_dir = output.parent / "objects"
    object_dir.mkdir(parents=True, exist_ok=True)

    object_paths: list[str | Path] = []

    for index, source in enumerate(sources, start=1):
        if not source.is_file():
            raise FileNotFoundError(f"Исходный файл не найден: {source}")

        print(f"[ASM] {source}")

        source_text = source.read_text(encoding="utf-8")
        module_name = f"{index}_{source.stem}"

        assembler = Assembler(module_name)
        object_module = assembler.assemble(source_text)

        object_path = object_dir / f"{module_name}.o.json"
        object_module.write(object_path)

        object_paths.append(object_path)

        print(f"[OBJ] {object_path}")

    vectors = parse_vectors(vector_args)

    print("[LINK] Компоновка объектных файлов")

    linker = Linker()
    image = linker.link(
        object_paths,
        vectors=vectors,
        entry_symbol=entry,
    )

    image.write_binary(output)

    listing_path = listing or output.with_suffix(".lst")
    map_path = map_file or output.with_suffix(".map")

    listing_path.parent.mkdir(parents=True, exist_ok=True)
    map_path.parent.mkdir(parents=True, exist_ok=True)

    image.write_listing(listing_path)
    image.write_map(map_path)

    print()
    print("[OK] Сборка завершена")
    print(f"Бинарный файл: {output}")
    print(f"Листинг:       {listing_path}")
    print(f"Карта памяти:  {map_path}")
    print(f"Точка входа:   0x{image.entry_point:04X}")


def main() -> int:
    configure_console_encoding()
    parser = argparse.ArgumentParser(
        description="Ассемблирование и компоновка ASM-файлов"
    )

    parser.add_argument(
        "sources",
        nargs="+",
        type=Path,
        help="Исходные ASM-файлы",
    )

    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("build/program.bin"),
        help="Путь к итоговому бинарному файлу",
    )

    parser.add_argument(
        "--entry",
        default="_start",
        help="Имя точки входа",
    )

    parser.add_argument(
        "--vector",
        action="append",
        default=[],
        help="Вектор прерывания в формате номер=обработчик",
    )

    parser.add_argument(
        "--listing",
        type=Path,
        help="Путь к листингу",
    )

    parser.add_argument(
        "--map",
        type=Path,
        help="Путь к карте памяти",
    )

    args = parser.parse_args()

    try:
        build(
            sources=args.sources,
            output=args.output,
            entry=args.entry,
            vector_args=args.vector,
            listing=args.listing,
            map_file=args.map,
        )
    except (
        OSError,
        ValueError,
        AssemblyError,
        LinkerError,
    ) as error:
        print(f"[ERROR] {error}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
