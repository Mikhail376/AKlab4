"""Устройство управления процессора CISC-32."""

from dataclasses import dataclass
from enum import IntEnum, StrEnum

from alu import ALUOp
from datapath import AddressMode, Operand
from memory import Memory


class Opcode(IntEnum):
    NOP = 0x00
    HALT = 0x01
    MOV = 0x02
    LEA = 0x03
    LDB = 0x04
    STB = 0x05

    ADD = 0x10
    SUB = 0x11
    MUL = 0x12
    DIV = 0x13
    MOD = 0x14
    INC = 0x15
    DEC = 0x16
    NEG = 0x17
    CMP = 0x18

    AND = 0x20
    OR = 0x21
    XOR = 0x22
    NOT = 0x23
    SHL = 0x24
    SHR = 0x25

    JMP = 0x30
    JZ = 0x31
    JNZ = 0x32
    JN = 0x33
    JC = 0x34
    JV = 0x35

    CALL = 0x38
    RET = 0x39
    PUSH = 0x3A
    POP = 0x3B

    IN = 0x40
    OUT = 0x41
    EI = 0x42
    DI = 0x43
    IRET = 0x44

    POLY = 0x50


class ControlState(StrEnum):
    READY = "READY"
    DECODE = "DECODE"
    ISSUE = "ISSUE"
    EXECUTE = "EXECUTE"
    ADDRESS = "ADDRESS"
    MEMORY_READ = "MEMORY_READ"
    MEMORY_WRITE = "MEMORY_WRITE"
    STACK_READ = "STACK_READ"
    STACK_WRITE = "STACK_WRITE"
    PORT_READ = "PORT_READ"
    PORT_WRITE = "PORT_WRITE"
    POLY_STEP = "POLY_STEP"
    WRITEBACK = "WRITEBACK"
    HALTED = "HALTED"


@dataclass(frozen=True)
class DecodedInstruction:
    opcode: Opcode
    address: int
    first: Operand | None
    second: Operand | None
    auxiliary: int
    size_words: int
    coefficients: tuple[int, ...] = ()
    raw_words: tuple[int, ...] = ()

    @property
    def next_address(self) -> int:
        """Возвращает адрес следующей инструкции."""
        return self.address + self.size_words * 4


@dataclass(frozen=True)
class ControlSignals:
    register_read_a: bool = False
    register_read_b: bool = False
    register_write: bool = False

    alu_enable: bool = False
    alu_operation: ALUOp | None = None
    implicit_operand: int | None = None
    unary_operation: str | None = None

    flags_write: bool = False

    memory_read: bool = False
    memory_write: bool = False
    byte_access: bool = False

    port_read: bool = False
    port_write: bool = False

    effective_address: bool = False
    pc_write: bool = False
    stack_read: bool = False
    stack_write: bool = False

    branch_condition: str | None = None
    control_transfer: bool = False

    interrupt_action: str | None = None
    halt: bool = False


MODE_CODES = {
    0b000: AddressMode.REG,
    0b001: AddressMode.IMM,
    0b010: AddressMode.ABS,
    0b011: AddressMode.IND,
    0b100: AddressMode.BASE_DISP,
    0b101: AddressMode.PORT,
    0b110: AddressMode.SPECIAL,
    0b111: AddressMode.NONE,
}

SPECIAL_REGISTERS = {
    0: "PC",
    1: "SP",
    2: "FLAGS",
}

MEMORY_MODES = {
    AddressMode.ABS,
    AddressMode.IND,
    AddressMode.BASE_DISP,
}

EXTENSION_MODES = {
    AddressMode.IMM,
    AddressMode.ABS,
    AddressMode.BASE_DISP,
    AddressMode.PORT,
}

ALU_OPERATIONS = {
    Opcode.ADD: ALUOp.ADD,
    Opcode.SUB: ALUOp.SUB,
    Opcode.MUL: ALUOp.MUL,
    Opcode.DIV: ALUOp.DIV,
    Opcode.MOD: ALUOp.MOD,
    Opcode.AND: ALUOp.AND,
    Opcode.OR: ALUOp.OR,
    Opcode.XOR: ALUOp.XOR,
    Opcode.NOT: ALUOp.NOT,
    Opcode.SHL: ALUOp.SHL,
    Opcode.SHR: ALUOp.SHR,
    Opcode.CMP: ALUOp.CMP,
}

BRANCH_CONDITIONS = {
    Opcode.JZ: "Z",
    Opcode.JNZ: "NZ",
    Opcode.JN: "N",
    Opcode.JC: "C",
    Opcode.JV: "V",
}

NO_OPERANDS = {
    Opcode.NOP,
    Opcode.HALT,
    Opcode.RET,
    Opcode.EI,
    Opcode.DI,
    Opcode.IRET,
}

