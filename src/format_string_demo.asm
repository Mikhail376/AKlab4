.equ INPUT_BUFFER, 0x5000
.equ INPUT_VECTOR, 1

.section .text

.global _start
.global input_handler
.extern format_string

_start:
    ; Сбросить счетчик принятых байтов.
    MOV R0, #0
    MOV [received_count], R0

    ; Разрешить прерывания.
    EI

; ------------------------------------------------------------
; Ожидание четырех байтов длины.
; ------------------------------------------------------------

wait_prefix:
    MOV R0, [received_count]
    CMP R0, #4
    JN wait_prefix

; ------------------------------------------------------------
; Прочитать длину входной строки.
; Формат: 4 байта little-endian.
; ------------------------------------------------------------

    MOV R1, #INPUT_BUFFER

    LDB R2, [R1]
    MOV R3, R2

    INC R1
    LDB R2, [R1]
    SHL R2, #8
    OR R3, R2

    INC R1
    LDB R2, [R1]
    SHL R2, #16
    OR R3, R2

    INC R1
    LDB R2, [R1]
    SHL R2, #24
    OR R3, R2

    MOV [input_length], R3

; ------------------------------------------------------------
; Дождаться получения всего содержимого.
; ------------------------------------------------------------

    MOV R4, R3
    ADD R4, #4
    MOV [expected_count], R4

wait_payload:
    MOV R0, [received_count]
    CMP R0, R4
    JN wait_payload

input_ready:
    MOV R0, #INPUT_BUFFER
    ADD R0, #4
    MOV R1, [input_length]
    CALL format_string
    HALT


; ============================================================
; Обработчик входного прерывания.
; ============================================================

input_handler:
    PUSH R0
    PUSH R1
    PUSH R2
    PUSH R3

    ; Получить один байт из входного порта.
    IN R0, PORT[0x80]

    ; Адрес следующей свободной ячейки.
    MOV R2, [received_count]
    MOV R1, #INPUT_BUFFER
    ADD R1, R2

    ; Сохранить полученный байт.
    STB [R1], R0

    ; Увеличить счетчик.
    INC R2
    MOV [received_count], R2

    POP R3
    POP R2
    POP R1
    POP R0

    IRET


.section .data

received_count:
    .word 0

input_length:
    .word 0

expected_count:
    .word 0