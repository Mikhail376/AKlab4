"""Конвейер процессора CISC-32."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from control_unit import ControlSignals, ControlState, DecodedInstruction
from memory import Memory
from registers import Registers

WORD_SIZE = 4
EXTENSION_MODES = {1, 2, 4, 5}
POLY_OPCODE = 0x50


class PipelineError(ValueError):
    """Ошибка работы конвейера."""


@dataclass(frozen=True)
class FetchedInstruction:
    address: int
    words: tuple[int, ...]

    @property
    def size_words(self) -> int:
        return len(self.words)

    @property
    def next_address(self) -> int:
        return self.address + self.size_words * WORD_SIZE


@dataclass
class PipelineEntry:
    instruction: FetchedInstruction
    decoded: DecodedInstruction
    control_signals: ControlSignals | None = None
    control_states: tuple[ControlState, ...] = ()
    control_state: ControlState = ControlState.ISSUE
    phase_index: int = 0
    temporary: dict[str, Any] = field(default_factory=dict)
    pending_write: dict[str, Any] = field(default_factory=dict)
    source_registers: frozenset[int] = field(default_factory=frozenset)
    destination_register: int | None = None
    ex_cycles: int = 1
    memory_cycles: int = 0
    remaining_ex_cycles: int = 0
    result: int | None = None
    branch_target: int | None = None
    halted: bool = False

    def __post_init__(self) -> None:
        if not self.control_states:
            self.control_states = (ControlState.EXECUTE,) * self.ex_cycles

        if not self.control_states:
            raise PipelineError("У инструкции нет микросостояний")

        self.ex_cycles = len(self.control_states)

        if not 0 <= self.phase_index < len(self.control_states):
            raise PipelineError("Некорректный индекс микросостояния")

        memory_states = {
            ControlState.MEMORY_READ,
            ControlState.MEMORY_WRITE,
            ControlState.STACK_READ,
            ControlState.STACK_WRITE,
        }
        self.memory_cycles = sum(
            state in memory_states for state in self.control_states
        )

        if (
            self.destination_register is not None
            and not 0 <= self.destination_register < 8
        ):
            raise PipelineError("Некорректный целевой регистр")

        if any(not 0 <= reg < 8 for reg in self.source_registers):
            raise PipelineError("Некорректный исходный регистр")


@dataclass(frozen=True)
class ExecutionResult:
    value: int | None = None
    branch_target: int | None = None
    halt: bool = False
    interrupt_return: bool = False
    complete: bool = True


@dataclass
class PipelineStats:
    cycles: int = 0
    instructions_completed: int = 0
    fetched_words: int = 0
    memory_stalls: int = 0
    execution_stalls: int = 0
    data_hazard_stalls: int = 0
    branch_flushes: int = 0
    flushed_instructions: int = 0
    forwarding_events: int = 0


class InstructionFetcher:
    def __init__(self, memory: Memory, start_pc: int) -> None:
        self.memory = memory
        self.pc = start_pc

        self._start_address: int | None = None
        self._words: list[int] = []
        self._expected_words = 0

    @property
    def busy(self) -> bool:
        return bool(self._words)

    @staticmethod
    def instruction_size(header: int) -> int:
        """Определяет длину инструкции в словах."""
        opcode = (header >> 24) & 0xFF

        first_mode = (header >> 21) & 0x07
        second_mode = (header >> 15) & 0x07

        size = 1

        if first_mode in EXTENSION_MODES:
            size += 1

        if second_mode in EXTENSION_MODES:
            size += 1

        if opcode == POLY_OPCODE:
            size += (header & 0x0F) + 1

        return size

    def tick(self) -> FetchedInstruction | None:
        """Читает одно машинное слово за такт."""
        start_address = self._start_address
        if start_address is None:
            start_address = self.pc
            self._start_address = start_address

        address = start_address + len(self._words) * WORD_SIZE
        word = self.memory.read_u32(address)

        self._words.append(word)

        if len(self._words) == 1:
            self._expected_words = self.instruction_size(word)

        if len(self._words) < self._expected_words:
            return None

        instruction = FetchedInstruction(
            address=start_address,
            words=tuple(self._words),
        )

        self.pc = instruction.next_address
        self._start_address = None
        self._words.clear()
        self._expected_words = 0

        return instruction

    def redirect(self, address: int) -> None:
        """Перенаправляет выборку после перехода."""
        if not 0 <= address < self.memory.size:
            raise PipelineError("Адрес перехода вне памяти")

        if address % WORD_SIZE != 0:
            raise PipelineError("Адрес перехода не выровнен")

        self.pc = address
        self.cancel()

    def cancel(self) -> None:
        """Отменяет незавершённую выборку."""
        self._start_address = None
        self._words.clear()
        self._expected_words = 0


class Pipeline:
    def __init__(
        self,
        memory: Memory,
        registers: Registers,
        decode: Callable[[FetchedInstruction], PipelineEntry],
        execute: Callable[[PipelineEntry, dict[int, int]], ExecutionResult],
        writeback: Callable[[PipelineEntry], None],
    ) -> None:
        self.memory = memory
        self.registers = registers

        self.decode_callback = decode
        self.execute_callback = execute
        self.writeback_callback = writeback

        self.fetcher = InstructionFetcher(
            memory,
            registers.pc,
        )

        self.if_stage: FetchedInstruction | None = None
        self.id_stage: PipelineEntry | None = None
        self.ex_mem_stage: PipelineEntry | None = None
        self.wb_stage: PipelineEntry | None = None

        self.stats = PipelineStats()
        self.halted = False
        self.fetch_stopped = False

    @property
    def empty(self) -> bool:
        """Проверяет состояние конвейера."""
        return (
            self.if_stage is None
            and self.id_stage is None
            and self.ex_mem_stage is None
            and self.wb_stage is None
            and not self.fetcher.busy
        )

    def tick(self) -> None:
        """Выполняет один такт конвейера."""
        if self.halted:
            raise PipelineError("Процессор остановлен")

        self.stats.cycles += 1

        old_if = self.if_stage
        old_id = self.id_stage
        old_ex = self.ex_mem_stage
        old_wb = self.wb_stage

        next_if = old_if
        next_id = old_id
        next_ex = None
        next_wb = None

        # Передача результата из WB
        if old_wb is not None:
            if not old_wb.halted:
                self.writeback_callback(old_wb)

            self.stats.instructions_completed += 1

            if old_wb.halted:
                old_wb.control_state = ControlState.HALTED
                self.halted = True
                self.wb_stage = old_wb
                return

        memory_used = False
        redirected = False
        halt_requested = False

        # Выполнение текущего микросостояния
        if old_ex is not None:
            memory_used = old_ex.control_state in {
                ControlState.MEMORY_READ,
                ControlState.MEMORY_WRITE,
                ControlState.STACK_READ,
                ControlState.STACK_WRITE,
            }

            forwarding = {}

            # Пересылка нужна при чтении исходных значений в первой фазе
            if old_ex.phase_index == 0 and old_wb is not None:
                destination = old_wb.destination_register

                if (
                    destination is not None
                    and destination in old_ex.source_registers
                    and old_wb.result is not None
                ):
                    forwarding[destination] = old_wb.result
                    self.stats.forwarding_events += 1

            result = self.execute_callback(
                old_ex,
                forwarding,
            )

            if result.complete:
                if old_ex.phase_index != len(old_ex.control_states) - 1:
                    raise PipelineError(
                        "Инструкция завершилась до последнего микросостояния"
                    )

                old_ex.result = result.value
                old_ex.branch_target = result.branch_target
                old_ex.halted = result.halt
                old_ex.control_state = ControlState.WRITEBACK

                next_wb = old_ex

                if result.interrupt_return:
                    self.fetcher.cancel()
                    self.fetch_stopped = True

                    next_if = None
                    next_id = None

                    redirected = True

                    self.stats.flushed_instructions += sum(
                        item is not None for item in (old_if, old_id)
                    )

                if result.branch_target is not None:
                    self.fetcher.redirect(result.branch_target)
                    self.registers.pc = result.branch_target

                    next_if = None
                    next_id = None

                    self.stats.branch_flushes += 1

                    redirected = True
                    halt_requested = False

                    self.stats.flushed_instructions += sum(
                        item is not None for item in (old_if, old_id)
                    )

                if result.halt:
                    self.fetcher.cancel()
                    self.fetch_stopped = True
                    halt_requested = True

                    next_if = None
                    next_id = None

                    self.stats.flushed_instructions += sum(
                        item is not None for item in (old_if, old_id)
                    )

            else:
                if old_ex.phase_index >= len(old_ex.control_states) - 1:
                    raise PipelineError(
                        "Инструкция не завершилась в последнем микросостоянии"
                    )

                old_ex.phase_index += 1
                old_ex.control_state = old_ex.control_states[old_ex.phase_index]
                next_ex = old_ex
                self.stats.execution_stalls += 1

        # Передача инструкции в EX/MEM
        if not redirected and not halt_requested:
            if next_ex is None and old_id is not None:
                old_id.phase_index = 0
                old_id.control_state = old_id.control_states[0]
                next_ex = old_id
                next_id = None

            elif next_ex is not None and old_id is not None:
                self.stats.execution_stalls += 1

                # Проверяем зависимость по регистрам
                destination = next_ex.destination_register

                if destination is not None and destination in old_id.source_registers:
                    self.stats.data_hazard_stalls += 1

        # Передача инструкции в ID
        if (
            not redirected
            and not halt_requested
            and next_id is None
            and old_if is not None
        ):
            next_id = self.decode_callback(old_if)

            if not isinstance(next_id, PipelineEntry):
                raise PipelineError("Декодер вернул неверный результат")

            if next_id.instruction != old_if:
                raise PipelineError("Нарушена связь с выбранной инструкцией")

            next_if = None

        # Выборка следующего машинного слова
        if (
            not redirected
            and not halt_requested
            and (not self.fetch_stopped or self.fetcher.busy)
            and next_if is None
        ):
            if memory_used:
                self.stats.memory_stalls += 1

            else:
                fetched = self.fetcher.tick()
                self.stats.fetched_words += 1

                if fetched is not None:
                    next_if = fetched
                    self.registers.pc = self.fetcher.pc

        # Обновление регистров конвейера
        self.if_stage = next_if
        self.id_stage = next_id
        self.ex_mem_stage = next_ex
        self.wb_stage = next_wb