ONE_OPERAND = {
    Opcode.INC,
    Opcode.DEC,
    Opcode.NEG,
    Opcode.NOT,
    Opcode.JMP,
    Opcode.JZ,
    Opcode.JNZ,
    Opcode.JN,
    Opcode.JC,
    Opcode.JV,
    Opcode.CALL,
    Opcode.PUSH,
    Opcode.POP,
}

TWO_OPERANDS = {
    Opcode.MOV,
    Opcode.LEA,
    Opcode.LDB,
    Opcode.STB,
    Opcode.ADD,
    Opcode.SUB,
    Opcode.MUL,
    Opcode.DIV,
    Opcode.MOD,
    Opcode.AND,
    Opcode.OR,
    Opcode.XOR,
    Opcode.SHL,
    Opcode.SHR,
    Opcode.CMP,
    Opcode.IN,
    Opcode.OUT,
    Opcode.POLY,
}


def to_signed(value: int) -> int:
    """Преобразует слово в знаковое число."""
    value &= 0xFFFFFFFF

    if value & 0x80000000:
        return value - 0x100000000

    return value


class ControlUnit:
    def __init__(self, memory: Memory) -> None:
        self.memory = memory
        self.state = ControlState.READY

    def _read_extension(
        self,
        address: int,
        index: int,
        raw_words: list[int],
    ) -> tuple[int, int]:
        """Читает дополнительное слово."""
        value = self.memory.read_u32(address + index * 4)
        raw_words.append(value)

        return value, index + 1

    def _decode_operand(
        self,
        mode_code: int,
        register: int,
        address: int,
        index: int,
        raw_words: list[int],
    ) -> tuple[Operand | None, int]:
        """Декодирует один операнд."""
        mode = MODE_CODES[mode_code]

        if mode is AddressMode.NONE:
            return None, index

        if mode is AddressMode.SPECIAL:
            if register not in SPECIAL_REGISTERS:
                raise ValueError("Неизвестный специальный регистр")

            return Operand(
                mode=mode,
                value=SPECIAL_REGISTERS[register],
            ), index

        if mode in EXTENSION_MODES:
            value, index = self._read_extension(
                address,
                index,
                raw_words,
            )

            if mode is AddressMode.BASE_DISP:
                return Operand(
                    mode=mode,
                    register=register,
                    displacement=to_signed(value),
                ), index

            if mode is AddressMode.PORT and value > 0xFF:
                raise ValueError("Адрес порта превышает 8 бит")

            return Operand(mode=mode, value=value), index

        return Operand(
            mode=mode,
            register=register,
        ), index

    @staticmethod
    def _validate_arity(
        opcode: Opcode,
        first: Operand | None,
        second: Operand | None,
    ) -> None:
        """Проверяет количество операндов."""
        if opcode in NO_OPERANDS:
            valid = first is None and second is None

        elif opcode in ONE_OPERAND:
            valid = first is not None and second is None

        elif opcode in TWO_OPERANDS:
            valid = first is not None and second is not None

        else:
            valid = False

        if not valid:
            raise ValueError(f"Неверное количество операндов для {opcode.name}")

    def decode_at(self, address: int) -> DecodedInstruction:
        """Декодирует инструкцию по адресу."""
        if address % 4 != 0:
            raise ValueError("Адрес инструкции должен быть выровнен")

        if self.state is ControlState.HALTED:
            raise RuntimeError("Процессор остановлен")

        self.state = ControlState.DECODE

        header = self.memory.read_u32(address)
        raw_words = [header]

        opcode_code = (header >> 24) & 0xFF
        first_mode = (header >> 21) & 0x07
        first_register = (header >> 18) & 0x07
        second_mode = (header >> 15) & 0x07
        second_register = (header >> 12) & 0x07
        auxiliary = header & 0xFFF

        try:
            opcode = Opcode(opcode_code)
        except ValueError as error:
            raise ValueError(f"Неизвестный OPCODE: 0x{opcode_code:02X}") from error

        index = 1

        first, index = self._decode_operand(
            first_mode,
            first_register,
            address,
            index,
            raw_words,
        )

        second, index = self._decode_operand(
            second_mode,
            second_register,
            address,
            index,
            raw_words,
        )

        self._validate_arity(opcode, first, second)

        coefficients = []

        if opcode is Opcode.POLY:
            degree = auxiliary & 0x0F

            for _ in range(degree + 1):
                value, index = self._read_extension(
                    address,
                    index,
                    raw_words,
                )
                coefficients.append(value)

        instruction = DecodedInstruction(
            opcode=opcode,
            address=address,
            first=first,
            second=second,
            auxiliary=auxiliary,
            size_words=index,
            coefficients=tuple(coefficients),
            raw_words=tuple(raw_words),
        )

        self.state = ControlState.ISSUE

        return instruction

    @staticmethod
    def _is_memory(operand: Operand | None) -> bool:
        return operand is not None and operand.mode in MEMORY_MODES

    @staticmethod
    def _is_register(operand: Operand | None) -> bool:
        return operand is not None and operand.mode in {
            AddressMode.REG,
            AddressMode.SPECIAL,
        }

    def signals_for(
        self,
        instruction: DecodedInstruction,
    ) -> ControlSignals:
        """Формирует сигналы для инструкции."""
        opcode = instruction.opcode
        first = instruction.first
        second = instruction.second

        signals = ControlSignals(
            register_read_a=(
                first is not None
                and first.mode
                in {
                    AddressMode.REG,
                    AddressMode.IND,
                    AddressMode.BASE_DISP,
                }
            ),
            register_read_b=(
                second is not None
                and second.mode
                in {
                    AddressMode.REG,
                    AddressMode.IND,
                    AddressMode.BASE_DISP,
                }
            ),
        )

        if opcode is Opcode.HALT:
            return ControlSignals(halt=True)

        if opcode is Opcode.NOP:
            return signals

        if opcode is Opcode.MOV:
            return ControlSignals(
                register_read_b=self._is_register(second),
                register_write=self._is_register(first),
                memory_read=self._is_memory(second),
                memory_write=self._is_memory(first),
                pc_write=(
                    first is not None
                    and first.mode is AddressMode.SPECIAL
                    and first.value == "PC"
                ),
            )

        if opcode is Opcode.LEA:
            return ControlSignals(
                register_write=self._is_register(first),
                effective_address=True,
            )

        if opcode in {Opcode.LDB, Opcode.STB}:
            return ControlSignals(
                register_read_b=self._is_register(second),
                register_write=(opcode is Opcode.LDB and self._is_register(first)),
                memory_read=opcode is Opcode.LDB,
                memory_write=opcode is Opcode.STB,
                byte_access=True,
            )

        if opcode in ALU_OPERATIONS or opcode in {
            Opcode.INC,
            Opcode.DEC,
            Opcode.NEG,
        }:
            alu_operation = ALU_OPERATIONS.get(opcode)
            implicit_operand = None
            unary_operation = None

            if opcode is Opcode.INC:
                alu_operation = ALUOp.ADD
                implicit_operand = 1

            elif opcode is Opcode.DEC:
                alu_operation = ALUOp.SUB
                implicit_operand = 1

            elif opcode is Opcode.NEG:
                unary_operation = "NEG"

            compare = opcode is Opcode.CMP

            return ControlSignals(
                register_read_a=self._is_register(first),
                register_read_b=self._is_register(second),
                register_write=(not compare and self._is_register(first)),
                alu_enable=True,
                alu_operation=alu_operation,
                implicit_operand=implicit_operand,
                unary_operation=unary_operation,
                flags_write=True,
                memory_read=(self._is_memory(first) or self._is_memory(second)),
                memory_write=(not compare and self._is_memory(first)),
            )

        if opcode in BRANCH_CONDITIONS or opcode is Opcode.JMP:
            return ControlSignals(
                pc_write=True,
                branch_condition=BRANCH_CONDITIONS.get(opcode),
                control_transfer=True,
            )

        if opcode is Opcode.CALL:
            return ControlSignals(
                pc_write=True,
                stack_write=True,
                control_transfer=True,
            )

        if opcode is Opcode.RET:
            return ControlSignals(
                pc_write=True,
                stack_read=True,
                control_transfer=True,
            )

        if opcode is Opcode.PUSH:
            return ControlSignals(
                register_read_a=self._is_register(first),
                stack_write=True,
            )

        if opcode is Opcode.POP:
            return ControlSignals(
                register_write=self._is_register(first),
                stack_read=True,
            )

        if opcode is Opcode.IN:
            return ControlSignals(
                port_read=True,
                register_write=self._is_register(first),
            )

        if opcode is Opcode.OUT:
            return ControlSignals(
                register_read_b=self._is_register(second),
                port_write=True,
            )

        if opcode in {Opcode.EI, Opcode.DI, Opcode.IRET}:
            return ControlSignals(
                stack_read=opcode is Opcode.IRET,
                stack_write=False,
                pc_write=opcode is Opcode.IRET,
                control_transfer=opcode is Opcode.IRET,
                interrupt_action=opcode.name,
            )

        if opcode is Opcode.POLY:
            return ControlSignals(
                register_read_a=True,
                register_read_b=True,
                register_write=True,
                alu_enable=True,
                flags_write=True,
            )

        raise ValueError(f"Нет обработки инструкции {opcode.name}")

    def finish_instruction(self, halted: bool = False) -> None:
        """Завершает обработку инструкции."""
        self.state = ControlState.HALTED if halted else ControlState.READY

    @staticmethod
    def states_for(
        instruction: DecodedInstruction,
    ) -> tuple[ControlState, ...]:
        """Возвращает последовательность микросостояний инструкции."""
        opcode = instruction.opcode
        first = instruction.first
        second = instruction.second

        def is_memory(operand: Operand | None) -> bool:
            return operand is not None and operand.mode in MEMORY_MODES

        if opcode is Opcode.POLY:
            return (ControlState.POLY_STEP,) * len(instruction.coefficients)

        if opcode in {Opcode.MOV, Opcode.LDB}:
            if is_memory(second):
                return (
                    ControlState.ADDRESS,
                    ControlState.MEMORY_READ,
                )
            if is_memory(first):
                return (
                    ControlState.ADDRESS,
                    ControlState.MEMORY_WRITE,
                )
            return (ControlState.EXECUTE,)

        if opcode is Opcode.STB:
            return (
                ControlState.ADDRESS,
                ControlState.MEMORY_WRITE,
            )

        if opcode in ALU_OPERATIONS or opcode in {
            Opcode.INC,
            Opcode.DEC,
            Opcode.NEG,
            Opcode.NOT,
        }:
            if is_memory(second):
                return (
                    ControlState.ADDRESS,
                    ControlState.MEMORY_READ,
                    ControlState.EXECUTE,
                )
            return (ControlState.EXECUTE,)

        if opcode is Opcode.PUSH:
            if is_memory(first):
                return (
                    ControlState.ADDRESS,
                    ControlState.MEMORY_READ,
                    ControlState.STACK_WRITE,
                )
            return (
                ControlState.EXECUTE,
                ControlState.STACK_WRITE,
            )

        if opcode is Opcode.POP or opcode is Opcode.RET:
            return (ControlState.STACK_READ,)

        if opcode is Opcode.CALL:
            return (
                ControlState.EXECUTE,
                ControlState.STACK_WRITE,
            )

        if opcode is Opcode.IN:
            return (ControlState.PORT_READ,)

        if opcode is Opcode.OUT:
            return (ControlState.PORT_WRITE,)

        return (ControlState.EXECUTE,)

    def decode_words(
        self,
        address: int,
        words: tuple[int, ...],
    ) -> DecodedInstruction:
        """Декодирует полученные машинные слова."""
        if not words or address % 4 != 0:
            raise ValueError("Некорректная инструкция")

        self.state = ControlState.DECODE

        header = words[0]

        opcode_code = (header >> 24) & 0xFF
        first_mode = (header >> 21) & 0x07
        first_register = (header >> 18) & 0x07
        second_mode = (header >> 15) & 0x07
        second_register = (header >> 12) & 0x07
        auxiliary = header & 0xFFF

        try:
            opcode = Opcode(opcode_code)
        except ValueError as error:
            raise ValueError(f"Неизвестная команда: 0x{opcode_code:02X}") from error

        index = 1

        def read_extension() -> int:
            nonlocal index

            if index >= len(words):
                raise ValueError("Не хватает дополнительных слов")

            value = words[index]
            index += 1
            return value

        def decode_operand(
            mode_code: int,
            register: int,
        ) -> Operand | None:
            mode = MODE_CODES[mode_code]

            if mode is AddressMode.NONE:
                return None

            if mode is AddressMode.SPECIAL:
                if register not in SPECIAL_REGISTERS:
                    raise ValueError("Неизвестный специальный регистр")

                return Operand(
                    mode=mode,
                    value=SPECIAL_REGISTERS[register],
                )

            if mode in EXTENSION_MODES:
                value = read_extension()

                if mode is AddressMode.BASE_DISP:
                    return Operand(
                        mode=mode,
                        register=register,
                        displacement=to_signed(value),
                    )

                if mode is AddressMode.PORT and value > 0xFF:
                    raise ValueError("Некорректный адрес порта")

                return Operand(mode=mode, value=value)

            return Operand(
                mode=mode,
                register=register,
            )

        if opcode in NO_OPERANDS:
            first = None
            second = None
        else:
            first = decode_operand(first_mode, first_register)
            second = decode_operand(second_mode, second_register)

        self._validate_arity(opcode, first, second)

        self._validate_arity(opcode, first, second)

        coefficients: tuple[int, ...] = ()

        if opcode is Opcode.POLY:
            degree = auxiliary & 0x0F
            coefficients = tuple(read_extension() for _ in range(degree + 1))

        if index != len(words):
            raise ValueError("Лишние слова в инструкции")

        instruction = DecodedInstruction(
            opcode=opcode,
            address=address,
            first=first,
            second=second,
            auxiliary=auxiliary,
            size_words=index,
            coefficients=coefficients,
            raw_words=tuple(words),
        )

        self.state = ControlState.ISSUE
        return instruction
