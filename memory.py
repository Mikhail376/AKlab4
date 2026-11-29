"""Общая память процессора CISC-32."""

MEMORY_SIZE = 0x10000
WORD_SIZE = 4
WORD_MASK = 0xFFFFFFFF


class MemoryAccessError(ValueError):
    """Ошибка доступа к памяти."""


class Memory:
    def __init__(self, size: int = MEMORY_SIZE) -> None:
        if size <= 0:
            raise ValueError("Размер памяти должен быть положительным")

        self.size = size
        self._data = bytearray(size)

    def _check_range(self, address: int, width: int) -> None:
        if not isinstance(address, int) or not isinstance(width, int):
            raise TypeError("Адрес и размер должны быть целыми числами")

        if address < 0 or width < 0 or address + width > self.size:
            raise MemoryAccessError(
                f"Выход за границы памяти: адрес=0x{address:X}, размер={width}"
            )

    def read_u8(self, address: int) -> int:
        """Читает один байт."""
        self._check_range(address, 1)
        return self._data[address]

    def write_u8(self, address: int, value: int) -> None:
        """Записывает один байт."""
        self._check_range(address, 1)

        if not isinstance(value, int) or not 0 <= value <= 0xFF:
            raise ValueError("Значение должно помещаться в один байт")

        self._data[address] = value

    def read_u32(self, address: int) -> int:
        """Читает 32-битное слово."""
        self._check_range(address, WORD_SIZE)

        if address % WORD_SIZE != 0:
            raise MemoryAccessError(f"Невыровненный адрес чтения: 0x{address:X}")

        return int.from_bytes(
            self._data[address : address + WORD_SIZE], byteorder="little"
        )

    def write_u32(self, address: int, value: int) -> None:
        """Записывает 32-битное слово."""
        self._check_range(address, WORD_SIZE)

        if address % WORD_SIZE != 0:
            raise MemoryAccessError(f"Невыровненный адрес записи: 0x{address:X}")

        if not isinstance(value, int) or not 0 <= value <= WORD_MASK:
            raise ValueError("Значение должно помещаться в 32 бита")

        self._data[address : address + WORD_SIZE] = value.to_bytes(
            WORD_SIZE, byteorder="little"
        )

    def load(self, address: int, data: bytes) -> None:
        """Загружает последовательность байтов."""
        self._check_range(address, len(data))
        self._data[address : address + len(data)] = data

    def dump(self, address: int, length: int) -> bytes:
        """Возвращает участок памяти."""
        self._check_range(address, length)
        return bytes(self._data[address : address + length])
