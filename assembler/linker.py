"""Компоновщик объектных модулей CISC-32."""

import argparse
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

MEMORY_SIZE = 0x10000
WORD_SIZE = 4

SECTION_BASES = {
    ".TEXT": 0x0100,
    ".DATA": 0x4000,
}

SECTION_LIMITS = {
    ".TEXT": 0x4000,
    ".DATA": 0x8000,
}


class LinkerError(ValueError):
    """Ошибка компоновки."""


@dataclass
class LinkedImage:
    data: bytes
    entry_point: int
    symbols: dict[str, int]
    listing: list[str]

    def write_binary(self, path: str | Path) -> None:
        """Сохраняет бинарный образ."""
        Path(path).write_bytes(self.data)

    def write_listing(self, path: str | Path) -> None:
        """Сохраняет отладочный листинг."""
        Path(path).write_text(
            "\n".join(self.listing) + "\n",
            encoding="utf-8",
        )

    def write_map(self, path: str | Path) -> None:
        """Сохраняет таблицу символов."""
        lines = [
            f"{address:04X} {name}"
            for name, address in sorted(
                self.symbols.items(),
                key=lambda item: (item[1], item[0]),
            )
        ]

        Path(path).write_text(
            "\n".join(lines) + "\n",
            encoding="utf-8",
        )


