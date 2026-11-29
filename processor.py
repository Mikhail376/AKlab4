"""Модель процессора CISC-32."""

from collections.abc import Sequence

from alu import ALUOp
from control_unit import ControlState, ControlUnit, Opcode
from datapath import AddressMode, DataPath, Operand
from interrupts import InputEvent, InterruptController, InterruptState, IOPorts
from memory import Memory
from pipeline import (
    ExecutionResult,
    FetchedInstruction,
    Pipeline,
    PipelineEntry,
)
from registers import (
    FLAG_C,
    FLAG_N,
    FLAG_V,
    FLAG_Z,
    Registers,
)

MEMORY_MODES = {
    AddressMode.ABS,
    AddressMode.IND,
    AddressMode.BASE_DISP,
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
    Opcode.SHL: ALUOp.SHL,
    Opcode.SHR: ALUOp.SHR,
    Opcode.CMP: ALUOp.CMP,
}

WRITE_OPERATIONS = {
    Opcode.MOV,
    Opcode.LEA,
    Opcode.LDB,
    Opcode.ADD,
    Opcode.SUB,
    Opcode.MUL,
    Opcode.DIV,
    Opcode.MOD,
    Opcode.INC,
    Opcode.DEC,
    Opcode.NEG,
    Opcode.AND,
    Opcode.OR,
    Opcode.XOR,
    Opcode.NOT,
    Opcode.SHL,
    Opcode.SHR,
    Opcode.POP,
    Opcode.IN,
    Opcode.POLY,
}


