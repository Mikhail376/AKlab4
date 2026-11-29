.section .text

.global _start
.global input_handler

_start:
    EI

wait_input:
    JMP wait_input


input_handler:
    PUSH R0

    IN R0, PORT[0x80]
    OUT PORT[0x84], R0

    POP R0
    IRET