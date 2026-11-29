.section .text
.global _start

_start:
    MOV R1, #2
    POLY R0, R1, 2, 1, 0, 16
    OUT PORT[0x84], R0
    HALT