class Processor:
    def __init__(
        self,
        input_schedule: Sequence[InputEvent | tuple[int, int | str | bytes]]
        | None = None,
    ) -> None:
        self.memory = Memory()
        self.registers = Registers()

        self.datapath = DataPath(
            self.memory,
            self.registers,
        )

        self.control = ControlUnit(self.memory)
        self.ports = IOPorts(input_schedule)

        self.interrupts = InterruptController(
            memory=self.memory,
            registers=self.registers,
            ports=self.ports,
        )

        self.cycle = 0
        self.log: list[str] = []
        self._io_trace_index = 0

        self.pipeline = Pipeline(
            memory=self.memory,
            registers=self.registers,
            decode=self._decode_instruction,
            execute=self._execute_instruction,
            writeback=self._writeback,
        )

    def load_program(
        self,
        binary: bytes,
        address: int = 0x0100,
        vectors: dict[int, int] | None = None,
    ) -> None:
        """Загружает программу и векторы."""
        if address % 4 != 0:
            raise ValueError("Адрес программы должен быть выровнен")

        if address < 0x0100:
            raise ValueError("Программа пересекается с таблицей векторов")

        self.memory.load(address, binary)

        for number, handler in (vectors or {}).items():
            if not 0 <= number < 64:
                raise ValueError("Некорректный номер вектора")

            self.memory.write_u32(number * 4, handler)

        self.registers.pc = address
        self.pipeline.fetcher.redirect(address)

    def load_image(
        self,
        image: bytes,
        entry_point: int = 0x0100,
    ) -> None:
        """Загружает полный образ памяти."""
        if len(image) != self.memory.size:
            raise ValueError("Размер образа должен совпадать с размером памяти")

        if not 0x0100 <= entry_point < self.memory.size:
            raise ValueError("Недопустимая точка входа")

        if entry_point % 4 != 0:
            raise ValueError("Точка входа должна быть выровнена")

        self.memory.load(0, image)

        self.registers.pc = entry_point
        self.pipeline.fetcher.redirect(entry_point)

    @staticmethod
    def _add_source(
        sources: set[int],
        operand: Operand | None,
    ) -> None:
        """Добавляет регистр-источник."""
        if operand is None:
            return

        if (
            operand.mode
            in {
                AddressMode.REG,
                AddressMode.IND,
                AddressMode.BASE_DISP,
            }
            and operand.register is not None
        ):
            sources.add(operand.register)

    def _decode_instruction(
        self,
        fetched: FetchedInstruction,
    ) -> PipelineEntry:
        """Декодирует инструкцию и готовит её к выполнению."""
        instruction = self.control.decode_words(
            fetched.address,
            fetched.words,
        )

        opcode = instruction.opcode
        first = instruction.first
        second = instruction.second
        control_signals = self.control.signals_for(instruction)

        sources: set[int] = set()

        if opcode in {Opcode.MOV, Opcode.LEA, Opcode.LDB}:
            self._add_source(sources, second)
            if first is not None and first.mode in MEMORY_MODES:
                self._add_source(sources, first)

        elif (
            opcode is Opcode.STB
            or opcode in ALU_OPERATIONS
            or opcode
            in {
                Opcode.CMP,
                Opcode.INC,
                Opcode.DEC,
                Opcode.NEG,
                Opcode.NOT,
            }
        ):
            self._add_source(sources, first)
            self._add_source(sources, second)

        elif opcode is Opcode.POLY:
            self._add_source(sources, second)

        elif opcode in {
            Opcode.JMP,
            Opcode.JZ,
            Opcode.JNZ,
            Opcode.JN,
            Opcode.JC,
            Opcode.JV,
            Opcode.CALL,
            Opcode.PUSH,
        }:
            self._add_source(sources, first)

        elif opcode is Opcode.OUT:
            self._add_source(sources, second)

        destination = None

        if (
            opcode in WRITE_OPERATIONS
            and first is not None
            and first.mode is AddressMode.REG
        ):
            destination = first.register

        memory_operands = sum(
            operand is not None and operand.mode in MEMORY_MODES
            for operand in (first, second)
        )

        if memory_operands > 1:
            raise NotImplementedError("Два операнда из памяти пока не поддерживаются")

        control_states = self.control.states_for(instruction)
        self.control.finish_instruction()

        return PipelineEntry(
            instruction=fetched,
            decoded=instruction,
            control_signals=control_signals,
            control_states=control_states,
            source_registers=frozenset(sources),
            destination_register=destination,
        )

    def _effective_address(
        self,
        operand: Operand,
        forwarding: dict[int, int],
    ) -> int:
        """Вычисляет адрес через тракт данных."""
        return self.datapath.effective_address(
            operand,
            register_values=forwarding,
        )

    def _read_operand(
        self,
        operand: Operand,
        forwarding: dict[int, int],
        width: int = 4,
    ) -> int:
        """Читает операнд через тракт данных."""
        return self.datapath.read_operand(
            operand,
            width=width,
            register_values=forwarding,
        )

    def _stage_write(
        self,
        entry: PipelineEntry,
        destination: Operand,
        value: int,
        forwarding: dict[int, int] | None = None,
    ) -> None:
        """Готовит запись на стадии WB."""
        pending = entry.pending_write

        if destination.mode is AddressMode.REG:
            pending.update(
                {
                    "kind": "register",
                    "index": destination.register,
                    "value": value,
                }
            )
            entry.pending_write = pending

        elif destination.mode is AddressMode.SPECIAL:
            if destination.value == "PC":
                raise ValueError("Для PC используйте переход")

            pending.update(
                {
                    "kind": "special",
                    "name": destination.value,
                    "value": value,
                }
            )
            entry.pending_write = pending

        elif destination.mode in MEMORY_MODES:
            self.datapath.write_operand(
                destination,
                value,
                register_values=forwarding,
            )

        else:
            raise ValueError("Недопустимый операнд назначения")

    def _branch_target(
        self,
        operand: Operand,
        forwarding: dict[int, int],
    ) -> int:
        """Получает адрес перехода."""
        if operand.mode in {
            AddressMode.IMM,
            AddressMode.ABS,
        }:
            target = operand.value

        else:
            target = self._read_operand(operand, forwarding)

        if (
            not isinstance(target, int)
            or not 0x0100 <= target < self.memory.size
            or target % 4 != 0
        ):
            raise ValueError("Некорректный адрес перехода")

        return target

    def _execute_instruction(
        self,
        entry: PipelineEntry,
        forwarding: dict[int, int],
    ) -> ExecutionResult:
        """Выполняет одно микросостояние инструкции."""
        instruction = entry.decoded
        opcode = instruction.opcode
        first = instruction.first or Operand(AddressMode.NONE)
        second_optional = instruction.second
        second = second_optional or Operand(AddressMode.NONE)
        signals = entry.control_signals
        phase = entry.control_state
        temporary = entry.temporary

        if signals is None:
            raise RuntimeError("Для инструкции не сформированы сигналы CU")

        pending = entry.pending_write

        if phase is ControlState.ADDRESS:
            if opcode in {Opcode.MOV, Opcode.LDB, Opcode.STB}:
                memory_operand = second if second.mode in MEMORY_MODES else first
                temporary["memory_address"] = self._effective_address(
                    memory_operand,
                    forwarding,
                )

                if opcode in {Opcode.MOV, Opcode.STB} and first.mode in MEMORY_MODES:
                    width = 1 if opcode is Opcode.STB else 4
                    temporary["memory_value"] = self._read_operand(
                        second,
                        forwarding,
                        width=width,
                    )

            elif opcode in ALU_OPERATIONS and second.mode in MEMORY_MODES:
                temporary["memory_address"] = self._effective_address(
                    second,
                    forwarding,
                )
                temporary["alu_destination"] = self._read_operand(
                    first,
                    forwarding,
                )

            elif opcode is Opcode.PUSH and first.mode in MEMORY_MODES:
                temporary["memory_address"] = self._effective_address(
                    first,
                    forwarding,
                )

            else:
                raise RuntimeError(
                    f"Состояние ADDRESS не поддерживается для {opcode.name}"
                )

            return ExecutionResult(complete=False)

        if phase is ControlState.MEMORY_READ:
            address = temporary.get("memory_address")
            if not isinstance(address, int):
                raise RuntimeError("Не вычислен адрес чтения")

            operand = Operand(AddressMode.ABS, value=address)

            if opcode in {Opcode.MOV, Opcode.LDB}:
                width = 1 if opcode is Opcode.LDB else 4
                value = self.datapath.read_operand(
                    operand,
                    width=width,
                )
                self._stage_write(entry, first, value, forwarding)
                return ExecutionResult(value=value)

            if opcode in ALU_OPERATIONS:
                temporary["memory_value"] = self.datapath.read_operand(
                    operand,
                )
                return ExecutionResult(complete=False)

            if opcode is Opcode.PUSH:
                temporary["stack_value"] = self.datapath.read_operand(
                    operand,
                )
                return ExecutionResult(complete=False)

            raise RuntimeError(
                f"Состояние MEMORY_READ не поддерживается для {opcode.name}"
            )

        if phase is ControlState.MEMORY_WRITE:
            address = temporary.get("memory_address")
            memory_value = temporary.get("memory_value")
            if not isinstance(address, int) or not isinstance(memory_value, int):
                raise RuntimeError("Не подготовлены данные для записи")

            operand = Operand(AddressMode.ABS, value=address)
            width = 1 if opcode is Opcode.STB else 4
            self.datapath.write_operand(
                operand,
                memory_value,
                width=width,
            )
            return ExecutionResult(value=memory_value)

        if phase is ControlState.STACK_WRITE:
            if opcode is Opcode.CALL:
                target = temporary.get("branch_target")
                if not isinstance(target, int):
                    raise RuntimeError("Не подготовлен адрес CALL")
                self.datapath.push(instruction.next_address)
                return ExecutionResult(branch_target=target)

            if opcode is Opcode.PUSH:
                stack_value = temporary.get("stack_value")
                if not isinstance(stack_value, int):
                    raise RuntimeError("Не подготовлено значение PUSH")
                self.datapath.push(stack_value)
                return ExecutionResult(value=stack_value)

            raise RuntimeError(
                f"Состояние STACK_WRITE не поддерживается для {opcode.name}"
            )

        if phase is ControlState.STACK_READ:
            value = self.datapath.pop()

            if opcode is Opcode.POP:
                self._stage_write(entry, first, value, forwarding)
                return ExecutionResult(value=value)

            if opcode is Opcode.RET:
                if value % 4 != 0 or not 0x0100 <= value < self.memory.size:
                    raise ValueError("Некорректный адрес возврата")
                return ExecutionResult(branch_target=value)

            raise RuntimeError(
                f"Состояние STACK_READ не поддерживается для {opcode.name}"
            )

        if phase is ControlState.PORT_READ:
            if not signals.port_read:
                raise RuntimeError("Для IN не включено чтение порта")
            if not isinstance(second.value, int):
                raise RuntimeError("Не задан номер порта IN")
            value = self.ports.read_port(second.value)
            self._stage_write(entry, first, value, forwarding)
            return ExecutionResult(value=value)

        if phase is ControlState.PORT_WRITE:
            if not signals.port_write:
                raise RuntimeError("Для OUT не включена запись в порт")
            if not isinstance(first.value, int):
                raise RuntimeError("Не задан номер порта OUT")
            value = self._read_operand(second, forwarding)
            self.ports.write_port(first.value, value)
            return ExecutionResult(value=value)

        if phase is ControlState.POLY_STEP:
            coefficients = instruction.coefficients
            if not coefficients:
                raise RuntimeError("У POLY отсутствуют коэффициенты")

            if entry.phase_index == 0:
                temporary["poly_x"] = self._read_operand(
                    second,
                    forwarding,
                )
                temporary["poly_value"] = coefficients[-1]
            else:
                coefficient_index = len(coefficients) - 1 - entry.phase_index
                temporary["poly_value"] = (
                    temporary["poly_value"] * temporary["poly_x"]
                    + coefficients[coefficient_index]
                ) & 0xFFFFFFFF

            value = temporary["poly_value"]
            final_step = entry.phase_index == len(coefficients) - 1

            if final_step:
                if signals.register_write:
                    self._stage_write(entry, first, value, forwarding)
                return ExecutionResult(value=value)

            return ExecutionResult(value=value, complete=False)

        if phase is not ControlState.EXECUTE:
            raise RuntimeError(f"Неизвестное микросостояние: {phase}")

        if signals.halt:
            return ExecutionResult(halt=True)

        if opcode is Opcode.NOP:
            return ExecutionResult()

        if opcode is Opcode.MOV:
            if first.mode in MEMORY_MODES or second.mode in MEMORY_MODES:
                raise RuntimeError("MOV с памятью должен пройти фазы памяти")
            if not (signals.register_write or signals.memory_write or signals.pc_write):
                raise RuntimeError("Некорректные сигналы MOV")
            value = self._read_operand(second, forwarding)
            self._stage_write(entry, first, value, forwarding)
            return ExecutionResult(value=value)

        if opcode is Opcode.LEA:
            if not signals.effective_address:
                raise RuntimeError("Для LEA не включен вычислитель адреса")
            address = self._effective_address(second, forwarding)
            self._stage_write(entry, first, address, forwarding)
            return ExecutionResult(value=address)

        if opcode in {Opcode.LDB, Opcode.STB}:
            raise RuntimeError("Байтовая операция должна пройти фазы памяти")

        if signals.alu_enable:
            if first.mode in MEMORY_MODES:
                raise NotImplementedError(
                    "Изменение операнда в памяти требует отдельной фазы записи"
                )

            if opcode in ALU_OPERATIONS and second.mode in MEMORY_MODES:
                memory_value = temporary.get("memory_value")
                left_value = temporary.get("alu_destination")
                if not isinstance(memory_value, int) or not isinstance(left_value, int):
                    raise RuntimeError("Не подготовлены операнды ALU")
                if signals.alu_operation is None:
                    raise RuntimeError("Не задана операция ALU")
                result = self.datapath.calculate_alu(
                    signals.alu_operation,
                    Operand(AddressMode.IMM, value=left_value),
                    Operand(AddressMode.IMM, value=memory_value),
                )

            elif signals.unary_operation == "NEG":
                result = self.datapath.calculate_alu(
                    ALUOp.SUB,
                    Operand(AddressMode.IMM, value=0),
                    first,
                    register_values=forwarding,
                )

            else:
                if signals.alu_operation is None:
                    raise RuntimeError("Не задана операция ALU")
                source = (
                    Operand(
                        AddressMode.IMM,
                        value=signals.implicit_operand,
                    )
                    if signals.implicit_operand is not None
                    else second_optional
                )
                result = self.datapath.calculate_alu(
                    signals.alu_operation,
                    first,
                    source,
                    register_values=forwarding,
                )

            if signals.flags_write:
                pending["flags"] = result
            if signals.register_write:
                self._stage_write(
                    entry,
                    first,
                    result.value,
                    forwarding,
                )
            return ExecutionResult(value=result.value)

        if signals.control_transfer and opcode in {
            Opcode.JMP,
            Opcode.JZ,
            Opcode.JNZ,
            Opcode.JN,
            Opcode.JC,
            Opcode.JV,
        }:
            flags = self.registers.flags
            conditions = {
                "Z": bool(flags & FLAG_Z),
                "NZ": not bool(flags & FLAG_Z),
                "N": bool(flags & FLAG_N),
                "C": bool(flags & FLAG_C),
                "V": bool(flags & FLAG_V),
            }
            taken = (
                signals.branch_condition is None or conditions[signals.branch_condition]
            )
            if taken:
                target = self._branch_target(first, forwarding)
                return ExecutionResult(branch_target=target)
            return ExecutionResult()

        if opcode is Opcode.CALL:
            if not (signals.pc_write and signals.stack_write):
                raise RuntimeError("Некорректные сигналы CALL")
            temporary["branch_target"] = self._branch_target(
                first,
                forwarding,
            )
            return ExecutionResult(complete=False)

        if opcode is Opcode.PUSH:
            temporary["stack_value"] = self._read_operand(
                first,
                forwarding,
            )
            return ExecutionResult(complete=False)

        if opcode in {Opcode.RET, Opcode.POP}:
            raise RuntimeError(
                f"Стековая операция {opcode.name} должна пройти фазу стека"
            )

        if opcode in {Opcode.IN, Opcode.OUT}:
            raise RuntimeError("Операция порта должна пройти фазу порта")

        if signals.interrupt_action == "EI":
            pending["interrupts"] = True
            return ExecutionResult()
        if signals.interrupt_action == "DI":
            pending["interrupts"] = False
            return ExecutionResult()
        if signals.interrupt_action == "IRET":
            self.interrupts.request_return()
            return ExecutionResult(interrupt_return=True)

        raise ValueError(f"Неизвестная команда: {opcode.name}")

    def _writeback(self, entry: PipelineEntry) -> None:
        """Записывает результаты инструкции."""
        pending = entry.pending_write

        kind = pending.get("kind")

        if kind == "register":
            self.registers.write(
                pending["index"],
                pending["value"],
            )

        elif kind == "special":
            self.datapath.write_operand(
                Operand(
                    AddressMode.SPECIAL,
                    value=pending["name"],
                ),
                pending["value"],
            )

        if "flags" in pending:
            flags = pending["flags"]

            self.registers.set_alu_flags(
                zero=flags.zero,
                negative=flags.negative,
                carry=flags.carry,
                overflow=flags.overflow,
            )

        if "interrupts" in pending:
            self.registers.set_interrupts(pending["interrupts"])

    @staticmethod
    def _format_operand(operand: Operand | None) -> str:
        if operand is None or operand.mode is AddressMode.NONE:
            return ""

        if operand.mode is AddressMode.REG:
            return f"R{operand.register}"
        if operand.mode is AddressMode.IMM:
            if not isinstance(operand.value, int):
                raise ValueError("Некорректное непосредственное значение")
            return f"#0x{operand.value:08X}"
        if operand.mode is AddressMode.ABS:
            if not isinstance(operand.value, int):
                raise ValueError("Некорректный адрес памяти")
            return f"[0x{operand.value:04X}]"
        if operand.mode is AddressMode.IND:
            return f"[R{operand.register}]"
        if operand.mode is AddressMode.BASE_DISP:
            return f"[R{operand.register}{operand.displacement:+}]"
        if operand.mode is AddressMode.SPECIAL:
            return str(operand.value)
        if operand.mode is AddressMode.PORT:
            if not isinstance(operand.value, int):
                raise ValueError("Некорректный номер порта")
            return f"PORT[0x{operand.value:02X}]"

        return str(operand.value)

    def _format_instruction(self, entry: PipelineEntry) -> str:
        instruction = entry.decoded
        mnemonic = f"{instruction.opcode.name}[{entry.control_state.value}]"
        operands = [
            value
            for value in (
                self._format_operand(instruction.first),
                self._format_operand(instruction.second),
            )
            if value
        ]

        if instruction.opcode is Opcode.POLY:
            operands.append(", ".join(map(str, instruction.coefficients)))

        if operands:
            mnemonic += " " + ", ".join(operands)

        return mnemonic

    def _format_stage(self, name: str, item: object | None) -> str:
        if item is None:
            return f"  {name:<6}: -"

        if isinstance(item, FetchedInstruction):
            address = item.address
            size = len(item.words) * 4
            machine_code = self.memory.dump(address, size).hex().upper()
            return f"  {name:<6}: 0x{address:04X} CODE={machine_code} FETCH"

        if isinstance(item, PipelineEntry):
            instruction = item.instruction
            size = len(instruction.words) * 4
            machine_code = (
                self.memory.dump(
                    instruction.address,
                    size,
                )
                .hex()
                .upper()
            )
            return (
                f"  {name:<6}: 0x{instruction.address:04X} "
                f"CODE={machine_code} "
                f"{self._format_instruction(item)}"
            )

        return f"  {name:<6}: {item}"

    def _append_cycle_log(self) -> None:
        stages = (
            ("IF", self.pipeline.if_stage),
            ("ID", self.pipeline.id_stage),
            ("EX/MEM", self.pipeline.ex_mem_stage),
            ("WB", self.pipeline.wb_stage),
        )

        self.log.append(f"CYCLE {self.cycle:06d}")
        self.log.extend(self._format_stage(name, item) for name, item in stages)

        flags = self.registers.flags
        flag_text = "".join(
            (
                "Z" if flags & FLAG_Z else "-",
                "N" if flags & FLAG_N else "-",
                "C" if flags & FLAG_C else "-",
                "V" if flags & FLAG_V else "-",
                "IE" if flags & 0x10 else "--",
            )
        )
        general = " ".join(
            f"R{index}={value:08X}"
            for index, value in enumerate(self.registers.general)
        )
        self.log.append(
            f"  REGISTERS: PC={self.registers.pc:08X} "
            f"SP={self.registers.sp:08X} FLAGS={flags:02X}({flag_text}) "
            f"{general}"
        )
        self.log.append(
            f"  DATAPATH: MAR={self.datapath.mar:08X} MDR={self.datapath.mdr:08X}"
        )
        self.log.append(
            f"  INTERRUPTS: state={self.interrupts.state.value} "
            f"depth={self.interrupts.handler_depth} "
            f"pending={int(self.ports.interrupt_pending)} "
            f"input_ready={int(self.ports.input_ready)}"
        )

        new_events = self.ports.trace[self._io_trace_index :]
        self._io_trace_index = len(self.ports.trace)
        self.log.extend(f"  IO: {event}" for event in new_events)

    def tick(self) -> None:
        """Выполняет один такт процессора."""
        if self.pipeline.halted:
            raise RuntimeError("Процессор остановлен")

        self.cycle += 1

        # Останавливаем выборку во время переключения контекста
        if self.interrupts.blocks_fetch:
            self.pipeline.fetch_stopped = True

        previous_state = self.interrupts.state

        # Выполняем такт конвейера
        self.pipeline.tick()

        if self.pipeline.halted:
            self.control.finish_instruction(halted=True)

        # После HALT новые прерывания не принимаются
        if not self.pipeline.halted:
            self.interrupts.tick(
                cycle=self.cycle,
                pipeline_empty=self.pipeline.empty,
                memory_available=True,
            )

            # Переход к обработчику
            if (
                self.interrupts.state is InterruptState.HANDLER
                and previous_state is not InterruptState.HANDLER
            ) or previous_state is InterruptState.RESTORE_PC:
                self.pipeline.fetch_stopped = False
                self.pipeline.fetcher.redirect(self.registers.pc)

            if self.interrupts.blocks_fetch:
                self.pipeline.fetch_stopped = True

        self._append_cycle_log()

    def run(self, max_cycles: int = 10000) -> str:
        """Запускает процессор до HALT."""
        while not self.pipeline.halted:
            if self.cycle >= max_cycles:
                raise TimeoutError("Превышен лимит тактов")

            self.tick()

        return self.ports.output_text
