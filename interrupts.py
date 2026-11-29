"""Порты и система прерываний CISC-32."""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from memory import Memory
from registers import FLAG_IE, Registers

INPUT_PORT = 0x80
OUTPUT_PORT = 0x84
INPUT_VECTOR = 1

STACK_START = 0xF000
STACK_END = 0x10000
WORD_SIZE = 4


class InterruptError(ValueError):
    """Ошибка обработки прерывания."""


class PortAccessError(ValueError):
    """Ошибка обращения к порту."""


class InterruptState(StrEnum):
    IDLE = "IDLE"
    DRAIN = "DRAIN"
    SAVE_PC = "SAVE_PC"
    SAVE_FLAGS = "SAVE_FLAGS"
    LOAD_VECTOR = "LOAD_VECTOR"
    HANDLER = "HANDLER"
    RESTORE_FLAGS = "RESTORE_FLAGS"
    RESTORE_PC = "RESTORE_PC"


@dataclass(frozen=True)
class InputEvent:
    cycle: int
    value: int | str | bytes


class IOPorts:
    def __init__(
        self,
        schedule: Sequence[InputEvent | tuple[int, int | str | bytes]] | None = None,
    ) -> None:
        self.schedule = [
            event if isinstance(event, InputEvent) else InputEvent(*event)
            for event in (schedule or [])
        ]

        self._validate_schedule()

        self.event_index = 0
        self.last_cycle = -1

        self.input_data = 0
        self.input_ready = False
        self.interrupt_pending = False
        self.input_overrun = False
        self.overrun_count = 0

        self.output_buffer = bytearray()
        self.trace: list[str] = []

    @staticmethod
    def _to_byte(value: int | str | bytes) -> int:
        """Преобразует символ в байт."""
        if isinstance(value, str):
            if len(value) != 1:
                raise PortAccessError("Ожидается один символ")
            value = value.encode("latin-1")[0]

        elif isinstance(value, bytes):
            if len(value) != 1:
                raise PortAccessError("Ожидается один байт")
            value = value[0]

        if not isinstance(value, int) or not 0 <= value <= 0xFF:
            raise PortAccessError("Значение не помещается в байт")

        return value

    def _validate_schedule(self) -> None:
        """Проверяет расписание ввода."""
        previous_cycle = -1

        for event in self.schedule:
            if event.cycle < 0 or event.cycle < previous_cycle:
                raise ValueError("Некорректное расписание ввода")

            self._to_byte(event.value)
            previous_cycle = event.cycle

    @property
    def buffered_count(self) -> int:
        """Проверяет наличие ожидающего символа."""
        return int(self.input_ready)

    def tick(self, cycle: int) -> None:
        """Обрабатывает события текущего такта."""
        if cycle < self.last_cycle:
            raise ValueError("Номер такта не может уменьшаться")

        self.last_cycle = cycle

        while (
            self.event_index < len(self.schedule)
            and self.schedule[self.event_index].cycle <= cycle
        ):
            event = self.schedule[self.event_index]
            self.event_index += 1

            value = self._to_byte(event.value)

            if self.input_ready:
                self.input_overrun = True
                self.overrun_count += 1
                self.trace.append(f"INPUT_OVERRUN cycle={cycle} value=0x{value:02X}")
                continue

            self.input_data = value
            self.input_ready = True
            self.interrupt_pending = True
            self.trace.append(
                f"INPUT cycle={cycle} value=0x{value:02X} char={chr(value)!r}"
            )

    def read_port(self, address: int) -> int:
        """Читает данные из входного порта."""
        if address != INPUT_PORT:
            raise PortAccessError(f"Порт 0x{address:X} не поддерживает чтение")

        if not self.input_ready:
            raise PortAccessError("Входной порт пуст")

        value = self.input_data

        self.input_ready = False
        self.interrupt_pending = False
        self.trace.append(f"IN port=0x{address:02X} value=0x{value:02X}")

        return value

    def write_port(self, address: int, value: int) -> None:
        """Записывает байт в выходной порт."""
        if address != OUTPUT_PORT:
            raise PortAccessError(f"Порт 0x{address:X} не поддерживает запись")

        if not isinstance(value, int) or value < 0:
            raise PortAccessError("Некорректное значение")

        output_value = value & 0xFF
        self.output_buffer.append(output_value)
        self.trace.append(
            f"OUT port=0x{address:02X} value=0x{output_value:02X} "
            f"char={chr(output_value)!r}"
        )

    @property
    def output_text(self) -> str:
        """Возвращает выведенные символы."""
        return self.output_buffer.decode("latin-1")

    def reset(self) -> None:
        """Сбрасывает состояние портов."""
        self.event_index = 0
        self.last_cycle = -1

        self.input_data = 0
        self.input_ready = False
        self.interrupt_pending = False
        self.input_overrun = False
        self.overrun_count = 0

        self.output_buffer.clear()
        self.trace.clear()


