"""Синтаксический анализатор ASM."""

from dataclasses import dataclass
from typing import ClassVar

from .lexer import Token


class ParserError(ValueError):
    """Ошибка синтаксического анализа."""


@dataclass(frozen=True)
class ExpressionNode:
    kind: str
    value: int | str | None = None
    left: "ExpressionNode | None" = None
    right: "ExpressionNode | None" = None


@dataclass(frozen=True)
class OperandNode:
    tokens: tuple[Token, ...]
    kind: str
    expression: ExpressionNode | None = None

    @property
    def text(self) -> str:
        """Возвращает исходное представление операнда."""
        return "".join(
            token.raw if token.kind == "STRING" and token.raw else token.value
            for token in self.tokens
        )

    @property
    def string(self) -> str:
        """Возвращает строковый литерал."""
        if len(self.tokens) != 1 or self.tokens[0].kind != "STRING":
            raise ParserError("Ожидается строковый литерал")

        return self.tokens[0].value


@dataclass(frozen=True)
class Statement:
    label: str | None
    operation: str | None
    operands: tuple[OperandNode, ...]
    line: int
    column: int = 1

    @property
    def is_directive(self) -> bool:
        """Проверяет, является ли запись директивой."""
        return self.operation is not None and self.operation.startswith(".")


@dataclass(frozen=True)
class Program:
    statements: tuple[Statement, ...]


class ExpressionParser:
    """Разбор арифметических выражений."""

    PRECEDENCE: ClassVar[dict[str, int]] = {
        "OROR": 1,
        "ANDAND": 2,
        "PIPE": 3,
        "CARET": 4,
        "AMP": 5,
        "EQEQ": 6,
        "NE": 6,
        "LESS": 6,
        "LE": 6,
        "GREATER": 6,
        "GE": 6,
        "LSHIFT": 7,
        "RSHIFT": 7,
        "PLUS": 8,
        "MINUS": 8,
        "STAR": 9,
        "SLASH": 9,
        "PERCENT": 9,
    }

    UNARY_OPERATORS: ClassVar[set[str]] = {
        "PLUS",
        "MINUS",
        "TILDE",
    }

    def __init__(self, tokens: tuple[Token, ...]) -> None:
        self.tokens = tokens
        self.position = 0

    def parse(self) -> ExpressionNode:
        """Разбирает выражение."""
        if not self.tokens:
            raise ParserError("Пустое выражение")

        result = self._parse_binary(1)

        if self.position != len(self.tokens):
            token = self.tokens[self.position]

            raise ParserError(
                f"Неожиданный токен '{token.value}', "
                f"строка {token.line}, столбец {token.column}"
            )

        return result

    def _current(self) -> Token | None:
        if self.position >= len(self.tokens):
            return None

        return self.tokens[self.position]

    def _parse_binary(self, min_precedence: int) -> ExpressionNode:
        """Разбирает бинарные операции."""
        left = self._parse_unary()

        while True:
            token = self._current()

            if token is None:
                break

            precedence = self.PRECEDENCE.get(token.kind, 0)

            if precedence < min_precedence:
                break

            self.position += 1

            right = self._parse_binary(precedence + 1)

            left = ExpressionNode(
                kind="binary",
                value=token.value,
                left=left,
                right=right,
            )

        return left

    def _parse_unary(self) -> ExpressionNode:
        """Разбирает унарные операции."""
        token = self._current()

        if token is None:
            raise ParserError("Ожидается операнд выражения")

        if token.kind in self.UNARY_OPERATORS:
            self.position += 1

            operand = self._parse_unary()

            return ExpressionNode(
                kind="unary",
                value=token.value,
                left=operand,
            )

        return self._parse_primary()

    def _parse_primary(self) -> ExpressionNode:
        """Разбирает число, символ или выражение в скобках."""
        token = self._current()

        if token is None:
            raise ParserError("Неожиданный конец выражения")

        if token.kind == "NUMBER":
            self.position += 1

            return ExpressionNode(
                kind="number",
                value=int(token.value.replace("_", ""), 0)
                if token.value.lower().startswith(("0x", "0b", "0o"))
                else int(token.value.replace("_", ""), 10),
            )

        if token.kind == "IDENT":
            self.position += 1

            return ExpressionNode(
                kind="symbol",
                value=token.value,
            )

        if token.kind == "LPAREN":
            self.position += 1

            expression = self._parse_binary(1)

            closing = self._current()

            if closing is None or closing.kind != "RPAREN":
                raise ParserError(f"Не закрыта скобка, строка {token.line}")

            self.position += 1
            return expression

        raise ParserError(
            f"Недопустимый элемент выражения '{token.value}', "
            f"строка {token.line}, столбец {token.column}"
        )


