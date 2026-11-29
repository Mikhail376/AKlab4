"""Регистры процессора CISC-32."""

WORD_MASK = 0xFFFFFFFF
REGISTER_COUNT = 8

FLAG_Z = 1 << 0
FLAG_N = 1 << 1
FLAG_C = 1 << 2
FLAG_V = 1 << 3
FLAG_IE = 1 << 4


class RegisterError(ValueError):
    """Ошибка обращения к регистру."""


class Registers:
    def __init__(self) -> None:
        self.general = [0] * REGISTER_COUNT

        self.pc = 0x0100
        self.sp = 0x10000
        self.flags = 0

    def read(self, index: int) -> int:
        """Читает регистр общего назначения."""
        self._check_index(index)
        return self.general[index]

    def write(self, index: int, value: int) -> None:
        """Записывает значение в регистр."""
        self._check_index(index)

        if not isinstance(value, int):
            raise TypeError("Значение регистра должно быть целым числом")

        self.general[index] = value & WORD_MASK

    @staticmethod
    def _check_index(index: int) -> None:
        if not isinstance(index, int) or not 0 <= index < REGISTER_COUNT:
            raise RegisterError(f"Несуществующий регистр: R{index}")

    @property
    def interrupt_enabled(self) -> bool:
        """Проверяет разрешение прерываний."""
        return bool(self.flags & FLAG_IE)

    def set_interrupts(self, enabled: bool) -> None:
        """Разрешает или запрещает прерывания."""
        if enabled:
            self.flags |= FLAG_IE
        else:
            self.flags &= ~FLAG_IE

    def set_alu_flags(
        self,
        *,
        zero: bool,
        negative: bool,
        carry: bool,
        overflow: bool,
    ) -> None:
        """Обновляет арифметические флаги."""
        ie = self.flags & FLAG_IE
        self.flags = ie

        if zero:
            self.flags |= FLAG_Z

        if negative:
            self.flags |= FLAG_N

        if carry:
            self.flags |= FLAG_C

        if overflow:
            self.flags |= FLAG_V

    def reset(self) -> None:
        """Сбрасывает регистры процессора."""
        self.general[:] = [0] * REGISTER_COUNT

        self.pc = 0x0100
        self.sp = 0x10000
        self.flags = 0