class Linker:
    def __init__(self) -> None:
        self.modules: list[dict] = []

        self.placements: dict[tuple[int, str], int] = {}
        self.section_data: dict[tuple[int, str], bytearray] = {}

        self.local_symbols: dict[tuple[int, str], int] = {}
        self.global_symbols: dict[str, int] = {}
        self.display_symbols: dict[str, int] = {}

    @staticmethod
    def _align(address: int, alignment: int = WORD_SIZE) -> int:
        """Выравнивает адрес."""
        return (address + alignment - 1) // alignment * alignment

    @staticmethod
    def _key(name: str) -> str:
        """Нормализует имя символа."""
        return name.casefold()

    def load_object(self, path: str | Path) -> None:
        """Загружает объектный файл."""
        path = Path(path)

        try:
            module = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise LinkerError(f"Не удалось прочитать {path}") from error

        required = {
            "name",
            "sections",
            "symbols",
            "externals",
            "relocations",
            "listing",
        }

        if not isinstance(module, dict) or not required.issubset(module):
            raise LinkerError(f"Некорректный объектный файл: {path}")

        if not isinstance(module["sections"], dict):
            raise LinkerError("Некорректное описание секций")

        if not isinstance(module["symbols"], dict):
            raise LinkerError("Некорректная таблица символов")

        if not isinstance(module["externals"], list):
            raise LinkerError("Некорректный список внешних символов")

        if not isinstance(module["relocations"], list):
            raise LinkerError("Некорректная таблица релокаций")

        if not isinstance(module["listing"], list):
            raise LinkerError("Некорректный листинг")

        module["source_path"] = str(path)
        self.modules.append(module)

    def _module_sections(self, module: dict) -> set[str]:
        """Определяет используемые секции."""
        result = set(module["sections"])

        for symbol in module["symbols"].values():
            result.add(symbol["section"])

        for relocation in module["relocations"]:
            result.add(relocation["section"])

        unknown = result - SECTION_BASES.keys()

        if unknown:
            raise LinkerError(f"Неизвестные секции: {sorted(unknown)}")

        return result

    def _layout_sections(self) -> None:
        """Размещает секции модулей."""
        cursors = dict(SECTION_BASES)

        for module_index, module in enumerate(self.modules):
            used_sections = self._module_sections(module)

            for name, section_base in SECTION_BASES.items():
                if name not in used_sections:
                    continue

                section = module["sections"].get(name)

                if section is None:
                    data = b""
                else:
                    if int(section["origin"]) != section_base:
                        raise LinkerError(f"Некорректный origin секции {name}")

                    try:
                        data = bytes.fromhex(section["data"])
                    except (KeyError, ValueError) as error:
                        raise LinkerError(
                            f"Некорректные данные секции {name}"
                        ) from error

                base = self._align(cursors[name])
                end = base + len(data)

                if end > SECTION_LIMITS[name]:
                    raise LinkerError(f"Переполнение секции {name}")

                self.placements[(module_index, name)] = base
                self.section_data[(module_index, name)] = bytearray(data)

                cursors[name] = end

    def _collect_symbols(self) -> None:
        """Формирует общую таблицу символов."""
        for module_index, module in enumerate(self.modules):
            for name, symbol in module["symbols"].items():
                section_name = symbol["section"]

                key = (module_index, section_name)

                if key not in self.placements:
                    raise LinkerError(f"Не найдена секция символа {name}")

                try:
                    old_address = int(symbol["address"])
                except (KeyError, TypeError, ValueError) as error:
                    raise LinkerError(f"Некорректный адрес символа {name}") from error

                offset = old_address - SECTION_BASES[section_name]
                section_length = len(self.section_data[key])

                if not 0 <= offset <= section_length:
                    raise LinkerError(f"Адрес символа {name} выходит за секцию")

                address = self.placements[key] + offset
                symbol_key = self._key(name)

                local_key = (module_index, symbol_key)

                if local_key in self.local_symbols:
                    raise LinkerError(f"Повторный локальный символ: {name}")

                self.local_symbols[local_key] = address

                if symbol.get("global", False):
                    if symbol_key in self.global_symbols:
                        raise LinkerError(f"Повторный глобальный символ: {name}")

                    self.global_symbols[symbol_key] = address
                    self.display_symbols[name] = address
                else:
                    qualified_name = f"{module['name']}::{name}"

                    self.display_symbols[qualified_name] = address

        # Добавляем однозначные локальные имена
        names: dict[str, list[int]] = {}

        for (_module_index, name), address in self.local_symbols.items():
            names.setdefault(name, []).append(address)

        for name, addresses in names.items():
            if len(addresses) == 1:
                self.display_symbols.setdefault(
                    name,
                    addresses[0],
                )

    def _resolve_symbol(
        self,
        module_index: int,
        name: str,
    ) -> int:
        """Находит локальный или глобальный символ."""
        key = self._key(name)
        local_key = (module_index, key)

        if local_key in self.local_symbols:
            return self.local_symbols[local_key]

        if key in self.global_symbols:
            return self.global_symbols[key]

        raise LinkerError(f"Не удалось разрешить символ: {name}")

    def _check_externals(self) -> None:
        """Проверяет внешние зависимости."""
        for module in self.modules:
            for name in module["externals"]:
                if self._key(name) not in self.global_symbols:
                    raise LinkerError(f"Не определён внешний символ: {name}")

    def _apply_relocations(self) -> None:
        """Применяет записи релокации."""
        for module_index, module in enumerate(self.modules):
            for relocation in module["relocations"]:
                section_name = relocation["section"]
                key = (module_index, section_name)

                if key not in self.section_data:
                    raise LinkerError(f"Секция релокации отсутствует: {section_name}")

                if relocation.get("kind", "ABS32") != "ABS32":
                    raise LinkerError("Неподдерживаемый тип релокации")

                try:
                    offset = int(relocation["offset"])
                    addend = int(relocation["addend"])
                    name = relocation["symbol"]
                except (KeyError, TypeError, ValueError) as error:
                    raise LinkerError("Некорректная запись релокации") from error

                section = self.section_data[key]

                if offset < 0 or offset + WORD_SIZE > len(section):
                    raise LinkerError("Место релокации выходит за секцию")

                address = self._resolve_symbol(
                    module_index,
                    name,
                )

                value = address + addend

                if not 0 <= value <= 0xFFFFFFFF:
                    raise LinkerError(
                        f"Адрес релокации не помещается в 32 бита: {name}"
                    )

                section[offset : offset + WORD_SIZE] = value.to_bytes(
                    WORD_SIZE,
                    byteorder="little",
                )

    def _resolve_label(self, name: str) -> int:
        """Находит однозначную метку."""
        key = self._key(name)

        if key in self.global_symbols:
            return self.global_symbols[key]

        matches = [
            address
            for (module_index, symbol_name), address in self.local_symbols.items()
            if symbol_name == key
        ]

        if len(matches) != 1:
            raise LinkerError(f"Метка отсутствует или неоднозначна: {name}")

        return matches[0]

    def _build_memory(
        self,
        vectors: dict[int, str] | None = None,
        entry_symbol: str = "_start",
    ) -> tuple[bytes, int]:
        """Формирует единый образ памяти."""
        image = bytearray(MEMORY_SIZE)
        occupied = bytearray(MEMORY_SIZE)

        # Копирование секций
        for key, section in self.section_data.items():
            base = self.placements[key]
            end = base + len(section)

            if any(occupied[base:end]):
                raise LinkerError(f"Пересечение секций по адресу 0x{base:X}")

            image[base:end] = section
            occupied[base:end] = b"\x01" * len(section)

        entry_point = self._resolve_label(entry_symbol)

        if entry_point % WORD_SIZE != 0:
            raise LinkerError("Точка входа не выровнена")

        if not 0x0100 <= entry_point < 0x4000:
            raise LinkerError("Точка входа находится вне .TEXT")

        # Заполнение таблицы векторов
        vector_table = {0: entry_symbol}
        vector_table.update(vectors or {})

        for number, label in vector_table.items():
            if not isinstance(number, int) or not 0 <= number < 64:
                raise LinkerError("Номер вектора должен быть от 0 до 63")

            handler = self._resolve_label(label)

            if not 0x0100 <= handler < 0x4000:
                raise LinkerError(f"Обработчик находится вне .TEXT: {label}")

            address = number * WORD_SIZE

            image[address : address + WORD_SIZE] = handler.to_bytes(
                WORD_SIZE,
                byteorder="little",
            )

        return bytes(image), entry_point

    def _build_listing(self, image: bytes) -> list[str]:
        """Обновляет адреса и машинный код листинга."""
        result = []

        for module_index, module in enumerate(self.modules):
            for line in module["listing"]:
                parts = line.split(" - ", 2)

                if len(parts) != 3:
                    raise LinkerError("Некорректная запись листинга")

                try:
                    old_address = int(parts[0], 16)
                    raw_length = len(bytes.fromhex(parts[1]))
                except ValueError as error:
                    raise LinkerError("Некорректный адрес или HEX-код") from error

                # Определение секции по исходному адресу
                if SECTION_BASES[".TEXT"] <= old_address < SECTION_LIMITS[".TEXT"]:
                    section_name = ".TEXT"
                elif SECTION_BASES[".DATA"] <= old_address < SECTION_LIMITS[".DATA"]:
                    section_name = ".DATA"
                else:
                    raise LinkerError(f"Адрес листинга вне секций: 0x{old_address:X}")

                key = (module_index, section_name)

                if key not in self.placements:
                    raise LinkerError(f"Секция листинга отсутствует: {section_name}")

                offset = old_address - SECTION_BASES[section_name]
                new_address = self.placements[key] + offset

                code = image[new_address : new_address + raw_length]

                result.append(f"{new_address:04X} - {code.hex().upper()} - {parts[2]}")

        return result

    def link(
        self,
        object_paths: Sequence[str | Path],
        vectors: dict[int, str] | None = None,
        entry_symbol: str = "_start",
    ) -> LinkedImage:
        """Объединяет объектные файлы."""
        self.modules = []
        self.placements = {}
        self.section_data = {}
        self.local_symbols = {}
        self.global_symbols = {}
        self.display_symbols = {}

        if not object_paths:
            raise LinkerError("Не переданы объектные файлы")

        for path in object_paths:
            self.load_object(path)

        self._layout_sections()
        self._collect_symbols()
        self._check_externals()
        self._apply_relocations()

        image, entry_point = self._build_memory(
            vectors,
            entry_symbol,
        )

        listing = self._build_listing(image)

        return LinkedImage(
            data=image,
            entry_point=entry_point,
            symbols=dict(self.display_symbols),
            listing=listing,
        )