class Parser:
    """Преобразует токены в AST."""

    DIRECTIVE_ARITY: ClassVar[dict[str, tuple[int, int | None]]] = {
        ".SECTION": (1, 1),
        ".ORG": (1, 1),
        ".EQU": (2, 2),
        ".BYTE": (1, None),
        ".WORD": (1, None),
        ".PSTR": (1, 1),
        ".ALIGN": (1, 1),
        ".GLOBAL": (1, None),
        ".EXTERN": (1, None),
    }

    SPECIAL_REGISTERS: ClassVar[set[str]] = {"PC", "SP", "FLAGS"}

    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens

    def parse(self) -> Program:
        """Формирует AST программы."""
        statements: list[Statement] = []
        current_line: list[Token] = []

        for token in self.tokens:
            if token.kind == "NEWLINE":
                if current_line:
                    statements.append(self._parse_line(current_line))
                    current_line = []
            else:
                current_line.append(token)

        if current_line:
            statements.append(self._parse_line(current_line))

        return Program(tuple(statements))

    def _parse_line(self, tokens: list[Token]) -> Statement:
        """Разбирает одну строку."""
        line = tokens[0].line
        column = tokens[0].column

        label = None
        position = 0

        if len(tokens) >= 2 and tokens[0].kind == "IDENT" and tokens[1].kind == "COLON":
            label = tokens[0].value
            position = 2

        if position == len(tokens):
            return Statement(
                label=label,
                operation=None,
                operands=(),
                line=line,
                column=column,
            )

        operation_token = tokens[position]

        if operation_token.kind != "IDENT":
            raise ParserError(f"Ожидается команда или директива, строка {line}")

        operation = operation_token.value.upper()
        position += 1

        operands = self._split_operands(
            tokens[position:],
        )

        self._validate_operation(operation, operands, line)

        return Statement(
            label=label,
            operation=operation,
            operands=tuple(operands),
            line=line,
            column=column,
        )

    def _split_operands(
        self,
        tokens: list[Token],
    ) -> list[OperandNode]:
        """Разделяет операнды по запятым."""
        if not tokens:
            return []

        result: list[OperandNode] = []
        current: list[Token] = []
        stack: list[str] = []

        pairs = {
            "LBRACKET": "RBRACKET",
            "LPAREN": "RPAREN",
        }

        closing = {
            "RBRACKET",
            "RPAREN",
        }

        for token in tokens:
            if token.kind in pairs:
                stack.append(pairs[token.kind])

            elif token.kind in closing:
                if not stack or stack[-1] != token.kind:
                    raise ParserError(
                        f"Лишняя или неверная скобка, строка {token.line}"
                    )

                stack.pop()

            if token.kind == "COMMA" and not stack:
                if not current:
                    raise ParserError(f"Пустой операнд, строка {token.line}")

                result.append(self._make_operand(tuple(current)))

                current = []
                continue

            current.append(token)

        if stack:
            token = tokens[-1]

            raise ParserError(f"Незакрытая скобка, строка {token.line}")

        if not current:
            token = tokens[-1]

            raise ParserError(f"Пустой последний операнд, строка {token.line}")

        result.append(self._make_operand(tuple(current)))

        return result

    def _make_operand(
        self,
        tokens: tuple[Token, ...],
    ) -> OperandNode:
        """Определяет тип операнда."""
        if not tokens:
            raise ParserError("Пустой операнд")

        if len(tokens) == 1 and tokens[0].kind == "STRING":
            return OperandNode(tokens, "string")

        # Непосредственная адресация
        if tokens[0].kind == "HASH":
            expression = ExpressionParser(tokens[1:]).parse()

            return OperandNode(
                tokens,
                "immediate",
                expression,
            )

        # Портовая адресация
        if (
            len(tokens) >= 4
            and tokens[0].kind == "IDENT"
            and tokens[0].value.upper() == "PORT"
            and tokens[1].kind == "LBRACKET"
            and tokens[-1].kind == "RBRACKET"
        ):
            expression = ExpressionParser(tokens[2:-1]).parse()

            return OperandNode(
                tokens,
                "port",
                expression,
            )

        # Прямая и косвенная адресация
        if tokens[0].kind == "LBRACKET" and tokens[-1].kind == "RBRACKET":
            expression = ExpressionParser(tokens[1:-1]).parse()

            return OperandNode(
                tokens,
                "memory",
                expression,
            )

        # Регистровая адресация
        if len(tokens) == 1 and tokens[0].kind == "IDENT":
            name = tokens[0].value.upper()

            if len(name) == 2 and name[0] == "R" and name[1] in "01234567":
                return OperandNode(tokens, "register")

            if name in self.SPECIAL_REGISTERS:
                return OperandNode(tokens, "special")

        expression = ExpressionParser(tokens).parse()

        return OperandNode(
            tokens,
            "expression",
            expression,
        )

    def _validate_operation(
        self,
        operation: str,
        operands: list[OperandNode],
        line: int,
    ) -> None:
        """Проверяет директивы и их операнды."""
        if operation not in self.DIRECTIVE_ARITY:
            return

        minimum, maximum = self.DIRECTIVE_ARITY[operation]
        count = len(operands)

        if count < minimum or (maximum is not None and count > maximum):
            raise ParserError(f"{operation}: неверное число операндов, строка {line}")

        if operation == ".PSTR" and operands[0].kind != "string":
            raise ParserError(f".pstr ожидает строковый литерал, строка {line}")

        if operation in {".BYTE", ".WORD", ".ORG", ".ALIGN"}:
            for operand in operands:
                if operand.expression is None:
                    raise ParserError(
                        f"{operation}: ожидается выражение, строка {line}"
                    )

        if operation == ".EQU" and operands[0].kind != "expression":
            raise ParserError(f".equ: ожидается имя константы, строка {line}")


if __name__ == "__main__":
    import sys
    from pathlib import Path

    source = Path(sys.argv[1]).read_text(encoding="utf-8")

    from .lexer import Lexer

    tokens = Lexer(source).tokenize()
    program = Parser(tokens).parse()

    for statement in program.statements:
        print(statement)
