
.section .TEXT

.global _start
.global input_handler
.extern calculate

_start:
    EI

wait_input:
    MOV R0, [input_done]
    CMP R0, #1
    JNZ wait_input

    DI

    ; Собираем 32-битное число
    MOV R2, #input_bytes

    LDB R0, [R2]
    INC R2

    LDB R1, [R2]
    SHL R1, #8
    OR R0, R1
    INC R2

    LDB R1, [R2]
    SHL R1, #16
    OR R0, R1
    INC R2

    LDB R1, [R2]
    SHL R1, #24
    OR R0, R1

    CALL calculate

    ; Выводим результат
    OUT PORT[0x84], R0
    HALT


input_handler:
    PUSH R1
    PUSH R2
    PUSH R3

    IN R1, PORT[0x80]

    MOV R2, [input_count]
    MOV R3, #input_bytes
    ADD R3, R2

    STB [R3], R1

    INC R2
    MOV [input_count], R2

    CMP R2, #4
    JNZ input_handler_done

    MOV R2, #1
    MOV [input_done], R2

input_handler_done:
    POP R3
    POP R2
    POP R1
    IRET


.section .DATA

input_bytes:
    .byte 0, 0, 0, 0

.align 4

input_count:
    .word 0

input_done:
    .word 0
