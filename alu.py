"""Арифметико-логическое устройство CISC-32."""

from dataclasses import dataclass
from enum import StrEnum

WORD_BITS = 32
WORD_MASK = (1 << WORD_BITS) - 1
SIGN_BIT = 1 << (WORD_BITS - 1)


class ALUError(ValueError):
    """Ошибка выполнения операции."""


class ALUOp(StrEnum):
    ADD = "ADD"
    SUB = "SUB"
    MUL = "MUL"
    DIV = "DIV"
    MOD = "MOD"
    AND = "AND"
    OR = "OR"
    XOR = "XOR"
    NOT = "NOT"
    SHL = "SHL"
    SHR = "SHR"
    CMP = "CMP"


@dataclass(frozen=True)
class ALUResult:
    value: int
    zero: bool
    negative: bool
    carry: bool
    overflow: bool


def to_signed(value: int) -> int:
    """Преобразует значение в знаковое 32-битное число."""
    value &= WORD_MASK

    if value & SIGN_BIT:
        return value - (1 << WORD_BITS)

    return value


def _result(
    value: int,
    carry: bool = False,
    overflow: bool = False,
) -> ALUResult:
    """Формирует результат и флаги."""
    value &= WORD_MASK

    return ALUResult(
        value=value,
        zero=(value == 0),
        negative=bool(value & SIGN_BIT),
        carry=carry,
        overflow=overflow,
    )


def execute(
    operation: ALUOp | str,
    a: int,
    b: int = 0,
) -> ALUResult:
    """Выполняет операцию над двумя операндами."""

    try:
        op = ALUOp(operation.upper())
    except (AttributeError, ValueError) as error:
        raise ALUError(f"Неизвестная операция: {operation}") from error

    if not isinstance(a, int) or not isinstance(b, int):
        raise TypeError("Операнды должны быть целыми числами")

    a &= WORD_MASK
    b &= WORD_MASK

    if op is ALUOp.ADD:
        wide = a + b
        value = wide & WORD_MASK

        overflow = bool(~(a ^ b) & (a ^ value) & SIGN_BIT)

        return _result(
            value,
            carry=wide > WORD_MASK,
            overflow=overflow,
        )

    if op in (ALUOp.SUB, ALUOp.CMP):
        value = (a - b) & WORD_MASK

        overflow = bool((a ^ b) & (a ^ value) & SIGN_BIT)

        return _result(
            value,
            carry=a >= b,
            overflow=overflow,
        )

    if op is ALUOp.MUL:
        signed_product = to_signed(a) * to_signed(b)
        unsigned_product = a * b

        overflow = not (-(1 << 31) <= signed_product <= (1 << 31) - 1)

        return _result(
            signed_product,
            carry=unsigned_product > WORD_MASK,
            overflow=overflow,
        )

    if op in (ALUOp.DIV, ALUOp.MOD):
        dividend = to_signed(a)
        divisor = to_signed(b)

        if divisor == 0:
            raise ALUError("Деление на ноль")

        quotient = abs(dividend) // abs(divisor)

        if (dividend < 0) != (divisor < 0):
            quotient = -quotient

        remainder = dividend - quotient * divisor

        value = quotient if op is ALUOp.DIV else remainder

        if not -(1 << 31) <= value <= (1 << 31) - 1:
            raise ALUError("Результат не помещается в 32 бита")

        return _result(value)

    if op is ALUOp.AND:
        return _result(a & b)

    if op is ALUOp.OR:
        return _result(a | b)

    if op is ALUOp.XOR:
        return _result(a ^ b)

    if op is ALUOp.NOT:
        return _result(~a)

    if op is ALUOp.SHL:
        shift = b & 0x1F
        value = a << shift

        carry = bool(shift and (a >> (WORD_BITS - shift)) & 1)

        return _result(value, carry=carry)

    if op is ALUOp.SHR:
        shift = b & 0x1F
        value = a >> shift

        carry = bool(shift and (a >> (shift - 1)) & 1)

        return _result(value, carry=carry)

    raise ALUError(f"Неизвестная операция: {op}")
