"""Лексический анализатор ASM."""

import ast
import re
from dataclasses import dataclass
from typing import ClassVar


class LexerError(ValueError):
    """Ошибка лексического анализа."""


@dataclass(frozen=True)
class Token:
    kind: str
    value: str
    line: int
    column: int
    raw: str | None = None


class Lexer:
    SYMBOLS: ClassVar[dict[str, str]] = {
        ",": "COMMA",
        ":": "COLON",
        "[": "LBRACKET",
        "]": "RBRACKET",
        "(": "LPAREN",
        ")": "RPAREN",
        "#": "HASH",
        "+": "PLUS",
        "-": "MINUS",
        "*": "STAR",
        "/": "SLASH",
        "%": "PERCENT",
        "&": "AMP",
        "|": "PIPE",
        "^": "CARET",
        "~": "TILDE",
        "=": "EQUAL",
        "!": "BANG",
        "<": "LESS",
        ">": "GREATER",
        "\\": "BACKSLASH",
    }

    MULTI_SYMBOLS: ClassVar[dict[str, str]] = {
        "<<": "LSHIFT",
        ">>": "RSHIFT",
        "==": "EQEQ",
        "!=": "NE",
        "<=": "LE",
        ">=": "GE",
        "&&": "ANDAND",
        "||": "OROR",
    }

    NUMBER_PATTERN = re.compile(
        r"0[xX][0-9a-fA-F](?:_?[0-9a-fA-F])*"
        r"|0[bB][01](?:_?[01])*"
        r"|0[oO][0-7](?:_?[0-7])*"
        r"|[0-9](?:_?[0-9])*"
    )

    IDENTIFIER_PATTERN = re.compile(
        r"[A-Za-z_$][A-Za-z0-9_.$]*"
        r"|\.[A-Za-z_][A-Za-z0-9_.$]*"
    )

    def __init__(self, source: str) -> None:
        self.source = source
        self.tokens: list[Token] = []

    def tokenize(self) -> list[Token]:
        """Разбивает исходный текст на токены."""
        if not isinstance(self.source, str):
            raise TypeError("Исходный код должен быть строкой")

        self.tokens = []

        for line_number, line in enumerate(
            self.source.splitlines(),
            start=1,
        ):
            self._tokenize_line(line, line_number)

            self.tokens.append(
                Token(
                    kind="NEWLINE",
                    value="\n",
                    line=line_number,
                    column=len(line) + 1,
                )
            )

        return self.tokens

    def _tokenize_line(
        self,
        line: str,
        line_number: int,
    ) -> None:
        """Обрабатывает одну строку."""
        position = 0

        while position < len(line):
            char = line[position]

            if char.isspace():
                position += 1
                continue

            if char == ";":
                break

            if char in {"'", '"'}:
                token, position = self._read_string(
                    line,
                    position,
                    line_number,
                )
                self.tokens.append(token)
                continue

            multi = self._read_multi_symbol(
                line,
                position,
                line_number,
            )

            if multi is not None:
                token, position = multi
                self.tokens.append(token)
                continue

            if char in self.SYMBOLS:
                self.tokens.append(
                    Token(
                        kind=self.SYMBOLS[char],
                        value=char,
                        line=line_number,
                        column=position + 1,
                    )
                )
                position += 1
                continue

            if char.isdigit():
                token, position = self._read_number(
                    line,
                    position,
                    line_number,
                )
                self.tokens.append(token)
                continue

            if char.isalpha() or char in "_.$":
                token, position = self._read_identifier(
                    line,
                    position,
                    line_number,
                )
                self.tokens.append(token)
                continue

            raise LexerError(
                f"Недопустимый символ '{char}', "
                f"строка {line_number}, "
                f"столбец {position + 1}"
            )

    def _read_multi_symbol(
        self,
        line: str,
        position: int,
        line_number: int,
    ) -> tuple[Token, int] | None:
        """Распознаёт составные операторы."""
        for symbol, kind in self.MULTI_SYMBOLS.items():
            if line.startswith(symbol, position):
                token = Token(
                    kind=kind,
                    value=symbol,
                    line=line_number,
                    column=position + 1,
                )

                return token, position + len(symbol)

        return None

    def _read_string(
        self,
        line: str,
        position: int,
        line_number: int,
    ) -> tuple[Token, int]:
        """Читает строковый литерал."""
        start = position
        quote = line[position]
        position += 1

        escaped = False

        while position < len(line):
            char = line[position]

            if char == quote and not escaped:
                position += 1
                raw = line[start:position]

                try:
                    value = ast.literal_eval(raw)
                except (SyntaxError, ValueError) as error:
                    raise LexerError(
                        f"Некорректная строка, строка {line_number}"
                    ) from error

                if not isinstance(value, str):
                    raise LexerError("Ожидается строка")

                return (
                    Token(
                        kind="STRING",
                        value=value,
                        line=line_number,
                        column=start + 1,
                        raw=raw,
                    ),
                    position,
                )

            escaped = char == "\\" and not escaped

            position += 1

        raise LexerError(f"Незакрытая строка, строка {line_number}")

    def _read_number(
        self,
        line: str,
        position: int,
        line_number: int,
    ) -> tuple[Token, int]:
        """Читает числовой литерал."""
        match = self.NUMBER_PATTERN.match(line, position)

        if match is None:
            raise LexerError(f"Некорректное число, строка {line_number}")

        value = match.group()
        end = match.end()

        if end < len(line):
            next_char = line[end]

            if next_char.isalnum() or next_char == "_":
                raise LexerError(
                    f"Некорректное число '{line[position : end + 1]}', "
                    f"строка {line_number}"
                )

        return (
            Token(
                kind="NUMBER",
                value=value,
                line=line_number,
                column=position + 1,
            ),
            end,
        )

    def _read_identifier(
        self,
        line: str,
        position: int,
        line_number: int,
    ) -> tuple[Token, int]:
        """Читает имя команды, регистра или метки."""
        match = self.IDENTIFIER_PATTERN.match(line, position)

        if match is None:
            raise LexerError(f"Некорректный идентификатор, строка {line_number}")

        value = match.group()

        return (
            Token(
                kind="IDENT",
                value=value,
                line=line_number,
                column=position + 1,
            ),
            match.end(),
        )