class InterruptController:
    def __init__(
        self,
        memory: Memory,
        registers: Registers,
        ports: IOPorts,
        vector_base: int = 0,
    ) -> None:
        self.memory = memory
        self.registers = registers
        self.ports = ports

        self.vector_base = vector_base
        self.state = InterruptState.IDLE

        self.saved_pc = 0
        self.saved_flags = 0
        self.vector_number = INPUT_VECTOR

        self.memory_stalls = 0
        self.accepted_count = 0
        self.handler_depth = 0
        self.max_handler_depth = 0

    @property
    def blocks_fetch(self) -> bool:
        """Проверяет необходимость остановить выборку."""
        return self.state in {
            InterruptState.DRAIN,
            InterruptState.SAVE_PC,
            InterruptState.SAVE_FLAGS,
            InterruptState.LOAD_VECTOR,
            InterruptState.RESTORE_FLAGS,
            InterruptState.RESTORE_PC,
        }

    @property
    def handler_active(self) -> bool:
        """Проверяет выполнение обработчика."""
        return self.state is InterruptState.HANDLER

    def _begin(self) -> None:
        """Начинает обработку прерывания."""
        self.saved_flags = self.registers.flags

        self.registers.set_interrupts(False)

        self.state = InterruptState.DRAIN
        self.accepted_count += 1

    def _push(self, value: int) -> None:
        """Сохраняет слово в стек."""
        new_sp = self.registers.sp - WORD_SIZE

        if new_sp < STACK_START:
            raise InterruptError("Переполнение стека")

        self.memory.write_u32(new_sp, value & 0xFFFFFFFF)
        self.registers.sp = new_sp

    def _pop(self) -> int:
        """Извлекает слово из стека."""
        address = self.registers.sp

        if not STACK_START <= address <= STACK_END - WORD_SIZE:
            raise InterruptError("Некорректное состояние стека")

        value = self.memory.read_u32(address)
        self.registers.sp += WORD_SIZE

        return value

    def tick(
        self,
        cycle: int,
        pipeline_empty: bool = True,
        memory_available: bool = True,
    ) -> None:
        """Выполняет один такт обработки прерываний."""
        self.ports.tick(cycle)

        if self.state in {InterruptState.IDLE, InterruptState.HANDLER}:
            if self.ports.interrupt_pending and self.registers.interrupt_enabled:
                self._begin()
            return

        if self.state is InterruptState.DRAIN:
            if pipeline_empty:
                self.saved_pc = self.registers.pc

                saved_ie = self.saved_flags & FLAG_IE
                current_flags = self.registers.flags & ~FLAG_IE

                self.saved_flags = current_flags | saved_ie

                self.state = InterruptState.SAVE_PC

            return

        if self.state is InterruptState.SAVE_PC:
            if not memory_available:
                self.memory_stalls += 1
                return

            self._push(self.saved_pc)
            self.state = InterruptState.SAVE_FLAGS
            return

        if self.state is InterruptState.SAVE_FLAGS:
            if not memory_available:
                self.memory_stalls += 1
                return

            self._push(self.saved_flags)
            self.state = InterruptState.LOAD_VECTOR
            return

        if self.state is InterruptState.LOAD_VECTOR:
            if not memory_available:
                self.memory_stalls += 1
                return

            vector_address = self.vector_base + self.vector_number * WORD_SIZE

            handler_address = self.memory.read_u32(vector_address)

            if (
                not 0x0100 <= handler_address < self.memory.size
                or handler_address % WORD_SIZE != 0
            ):
                raise InterruptError(
                    f"Некорректный адрес обработчика: 0x{handler_address:X}"
                )

            self.registers.pc = handler_address
            self.handler_depth += 1
            self.max_handler_depth = max(
                self.max_handler_depth,
                self.handler_depth,
            )
            self.state = InterruptState.HANDLER
            return

        if self.state is InterruptState.RESTORE_FLAGS:
            if not pipeline_empty:
                return

            if not memory_available:
                self.memory_stalls += 1
                return

            self.registers.flags = self._pop()
            self.state = InterruptState.RESTORE_PC
            return

        if self.state is InterruptState.RESTORE_PC:
            if not pipeline_empty:
                return

            if not memory_available:
                self.memory_stalls += 1
                return

            return_pc = self._pop()

            if not 0 <= return_pc < self.memory.size or return_pc % WORD_SIZE != 0:
                raise InterruptError("Некорректный адрес возврата")

            self.registers.pc = return_pc

            if self.handler_depth <= 0:
                raise InterruptError("Нарушена глубина обработчиков")

            self.handler_depth -= 1
            self.state = (
                InterruptState.HANDLER
                if self.handler_depth > 0
                else InterruptState.IDLE
            )

    def request_return(self) -> None:
        """Начинает выполнение IRET."""
        if self.state is not InterruptState.HANDLER or self.handler_depth <= 0:
            raise InterruptError("IRET доступна только внутри обработчика")

        self.state = InterruptState.RESTORE_FLAGS
