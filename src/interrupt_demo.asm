
.section .TEXT

.global _start
.global input_handler

_start:
    MOV R1, #7
    CMP R1, #7
    MOV R0, #123
    EI

wait_input:
    JMP wait_input

input_handler:
    PUSH R0
    IN R0, PORT[0x80]
    OUT PORT[0x84], R0
    EI
    NOP
    NOP
    NOP
    NOP
    POP R0
    IRET
