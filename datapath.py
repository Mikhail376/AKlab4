"""Тракт данных процессора CISC-32."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from alu import ALUOp, ALUResult, execute
from memory import WORD_SIZE, Memory
from registers import Registers

STACK_START = 0xF000
STACK_END = 0x10000


class DataPathError(ValueError):
    """Ошибка работы тракта данных."""


class AddressMode(StrEnum):
    REG = "REG"
    IMM = "IMM"
    ABS = "ABS"
    IND = "IND"
    BASE_DISP = "BASE_DISP"
    SPECIAL = "SPECIAL"
    PORT = "PORT"
    NONE = "NONE"


@dataclass(frozen=True)
class Operand:
    mode: AddressMode
    register: int | None = None
    value: int | str | None = None
    displacement: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.mode, AddressMode):
            object.__setattr__(self, "mode", AddressMode(self.mode))


class DataPath:
    def __init__(
        self,
        memory: Memory,
        registers: Registers,
    ) -> None:
        self.memory = memory
        self.registers = registers

        self.mar = 0
        self.mdr = 0

    def _read_memory(self, address: int, width: int) -> int:
        """Читает данные из памяти."""
        self.mar = address

        if width == 1:
            self.mdr = self.memory.read_u8(address)
        elif width == WORD_SIZE:
            self.mdr = self.memory.read_u32(address)
        else:
            raise DataPathError("Неподдерживаемый размер данных")

        return self.mdr

    def _write_memory(
        self,
        address: int,
        value: int,
        width: int,
    ) -> None:
        """Записывает данные в память."""
        self.mar = address

        if width == 1:
            if not 0 <= value <= 0xFF:
                raise DataPathError("Значение не помещается в байт")

            self.mdr = value
            self.memory.write_u8(address, value)

        elif width == WORD_SIZE:
            if not 0 <= value <= 0xFFFFFFFF:
                raise DataPathError("Значение не помещается в слово")

            self.mdr = value
            self.memory.write_u32(address, value)

        else:
            raise DataPathError("Неподдерживаемый размер данных")

    def effective_address(
        self,
        operand: Operand,
        register_values: Mapping[int, int] | None = None,
    ) -> int:
        """Вычисляет эффективный адрес."""
        register_values = register_values or {}
        if operand.mode is AddressMode.ABS:
            if not isinstance(operand.value, int):
                raise DataPathError("Не указан адрес памяти")
            address = operand.value

        elif operand.mode is AddressMode.IND:
            if operand.register is None:
                raise DataPathError("Не указан базовый регистр")
            address = register_values.get(
                operand.register,
                self.registers.read(operand.register),
            )

        elif operand.mode is AddressMode.BASE_DISP:
            if operand.register is None:
                raise DataPathError("Не указан базовый регистр")

            address = (
                register_values.get(
                    operand.register,
                    self.registers.read(operand.register),
                )
                + operand.displacement
            )

        else:
            raise DataPathError(f"Невозможно вычислить адрес для {operand.mode}")

        if not 0 <= address < self.memory.size:
            raise DataPathError(f"Адрес вне памяти: 0x{address:X}")

        return address

    def _read_special(self, name: str) -> int:
        """Читает специальный регистр."""
        registers = {
            "PC": self.registers.pc,
            "SP": self.registers.sp,
            "FLAGS": self.registers.flags,
        }

        if name not in registers:
            raise DataPathError(f"Неизвестный специальный регистр: {name}")

        return registers[name]

    def _write_special(self, name: str, value: int) -> None:
        """Записывает специальный регистр."""
        if not 0 <= value <= 0xFFFFFFFF:
            raise DataPathError("Значение не помещается в 32 бита")

        if name == "PC":
            if value >= self.memory.size or value % WORD_SIZE != 0:
                raise DataPathError("Недопустимый адрес PC")

            self.registers.pc = value

        elif name == "SP":
            if not STACK_START <= value <= STACK_END:
                raise DataPathError("Недопустимый адрес SP")

            if value % WORD_SIZE != 0:
                raise DataPathError("SP должен быть выровнен")

            self.registers.sp = value

        elif name == "FLAGS":
            if value & ~0x1F:
                raise DataPathError("Недопустимое значение FLAGS")

            self.registers.flags = value

        else:
            raise DataPathError(f"Неизвестный специальный регистр: {name}")

    def read_operand(
        self,
        operand: Operand,
        width: int = WORD_SIZE,
        register_values: Mapping[int, int] | None = None,
    ) -> int:
        """Читает значение операнда."""
        register_values = register_values or {}
        if operand.mode is AddressMode.REG:
            if operand.register is None:
                raise DataPathError("Не указан регистр")

            value = register_values.get(
                operand.register,
                self.registers.read(operand.register),
            )

        elif operand.mode is AddressMode.IMM:
            if not isinstance(operand.value, int):
                raise DataPathError("Некорректная константа")

            value = operand.value

        elif operand.mode in (
            AddressMode.ABS,
            AddressMode.IND,
            AddressMode.BASE_DISP,
        ):
            address = self.effective_address(
                operand,
                register_values,
            )
            return self._read_memory(address, width)

        elif operand.mode is AddressMode.SPECIAL:
            if not isinstance(operand.value, str):
                raise DataPathError("Не указан специальный регистр")

            value = self._read_special(operand.value.upper())

        else:
            raise DataPathError(f"Нельзя прочитать операнд режима {operand.mode}")

        return value & (0xFF if width == 1 else 0xFFFFFFFF)

    def write_operand(
        self,
        operand: Operand,
        value: int,
        width: int = WORD_SIZE,
        register_values: Mapping[int, int] | None = None,
    ) -> None:
        """Записывает значение в операнд."""
        register_values = register_values or {}
        if operand.mode is AddressMode.REG:
            if operand.register is None:
                raise DataPathError("Не указан регистр")

            mask = 0xFF if width == 1 else 0xFFFFFFFF
            self.registers.write(
                operand.register,
                value & mask,
            )

        elif operand.mode in (
            AddressMode.ABS,
            AddressMode.IND,
            AddressMode.BASE_DISP,
        ):
            address = self.effective_address(
                operand,
                register_values,
            )
            self._write_memory(address, value, width)

        elif operand.mode is AddressMode.SPECIAL:
            if width != WORD_SIZE:
                raise DataPathError("Специальный регистр требует 32 бита")

            if not isinstance(operand.value, str):
                raise DataPathError("Не указан специальный регистр")

            self._write_special(operand.value.upper(), value)

        else:
            raise DataPathError(f"Нельзя записать данные в {operand.mode}")

    def move(
        self,
        destination: Operand,
        source: Operand,
        width: int = WORD_SIZE,
    ) -> int:
        """Перемещает данные между операндами."""
        value = self.read_operand(source, width)
        self.write_operand(destination, value, width)
        return value

    def calculate_alu(
        self,
        operation: ALUOp,
        destination: Operand,
        source: Operand | None = None,
        register_values: Mapping[int, int] | None = None,
    ) -> ALUResult:
        """Вычисляет результат ALU без фиксации состояния."""
        first = self.read_operand(
            destination,
            register_values=register_values,
        )
        second = (
            self.read_operand(
                source,
                register_values=register_values,
            )
            if source is not None
            else 0
        )
        return execute(operation, first, second)

    def execute_alu(
        self,
        operation: ALUOp,
        destination: Operand,
        source: Operand | None = None,
    ) -> ALUResult:
        """Выполняет операцию ALU и обновляет FLAGS."""
        result = self.calculate_alu(
            operation,
            destination,
            source,
        )

        self.registers.set_alu_flags(
            zero=result.zero,
            negative=result.negative,
            carry=result.carry,
            overflow=result.overflow,
        )

        if operation is not ALUOp.CMP:
            self.write_operand(destination, result.value)

        return result

    def load_effective_address(
        self,
        destination: int,
        source: Operand,
        register_values: Mapping[int, int] | None = None,
    ) -> int:
        """Загружает вычисленный адрес в регистр."""
        address = self.effective_address(
            source,
            register_values,
        )
        self.registers.write(destination, address)
        return address

    def push(self, value: int) -> None:
        """Помещает слово в стек."""
        new_sp = self.registers.sp - WORD_SIZE

        if new_sp < STACK_START:
            raise DataPathError("Переполнение стека")

        self.memory.write_u32(new_sp, value & 0xFFFFFFFF)
        self.mar = new_sp
        self.mdr = value & 0xFFFFFFFF
        self.registers.sp = new_sp

    def pop(self) -> int:
        """Извлекает слово из стека."""
        address = self.registers.sp

        if address >= STACK_END:
            raise DataPathError("Стек пуст")

        if address < STACK_START:
            raise DataPathError("Некорректный адрес стека")

        value = self.memory.read_u32(address)

        self.mar = address
        self.mdr = value
        self.registers.sp += WORD_SIZE

        return value