def main() -> None:
    """Запускает компоновщик из консоли."""
    parser = argparse.ArgumentParser(description="Компоновщик CISC-32")

    parser.add_argument(
        "objects",
        nargs="+",
        help="Объектные файлы",
    )

    parser.add_argument(
        "-o",
        "--output",
        default="program.bin",
        help="Бинарный выходной файл",
    )

    parser.add_argument(
        "--listing",
        default="program.lst",
        help="Файл отладочного листинга",
    )

    parser.add_argument(
        "--map",
        default="program.map",
        help="Таблица символов",
    )

    parser.add_argument(
        "--entry",
        default="_start",
        help="Точка входа",
    )

    parser.add_argument(
        "--vector",
        action="append",
        default=[],
        help="Вектор в формате номер=метка",
    )

    args = parser.parse_args()

    vectors = {}

    for item in args.vector:
        try:
            number, label = item.split("=", 1)
            number = int(number, 0)
        except ValueError:
            parser.error(f"Некорректный вектор: {item}")

        if number == 0:
            parser.error("Вектор 0 зарезервирован для точки входа")

        if not label:
            parser.error("Не указана метка обработчика")

        if number in vectors:
            parser.error(f"Повторный номер вектора: {number}")

        vectors[number] = label

    try:
        linker = Linker()

        result = linker.link(
            args.objects,
            vectors=vectors,
            entry_symbol=args.entry,
        )

        result.write_binary(args.output)
        result.write_listing(args.listing)
        result.write_map(args.map)

    except (OSError, LinkerError, ValueError, KeyError) as error:
        parser.exit(1, f"Ошибка компоновки: {error}\n")

    print(f"Точка входа: 0x{result.entry_point:04X}")
    print(f"Создан бинарный файл: {args.output}")
    print(f"Размер образа: {len(result.data)} байт")
    print(f"Создан листинг: {args.listing}")
    print(f"Создана таблица символов: {args.map}")


if __name__ == "__main__":
    main()
