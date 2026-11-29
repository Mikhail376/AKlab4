.section .TEXT

.global _start
.extern calculate
.equ VALUE, 17

_start:
    MOV R0, #VALUE
    CALL calculate
    HALT
