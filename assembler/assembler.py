"""Ассемблер процессора CISC-32."""

import argparse
import ast
import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

from control_unit import (
    NO_OPERANDS,
    ONE_OPERAND,
    TWO_OPERANDS,
    Opcode,
)
from datapath import AddressMode

from .lexer import Lexer, Token
from .parser import (
    ExpressionNode,
    ExpressionParser,
    OperandNode,
    Parser,
    Program,
    Statement,
)

WORD_SIZE = 4
WORD_MASK = 0xFFFFFFFF

SECTION_BASES = {
    ".TEXT": 0x0100,
    ".DATA": 0x4000,
}

SECTION_LIMITS = {
    ".TEXT": 0x4000,
    ".DATA": 0x8000,
}

MODE_CODES = {
    AddressMode.REG: 0,
    AddressMode.IMM: 1,
    AddressMode.ABS: 2,
    AddressMode.IND: 3,
    AddressMode.BASE_DISP: 4,
    AddressMode.PORT: 5,
    AddressMode.SPECIAL: 6,
    AddressMode.NONE: 7,
}

SPECIAL_CODES = {
    "PC": 0,
    "SP": 1,
    "FLAGS": 2,
}

BRANCH_OPCODES = {
    Opcode.JMP,
    Opcode.JZ,
    Opcode.JNZ,
    Opcode.JN,
    Opcode.JC,
    Opcode.JV,
    Opcode.CALL,
}

ALU_OPCODES = {
    Opcode.ADD,
    Opcode.SUB,
    Opcode.MUL,
    Opcode.DIV,
    Opcode.MOD,
    Opcode.INC,
    Opcode.DEC,
    Opcode.NEG,
    Opcode.CMP,
    Opcode.AND,
    Opcode.OR,
    Opcode.XOR,
    Opcode.NOT,
    Opcode.SHL,
    Opcode.SHR,
}

MEMORY_MODES = {
    AddressMode.ABS,
    AddressMode.IND,
    AddressMode.BASE_DISP,
}


class AssemblyError(ValueError):
    """Ошибка трансляции."""


@dataclass(frozen=True)
class RelocValue:
    symbol: str
    addend: int = 0


@dataclass(frozen=True)
class EncodedOperand:
    mode: AddressMode
    register: int = 0
    expression: ExpressionNode | None = None


@dataclass(frozen=True)
class Relocation:
    section: str
    offset: int
    symbol: str
    addend: int
    kind: str = "ABS32"


@dataclass
class ObjectSection:
    name: str
    origin: int
    data: bytes


@dataclass
class ObjectModule:
    name: str
    sections: dict[str, ObjectSection]
    symbols: dict[str, dict]
    externals: list[str]
    relocations: list[Relocation]
    listing: list[str]

    def to_dict(self) -> dict:
        """Преобразует объектный модуль в словарь."""
        return {
            "name": self.name,
            "sections": {
                name: {
                    "origin": section.origin,
                    "data": section.data.hex(),
                }
                for name, section in self.sections.items()
            },
            "symbols": self.symbols,
            "externals": self.externals,
            "relocations": [
                {
                    "section": item.section,
                    "offset": item.offset,
                    "symbol": item.symbol,
                    "addend": item.addend,
                    "kind": item.kind,
                }
                for item in self.relocations
            ],
            "listing": self.listing,
        }

    def write(self, path: str | Path) -> None:
        """Сохраняет объектный модуль."""
        Path(path).write_text(
            json.dumps(
                self.to_dict(),
                indent=4,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )


class ExpressionEvaluator:
    """Вычисляет выражения ASM."""

    BINARY_OPERATORS: ClassVar[dict[str, Callable[[int, int], int]]] = {
        "+": lambda a, b: a + b,
        "-": lambda a, b: a - b,
        "*": lambda a, b: a * b,
        "/": lambda a, b: int(a / b),
        "%": lambda a, b: a % b,
        "<<": lambda a, b: a << b,
        ">>": lambda a, b: a >> b,
        "&": lambda a, b: a & b,
        "|": lambda a, b: a | b,
        "^": lambda a, b: a ^ b,
        "==": lambda a, b: int(a == b),
        "!=": lambda a, b: int(a != b),
        "<": lambda a, b: int(a < b),
        "<=": lambda a, b: int(a <= b),
        ">": lambda a, b: int(a > b),
        ">=": lambda a, b: int(a >= b),
        "&&": lambda a, b: int(bool(a) and bool(b)),
        "||": lambda a, b: int(bool(a) or bool(b)),
    }

    UNARY_OPERATORS: ClassVar[dict[str, Callable[[int], int]]] = {
        "+": lambda a: a,
        "-": lambda a: -a,
        "~": lambda a: ~a,
    }

    def __init__(
        self,
        constants: dict[str, int],
        symbols: dict[str, str],
        externals: dict[str, str],
    ) -> None:
        self.constants = constants
        self.symbols = symbols
        self.externals = externals

    def evaluate(
        self,
        node: ExpressionNode,
    ) -> int | RelocValue:
        """Вычисляет узел выражения."""
        if node.kind == "number":
            if not isinstance(node.value, int):
                raise AssemblyError("Некорректный числовой литерал")
            return node.value

        if node.kind == "symbol":
            name = str(node.value)
            key = name.casefold()

            if key in self.constants:
                return self.constants[key]

            if key in self.symbols:
                return RelocValue(self.symbols[key])

            if key in self.externals:
                return RelocValue(self.externals[key])

            raise AssemblyError(f"Неизвестный символ: {name}")

        if node.kind == "unary":
            if node.left is None:
                raise AssemblyError("Отсутствует операнд")

            value = self.evaluate(node.left)

            if isinstance(value, RelocValue):
                raise AssemblyError("Унарная операция над адресом символа")

            unary_operation = self.UNARY_OPERATORS.get(str(node.value))

            if unary_operation is None:
                raise AssemblyError("Неизвестная унарная операция")

            return unary_operation(value)

        if node.kind == "binary":
            if node.left is None or node.right is None:
                raise AssemblyError("Некорректное выражение")

            left = self.evaluate(node.left)
            right = self.evaluate(node.right)

            # Обработка релокаций
            if isinstance(left, RelocValue):
                if not isinstance(right, int):
                    raise AssemblyError("Две релокации в выражении")

                if node.value == "+":
                    return RelocValue(
                        left.symbol,
                        left.addend + right,
                    )

                if node.value == "-":
                    return RelocValue(
                        left.symbol,
                        left.addend - right,
                    )

                raise AssemblyError("Недопустимая операция над адресом")

            if isinstance(right, RelocValue):
                if node.value == "+":
                    return RelocValue(
                        right.symbol,
                        right.addend + left,
                    )

                raise AssemblyError("Недопустимая операция над адресом")

            binary_operation = self.BINARY_OPERATORS.get(str(node.value))

            if binary_operation is None:
                raise AssemblyError("Неизвестная операция")

            return binary_operation(left, right)

        raise AssemblyError("Неизвестный тип выражения")


class Preprocessor:
    """Обрабатывает макросы и условные блоки."""

    def __init__(self) -> None:
        self.macros: dict[str, tuple[list[str], list[str]]] = {}
        self.constants: dict[str, int] = {}

    @staticmethod
    def _strip_comment(line: str) -> str:
        """Удаляет комментарий вне строки."""
        quote = None
        escaped = False

        for index, char in enumerate(line):
            if quote is not None:
                if char == "\\" and not escaped:
                    escaped = True
                    continue

                if char == quote and not escaped:
                    quote = None

                escaped = False
                continue

            if char in {"'", '"'}:
                quote = char
                continue

            if char == ";":
                return line[:index]

        return line

    @staticmethod
    def _split_arguments(text: str) -> list[str]:
        """Разделяет аргументы макроса."""
        parts = []
        current = []
        depth = 0
        quote = None

        for char in text:
            if quote is not None:
                current.append(char)

                if char == quote:
                    quote = None

                continue

            if char in {"'", '"'}:
                quote = char
                current.append(char)

            elif char in "[(":
                depth += 1
                current.append(char)

            elif char in "])":
                depth -= 1
                current.append(char)

            elif char == "," and depth == 0:
                parts.append("".join(current).strip())
                current = []

            else:
                current.append(char)

        if current:
            parts.append("".join(current).strip())

        elif text.strip():
            raise AssemblyError("Пустой аргумент макроса")

        return parts

    def _condition_value(self, expression: str) -> int:
        """Вычисляет условие препроцессора."""
        try:
            tree = ast.parse(expression, mode="eval")
        except SyntaxError as error:
            raise AssemblyError(f"Некорректное условие: {expression}") from error

        binary_operators: dict[type[ast.operator], Callable[[int, int], int]] = {
            ast.Add: lambda a, b: a + b,
            ast.Sub: lambda a, b: a - b,
            ast.Mult: lambda a, b: a * b,
            ast.FloorDiv: lambda a, b: a // b,
            ast.Mod: lambda a, b: a % b,
            ast.LShift: lambda a, b: a << b,
            ast.RShift: lambda a, b: a >> b,
            ast.BitAnd: lambda a, b: a & b,
            ast.BitOr: lambda a, b: a | b,
            ast.BitXor: lambda a, b: a ^ b,
        }
        comparison_operators: dict[type[ast.cmpop], Callable[[int, int], int]] = {
            ast.Eq: lambda a, b: int(a == b),
            ast.NotEq: lambda a, b: int(a != b),
            ast.Lt: lambda a, b: int(a < b),
            ast.LtE: lambda a, b: int(a <= b),
            ast.Gt: lambda a, b: int(a > b),
            ast.GtE: lambda a, b: int(a >= b),
        }

        def visit(node: ast.expr) -> int:
            if isinstance(node, ast.Constant) and isinstance(node.value, int):
                return node.value

            if isinstance(node, ast.Name):
                key = node.id.casefold()

                if key not in self.constants:
                    raise AssemblyError(f"Неизвестная константа: {node.id}")

                return self.constants[key]

            if isinstance(node, ast.UnaryOp):
                value = visit(node.operand)

                if isinstance(node.op, ast.UAdd):
                    return value
                if isinstance(node.op, ast.USub):
                    return -value
                if isinstance(node.op, ast.Invert):
                    return ~value
                if isinstance(node.op, ast.Not):
                    return int(not value)

            if isinstance(node, ast.BinOp):
                function = binary_operators.get(type(node.op))

                if function is not None:
                    return function(visit(node.left), visit(node.right))

            if isinstance(node, ast.Compare):
                left = visit(node.left)

                for comparison, comparator in zip(
                    node.ops,
                    node.comparators,
                    strict=True,
                ):
                    right = visit(comparator)
                    function = comparison_operators.get(type(comparison))

                    if function is None or not function(left, right):
                        return 0

                    left = right

                return 1

            if isinstance(node, ast.BoolOp):
                values = [visit(item) for item in node.values]

                if isinstance(node.op, ast.And):
                    return int(all(values))

                if isinstance(node.op, ast.Or):
                    return int(any(values))

            raise AssemblyError("Недопустимое выражение препроцессора")

        try:
            return int(visit(tree.body))
        except (ArithmeticError, OverflowError) as error:
            raise AssemblyError(f"Ошибка вычисления условия: {expression}") from error

    def _collect_macros(self, lines: list[str]) -> list[str]:
        """Сохраняет определения макросов."""
        result = []
        index = 0

        while index < len(lines):
            line = self._strip_comment(lines[index])

            match = re.match(
                r"^\s*\.macro\s+([A-Za-z_]\w*)\s*(.*?)\s*$",
                line,
                re.IGNORECASE,
            )

            if match is None:
                result.append(lines[index])
                index += 1
                continue

            name = match.group(1).casefold()
            raw_params = match.group(2)

            if name in self.macros:
                raise AssemblyError(f"Повторный макрос: {name}")

            if raw_params:
                params = self._split_arguments(raw_params)

                if len(params) == 1 and " " in params[0]:
                    params = params[0].split()
            else:
                params = []

            if any(not re.fullmatch(r"[A-Za-z_]\w*", item) for item in params):
                raise AssemblyError(f"Некорректные параметры макроса: {name}")

            body = []
            index += 1

            while index < len(lines):
                current = self._strip_comment(lines[index]).strip()

                if current.casefold() == ".endm":
                    break

                body.append(lines[index])
                index += 1

            if index >= len(lines):
                raise AssemblyError(f"Не закрыт макрос: {name}")

            self.macros[name] = (params, body)
            index += 1

        return result

    def _expand_macros(
        self,
        lines: list[str],
        depth: int = 0,
    ) -> list[str]:
        """Раскрывает вызовы макросов."""
        if depth >= 32:
            raise AssemblyError("Превышена глубина макросов")

        result = []

        for line in lines:
            clean = self._strip_comment(line)

            match = re.match(
                r"^(\s*)([A-Za-z_]\w*)\b\s*(.*)$",
                clean,
            )

            if match is None:
                result.append(line)
                continue

            name = match.group(2).casefold()

            if name not in self.macros:
                result.append(line)
                continue

            params, body = self.macros[name]
            arguments = self._split_arguments(match.group(3))

            if len(arguments) != len(params):
                raise AssemblyError(
                    f"{name}: ожидалось аргументов "
                    f"{len(params)}, получено {len(arguments)}"
                )

            expanded = []

            for body_line in body:
                for param, argument in zip(params, arguments, strict=True):
                    pattern = (
                        r"\\"
                        + re.escape(param)
                        + r"\b|\$"
                        + re.escape(param)
                        + r"\b|\{"
                        + re.escape(param)
                        + r"\}"
                    )

                    def replace_argument(
                        _match: re.Match[str],
                        replacement: str = argument,
                    ) -> str:
                        return replacement

                    body_line = re.sub(
                        pattern,
                        replace_argument,
                        body_line,
                        flags=re.IGNORECASE,
                    )

                expanded.append(body_line)

            result.extend(self._expand_macros(expanded, depth + 1))

        return result

    def _process_conditions(self, lines: list[str]) -> list[str]:
        """Обрабатывает условную компиляцию."""
        result = []
        stack = []
        active = True

        for line in lines:
            clean = self._strip_comment(line).strip()

            if clean.lower().startswith(".if "):
                expression = clean[4:].strip()

                condition = bool(self._condition_value(expression)) if active else False

                stack.append(
                    {
                        "parent": active,
                        "condition": condition,
                        "else": False,
                    }
                )

                active = active and condition
                continue

            if clean.casefold() == ".else":
                if not stack or stack[-1]["else"]:
                    raise AssemblyError("Некорректный .else")

                frame = stack[-1]
                frame["else"] = True

                active = frame["parent"] and not frame["condition"]
                continue

            if clean.casefold() == ".endif":
                if not stack:
                    raise AssemblyError("Лишний .endif")

                active = stack.pop()["parent"]
                continue

            if not active:
                continue

            match = re.match(
                r"^\.equ\s+([A-Za-z_]\w*)\s*,\s*(.+)$",
                clean,
                re.IGNORECASE,
            )

            if match:
                name = match.group(1).casefold()
                value = self._condition_value(match.group(2))

                self.constants[name] = value

            result.append(line)

        if stack:
            raise AssemblyError("Не закрыт блок .if")

        return result

    def process(self, source: str) -> str:
        """Выполняет все этапы препроцессора."""
        lines = self._collect_macros(source.splitlines())
        lines = self._expand_macros(lines)
        lines = self._process_conditions(lines)

        return "\n".join(lines)


class Assembler:
    """Выполняет трансляцию ASM в объектный модуль."""

    def __init__(self, module_name: str = "module") -> None:
        self.module_name = module_name
        self._reset()

    def _reset(self) -> None:
        """Сбрасывает состояние транслятора."""
        self.constants: dict[str, int] = {}

        self.symbols: dict[str, int] = {}
        self.symbol_sections: dict[str, str] = {}
        self.symbol_names: dict[str, str] = {}

        self.globals: dict[str, str] = {}
        self.externals: dict[str, str] = {}

        self.locations: list[tuple[Statement, str, int]] = []
        self.relocations: list[Relocation] = []
        self.listing: list[str] = []

        self.cursors = dict(SECTION_BASES)
        self.section_max = dict(SECTION_BASES)

    @staticmethod
    def _key(name: str) -> str:
        """Нормализует имя символа."""
        return name.casefold()

    @staticmethod
    def _identifier(operand: OperandNode) -> str:
        """Получает имя символа."""
        tokens = operand.tokens

        if len(tokens) != 1 or tokens[0].kind != "IDENT":
            raise AssemblyError("Ожидается имя символа")

        return tokens[0].value

    @staticmethod
    def _parse_expression(tokens: Sequence[Token]) -> ExpressionNode:
        """Разбирает последовательность токенов."""
        return ExpressionParser(tuple(tokens)).parse()

    def _evaluator(self) -> ExpressionEvaluator:
        return ExpressionEvaluator(
            self.constants,
            self.symbol_names,
            self.externals,
        )

    def _evaluate(
        self,
        expression: ExpressionNode,
        allow_relocation: bool = False,
    ) -> int | RelocValue:
        """Вычисляет выражение."""
        value = self._evaluator().evaluate(expression)

        if isinstance(value, RelocValue) and not allow_relocation:
            raise AssemblyError("Для вычисления выражения нужен адрес символа")

        return value

    @staticmethod
    def _check_integer(
        value: int,
        width: int,
    ) -> None:
        """Проверяет размер целого числа."""
        minimum = -(1 << (width * 8 - 1))
        maximum = (1 << (width * 8)) - 1

        if not minimum <= value <= maximum:
            raise AssemblyError(f"Значение {value} не помещается в {width * 8} бит")

    def _define_symbol(
        self,
        name: str,
        section: str,
        address: int,
    ) -> None:
        """Добавляет метку в таблицу символов."""
        key = self._key(name)

        if key in self.symbols or key in self.externals:
            raise AssemblyError(f"Повторный символ: {name}")

        self.symbols[key] = address
        self.symbol_sections[key] = section
        self.symbol_names[key] = name

    def _parse_operand(
        self,
        operand: OperandNode,
        opcode: Opcode,
    ) -> EncodedOperand:
        """Определяет режим адресации."""
        tokens = operand.tokens

        if not tokens:
            raise AssemblyError("Пустой операнд")

        if tokens[0].kind == "HASH":
            expression = self._parse_expression(tokens[1:])

            return EncodedOperand(
                AddressMode.IMM,
                expression=expression,
            )

        # Портовая адресация
        if (
            len(tokens) >= 4
            and tokens[0].kind == "IDENT"
            and tokens[0].value.upper() == "PORT"
            and tokens[1].kind == "LBRACKET"
            and tokens[-1].kind == "RBRACKET"
        ):
            expression = self._parse_expression(tokens[2:-1])

            return EncodedOperand(
                AddressMode.PORT,
                expression=expression,
            )

        # Адресация через память
        if tokens[0].kind == "LBRACKET" and tokens[-1].kind == "RBRACKET":
            inner = tokens[1:-1]

            if not inner:
                raise AssemblyError("Пустой адрес памяти")

            if (
                len(inner) == 1
                and inner[0].kind == "IDENT"
                and re.fullmatch(r"R[0-7]", inner[0].value.upper())
            ):
                return EncodedOperand(
                    AddressMode.IND,
                    register=int(inner[0].value[1]),
                )

            if (
                len(inner) >= 3
                and inner[0].kind == "IDENT"
                and re.fullmatch(r"R[0-7]", inner[0].value.upper())
                and inner[1].kind in {"PLUS", "MINUS"}
            ):
                register = int(inner[0].value[1])
                displacement = self._parse_expression(inner[2:])

                if inner[1].kind == "MINUS":
                    displacement = ExpressionNode(
                        kind="unary",
                        value="-",
                        left=displacement,
                    )

                return EncodedOperand(
                    AddressMode.BASE_DISP,
                    register=register,
                    expression=displacement,
                )

            return EncodedOperand(
                AddressMode.ABS,
                expression=self._parse_expression(inner),
            )

        if len(tokens) == 1 and tokens[0].kind == "IDENT":
            name = tokens[0].value.upper()

            if re.fullmatch(r"R[0-7]", name):
                return EncodedOperand(
                    AddressMode.REG,
                    register=int(name[1]),
                )

            if name in SPECIAL_CODES:
                return EncodedOperand(
                    AddressMode.SPECIAL,
                    register=SPECIAL_CODES[name],
                )

        # Ветви могут содержать адрес без квадратных скобок
        if opcode in BRANCH_OPCODES:
            return EncodedOperand(
                AddressMode.ABS,
                expression=self._parse_expression(tokens),
            )

        raise AssemblyError(
            f"Неизвестный операнд: {operand.text}. "
            f"Для констант используй #, для памяти — []"
        )

    @staticmethod
    def _validate_arity(
        opcode: Opcode,
        count: int,
    ) -> None:
        """Проверяет число операндов."""
        if opcode in NO_OPERANDS:
            expected = 0
        elif opcode in ONE_OPERAND:
            expected = 1
        elif opcode in TWO_OPERANDS:
            expected = 2
        else:
            raise AssemblyError(f"Неизвестная инструкция: {opcode.name}")

        if count != expected:
            raise AssemblyError(
                f"{opcode.name}: ожидалось {expected} операндов, получено {count}"
            )

    def _validate_operands(
        self,
        opcode: Opcode,
        operands: list[EncodedOperand],
    ) -> None:
        """Проверяет допустимость режимов адресации."""
        first = operands[0] if operands else EncodedOperand(AddressMode.NONE)
        second = operands[1] if len(operands) > 1 else EncodedOperand(AddressMode.NONE)

        if opcode is Opcode.MOV:
            if first.mode not in {
                AddressMode.REG,
                AddressMode.ABS,
                AddressMode.IND,
                AddressMode.BASE_DISP,
                AddressMode.SPECIAL,
            }:
                raise AssemblyError("Недопустимое назначение MOV")

            if second.mode in {AddressMode.PORT, AddressMode.NONE}:
                raise AssemblyError("Недопустимый источник MOV")

        elif opcode is Opcode.LEA:
            if first.mode is not AddressMode.REG:
                raise AssemblyError("LEA требует регистр назначения")

            if second.mode not in MEMORY_MODES:
                raise AssemblyError("LEA требует адрес памяти")

        elif opcode is Opcode.LDB:
            if first.mode is not AddressMode.REG:
                raise AssemblyError("LDB требует регистр назначения")

            if second.mode not in MEMORY_MODES:
                raise AssemblyError("LDB требует источник в памяти")

        elif opcode is Opcode.STB:
            if first.mode not in MEMORY_MODES:
                raise AssemblyError("STB требует адрес памяти")

            if second.mode not in {
                AddressMode.REG,
                AddressMode.IMM,
            }:
                raise AssemblyError("Недопустимый источник STB")

        elif opcode in ALU_OPCODES:
            if first.mode not in {
                AddressMode.REG,
                AddressMode.ABS,
                AddressMode.IND,
                AddressMode.BASE_DISP,
            }:
                raise AssemblyError(f"{opcode.name} требует регистр или память")

            if second.mode is not AddressMode.NONE and second.mode not in {
                AddressMode.REG,
                AddressMode.IMM,
                AddressMode.ABS,
                AddressMode.IND,
                AddressMode.BASE_DISP,
            }:
                raise AssemblyError("Недопустимый второй операнд")

            if (
                second.mode is not AddressMode.NONE
                and first.mode in MEMORY_MODES
                and second.mode in MEMORY_MODES
            ):
                raise AssemblyError("Два операнда из памяти не поддерживаются")

        elif opcode in BRANCH_OPCODES:
            if first.mode not in {
                AddressMode.REG,
                AddressMode.IMM,
                AddressMode.ABS,
            }:
                raise AssemblyError("Недопустимая цель перехода")

        elif opcode is Opcode.PUSH:
            if first.mode in {AddressMode.PORT, AddressMode.NONE}:
                raise AssemblyError("Недопустимый операнд PUSH")

        elif opcode is Opcode.POP:
            if first.mode not in {
                AddressMode.REG,
                AddressMode.ABS,
                AddressMode.IND,
                AddressMode.BASE_DISP,
            }:
                raise AssemblyError("Недопустимое назначение POP")

        elif opcode is Opcode.IN:
            if first.mode is not AddressMode.REG or second.mode is not AddressMode.PORT:
                raise AssemblyError("IN требует регистр и порт")

        elif opcode is Opcode.OUT:
            if first.mode is not AddressMode.PORT or second.mode not in {
                AddressMode.REG,
                AddressMode.IMM,
            }:
                raise AssemblyError("OUT требует порт и значение")

        elif opcode is Opcode.POLY and first.mode is not AddressMode.REG:
            raise AssemblyError("POLY требует регистр результата")

    def _instruction_layout(
        self,
        statement: Statement,
        evaluate_degree: bool = True,
    ) -> tuple[Opcode, list[EncodedOperand], int | None, tuple[OperandNode, ...], int]:
        """Разбирает формат и размер инструкции."""
        if statement.operation is None:
            raise AssemblyError("У инструкции отсутствует имя")

        try:
            opcode = Opcode[statement.operation]
        except KeyError as error:
            raise AssemblyError(
                f"Неизвестная команда: {statement.operation}"
            ) from error

        source_operands = statement.operands
        degree: int | None = None
        coefficients: tuple[OperandNode, ...] = ()

        if opcode is Opcode.POLY:
            if len(source_operands) < 4:
                raise AssemblyError("POLY требует два операнда, степень и коэффициенты")

            if evaluate_degree:
                degree_operand = source_operands[2]
                expression = degree_operand.expression

                if expression is None:
                    raise AssemblyError("Некорректная степень POLY")

                degree_value = self._evaluate(expression)

                if not isinstance(degree_value, int) or not 0 <= degree_value <= 15:
                    raise AssemblyError("Степень POLY должна быть от 0 до 15")

                degree = degree_value
                if len(source_operands) != degree + 4:
                    raise AssemblyError(
                        "Количество коэффициентов не совпадает со степенью"
                    )

            else:
                degree = 0

            regular = source_operands[:2]
            coefficients = source_operands[3:]

        else:
            self._validate_arity(opcode, len(source_operands))
            regular = source_operands

        operands = [self._parse_operand(item, opcode) for item in regular]

        self._validate_operands(opcode, operands)

        extension_count = sum(item.expression is not None for item in operands)

        poly_words = len(coefficients) if opcode is Opcode.POLY else 0

        size = WORD_SIZE * (1 + extension_count + poly_words)

        return opcode, operands, degree, coefficients, size

    def _data_size(self, statement: Statement) -> int:
        """Вычисляет размер данных."""
        operation = statement.operation

        if operation == ".BYTE":
            return len(statement.operands)

        if operation == ".WORD":
            return WORD_SIZE * len(statement.operands)

        if operation == ".PSTR":
            if len(statement.operands) != 1:
                raise AssemblyError(".pstr принимает одну строку")

            try:
                data = statement.operands[0].string.encode("latin-1")
            except (UnicodeEncodeError, ValueError) as error:
                raise AssemblyError("PSTR поддерживает однобайтовые символы") from error

            if len(data) > 255:
                raise AssemblyError("Максимальная длина PSTR — 255 байт")

            return len(data) + 1

        raise AssemblyError(f"Неизвестная директива: {operation}")

    def _get_name(self, operand: OperandNode) -> str:
        """Получает имя из операнда."""
        return self._identifier(operand)

    def _pass_one(self, program: Program) -> None:
        """Определяет адреса меток и размеры команд."""
        current_section = None

        for statement in program.statements:
            operation = statement.operation

            if operation == ".SECTION":
                if statement.label is not None:
                    raise AssemblyError("Метка перед .section не поддерживается")

                if len(statement.operands) != 1:
                    raise AssemblyError(".section принимает один аргумент")

                name = statement.operands[0].text.upper()

                if name not in SECTION_BASES:
                    raise AssemblyError(f"Неизвестная секция: {name}")

                current_section = name
                continue

            if statement.label is not None:
                if current_section is None:
                    raise AssemblyError(f"Метка вне секции, строка {statement.line}")

                self._define_symbol(
                    statement.label,
                    current_section,
                    self.cursors[current_section],
                )

            if operation is None:
                continue

            # Объявление символов
            if operation == ".GLOBAL":
                for operand in statement.operands:
                    name = self._get_name(operand)
                    key = self._key(name)

                    if key in self.externals:
                        raise AssemblyError(
                            f"Символ одновременно global и extern: {name}"
                        )

                    self.globals[key] = name

                continue

            if operation == ".EXTERN":
                for operand in statement.operands:
                    name = self._get_name(operand)
                    key = self._key(name)

                    if key in self.symbols or key in self.globals:
                        raise AssemblyError(f"Внешний символ уже определён: {name}")

                    self.externals[key] = name

                continue

            if operation == ".EQU":
                if len(statement.operands) != 2:
                    raise AssemblyError(".equ принимает два аргумента")

                name = self._get_name(statement.operands[0])
                key = self._key(name)

                if key in self.constants or key in self.symbols:
                    raise AssemblyError(f"Повторное имя: {name}")

                expression = statement.operands[1].expression

                if expression is None:
                    raise AssemblyError("Некорректная константа")

                value = self._evaluate(expression)

                if not isinstance(value, int):
                    raise AssemblyError("Константа не может содержать адрес метки")

                self.constants[key] = value
                continue

            if current_section is None:
                raise AssemblyError(f"Команда вне секции, строка {statement.line}")

            cursor = self.cursors[current_section]

            if operation == ".ORG":
                if len(statement.operands) != 1:
                    raise AssemblyError(".org принимает один аргумент")

                expression = statement.operands[0].expression
                if expression is None:
                    raise AssemblyError("Некорректный адрес .org")
                target = self._evaluate(expression)

                if not isinstance(target, int):
                    raise AssemblyError("Некорректный адрес .org")

                if (
                    target < cursor
                    or target < SECTION_BASES[current_section]
                    or target > SECTION_LIMITS[current_section]
                ):
                    raise AssemblyError(f"Недопустимое значение .org: 0x{target:X}")

                self.cursors[current_section] = target
                self.section_max[current_section] = max(
                    self.section_max[current_section],
                    target,
                )
                continue

            if operation == ".ALIGN":
                if len(statement.operands) != 1:
                    raise AssemblyError(".align принимает один аргумент")

                expression = statement.operands[0].expression
                if expression is None:
                    raise AssemblyError("Некорректное значение .align")
                alignment = self._evaluate(expression)

                if (
                    not isinstance(alignment, int)
                    or alignment <= 0
                    or alignment & (alignment - 1)
                ):
                    raise AssemblyError(".align требует степень двойки")

                aligned = ((cursor + alignment - 1) // alignment) * alignment

                self.cursors[current_section] = aligned
                self.section_max[current_section] = max(
                    self.section_max[current_section],
                    aligned,
                )
                continue

            address = self.cursors[current_section]

            if operation in {".BYTE", ".WORD", ".PSTR"}:
                if current_section != ".DATA":
                    raise AssemblyError("Директивы данных должны находиться в .data")

                size = self._data_size(statement)

            else:
                if current_section != ".TEXT":
                    raise AssemblyError("Инструкции должны находиться в .text")

                _, _, _, _, size = self._instruction_layout(statement)

            self.locations.append((statement, current_section, address))

            self.cursors[current_section] += size

            if self.cursors[current_section] > SECTION_LIMITS[current_section]:
                raise AssemblyError(f"Переполнение секции {current_section}")

            self.section_max[current_section] = max(
                self.section_max[current_section],
                self.cursors[current_section],
            )

        # Проверка объявленных символов
        for key, name in self.globals.items():
            if key not in self.symbols:
                raise AssemblyError(f"Не определён глобальный символ: {name}")

        for key, name in self.externals.items():
            if key in self.symbols:
                raise AssemblyError(f"Локальный и внешний символ совпадают: {name}")

    def _encode_value(
        self,
        expression: ExpressionNode,
        width: int,
        section: str,
        offset: int,
        allow_relocation: bool = True,
    ) -> bytes:
        """Кодирует число или создаёт релокацию."""
        value = self._evaluate(
            expression,
            allow_relocation=allow_relocation,
        )

        if isinstance(value, RelocValue):
            if width != WORD_SIZE:
                raise AssemblyError(
                    "Релокации поддерживаются только для 32-битных значений"
                )

            self.relocations.append(
                Relocation(
                    section=section,
                    offset=offset,
                    symbol=value.symbol,
                    addend=value.addend,
                )
            )

            value = 0

        self._check_integer(value, width)

        mask = (1 << (width * 8)) - 1

        return (value & mask).to_bytes(
            width,
            byteorder="little",
        )

    def _encode_instruction(
        self,
        statement: Statement,
        section: str,
        address: int,
    ) -> bytes:
        """Кодирует одну инструкцию."""
        opcode, operands, degree, coefficients, _ = self._instruction_layout(statement)

        first = operands[0] if operands else EncodedOperand(AddressMode.NONE)
        second = operands[1] if len(operands) > 1 else EncodedOperand(AddressMode.NONE)

        def fields(item: EncodedOperand | None) -> tuple[int, int]:
            if item is None:
                return 7, 0

            return MODE_CODES[item.mode], item.register

        first_mode, first_reg = fields(first)
        second_mode, second_reg = fields(second)

        auxiliary = degree or 0

        header = (
            (int(opcode) << 24)
            | (first_mode << 21)
            | (first_reg << 18)
            | (second_mode << 15)
            | (second_reg << 12)
            | auxiliary
        )

        result = bytearray(header.to_bytes(WORD_SIZE, "little"))

        current_offset = address - SECTION_BASES[section] + WORD_SIZE

        # Дополнительные слова операндов
        for item in operands:
            if item.expression is None:
                continue

            result.extend(
                self._encode_value(
                    item.expression,
                    WORD_SIZE,
                    section,
                    current_offset,
                )
            )

            current_offset += WORD_SIZE

        # Коэффициенты POLY
        for coefficient in coefficients:
            if coefficient.expression is None:
                raise AssemblyError("Некорректный коэффициент POLY")

            value = self._evaluate(coefficient.expression)

            if not isinstance(value, int):
                raise AssemblyError("Коэффициенты POLY должны быть константами")

            result.extend(
                self._encode_value(
                    coefficient.expression,
                    WORD_SIZE,
                    section,
                    current_offset,
                    allow_relocation=False,
                )
            )

            current_offset += WORD_SIZE

        return bytes(result)

    def _encode_data(
        self,
        statement: Statement,
        section: str,
        address: int,
    ) -> bytes:
        """Кодирует данные."""
        result = bytearray()
        operation = statement.operation

        if operation == ".PSTR":
            value = statement.operands[0].string.encode("latin-1")
            result.append(len(value))
            result.extend(value)

        elif operation in {".BYTE", ".WORD"}:
            width = 1 if operation == ".BYTE" else WORD_SIZE

            for operand in statement.operands:
                if operand.expression is None:
                    raise AssemblyError("Ожидается выражение")

                offset = address - SECTION_BASES[section] + len(result)

                result.extend(
                    self._encode_value(
                        operand.expression,
                        width,
                        section,
                        offset,
                        allow_relocation=(width == WORD_SIZE),
                    )
                )

        return bytes(result)

    def _pass_two(self) -> ObjectModule:
        """Формирует машинный код и секции."""
        buffers = {}

        for name, base in SECTION_BASES.items():
            size = self.section_max[name] - base
            buffers[name] = bytearray(size)

        for statement, section, address in self.locations:
            operation = statement.operation
            if operation is None:
                raise AssemblyError("У строки отсутствует команда")

            offset = address - SECTION_BASES[section]

            if operation in {".BYTE", ".WORD", ".PSTR"}:
                code = self._encode_data(
                    statement,
                    section,
                    address,
                )

            else:
                code = self._encode_instruction(
                    statement,
                    section,
                    address,
                )

            end = offset + len(code)

            if end > len(buffers[section]):
                raise AssemblyError(f"Выход за границы секции: {statement.line}")

            buffers[section][offset:end] = code

            operands_text = ", ".join(operand.text for operand in statement.operands)

            mnemonic = operation

            if operands_text:
                mnemonic += " " + operands_text

            self.listing.append(f"{address:04X} - {code.hex().upper()} - {mnemonic}")

        sections = {
            name: ObjectSection(
                name=name,
                origin=base,
                data=bytes(buffers[name]),
            )
            for name, base in SECTION_BASES.items()
            if buffers[name]
        }

        symbols = {
            self.symbol_names[key]: {
                "section": self.symbol_sections[key],
                "address": address,
                "global": key in self.globals,
            }
            for key, address in self.symbols.items()
        }

        return ObjectModule(
            name=self.module_name,
            sections=sections,
            symbols=symbols,
            externals=list(self.externals.values()),
            relocations=self.relocations,
            listing=self.listing,
        )

    def assemble(self, source: str) -> ObjectModule:
        """Выполняет полную трансляцию модуля."""
        self._reset()

        prepared = Preprocessor().process(source)

        tokens = Lexer(prepared).tokenize()
        program = Parser(tokens).parse()

        self._pass_one(program)

        return self._pass_two()


def main() -> None:
    """Запускает ассемблер из командной строки."""
    parser = argparse.ArgumentParser(description="Ассемблер CISC-32")

    parser.add_argument("source", help="Исходный ASM-файл")
    parser.add_argument(
        "-o",
        "--output",
        default="module.o.json",
        help="Выходной объектный файл",
    )
    parser.add_argument(
        "--name",
        default=None,
        help="Имя объектного модуля",
    )

    args = parser.parse_args()

    source_path = Path(args.source)

    try:
        source = source_path.read_text(encoding="utf-8")

        assembler = Assembler(args.name or source_path.stem)

        module = assembler.assemble(source)
        module.write(args.output)

    except (OSError, AssemblyError, ValueError) as error:
        parser.exit(1, f"Ошибка трансляции: {error}\n")

    print(f"Создан объектный файл: {args.output}")

    for line in module.listing:
        print(line)


if __name__ == "__main__":
    main()
