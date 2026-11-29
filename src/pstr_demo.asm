
.section .TEXT

.global _start
.global pstr_length
.global pstr_copy
.global pstr_equal
.global pstr_concat
.global pstr_print

_start:
    ; Проверяем длину строки
    MOV R0, #source
    CALL pstr_length
    MOV [length_result], R0

    ; Копируем строку
    MOV R0, #copy_buffer
    MOV R1, #source
    CALL pstr_copy

    ; Проверяем равенство строк
    MOV R0, #copy_buffer
    MOV R1, #source
    CALL pstr_equal
    MOV [equal_result], R0

    ; Проверяем неравные строки
    MOV R0, #copy_buffer
    MOV R1, #other
    CALL pstr_equal
    MOV [different_result], R0

    ; Добавляем суффикс
    MOV R0, #copy_buffer
    MOV R1, #suffix
    CALL pstr_concat
    MOV [concat_result], R0

    ; Выводим результат
    MOV R0, #copy_buffer
    CALL pstr_print

    HALT


; R0 = адрес строки
; R0 = длина строки
pstr_length:
    LDB R0, [R0]
    RET


; R0 = адрес назначения
; R1 = адрес источника
pstr_copy:
    PUSH R2
    PUSH R3
    PUSH R4
    PUSH R5

    MOV R2, R0
    MOV R3, R1

    LDB R4, [R3]
    STB [R2], R4

    INC R2
    INC R3

pstr_copy_loop:
    CMP R4, #0
    JZ pstr_copy_done

    LDB R5, [R3]
    STB [R2], R5

    INC R2
    INC R3
    DEC R4

    JMP pstr_copy_loop

pstr_copy_done:
    POP R5
    POP R4
    POP R3
    POP R2
    RET


; R0 = первая строка
; R1 = вторая строка
; R0 = 1, если строки равны, иначе 0
pstr_equal:
    PUSH R2
    PUSH R3
    PUSH R4
    PUSH R5
    PUSH R6
    PUSH R7

    MOV R2, R0
    MOV R3, R1

    LDB R4, [R2]
    LDB R5, [R3]

    CMP R4, R5
    JNZ pstr_not_equal

    INC R2
    INC R3

pstr_equal_loop:
    CMP R4, #0
    JZ pstr_equal_yes

    LDB R6, [R2]
    LDB R7, [R3]

    CMP R6, R7
    JNZ pstr_not_equal

    INC R2
    INC R3
    DEC R4

    JMP pstr_equal_loop

pstr_equal_yes:
    MOV R0, #1
    JMP pstr_equal_done

pstr_not_equal:
    MOV R0, #0

pstr_equal_done:
    POP R7
    POP R6
    POP R5
    POP R4
    POP R3
    POP R2
    RET


; R0 = адрес строки назначения
; R1 = адрес добавляемой строки
; R0 = 1 при успехе, 0 при переполнении
pstr_concat:
    PUSH R2
    PUSH R3
    PUSH R4
    PUSH R5
    PUSH R6
    PUSH R7

    MOV R2, R0
    MOV R3, R1

    LDB R4, [R2]
    LDB R5, [R3]

    MOV R7, R5
    MOV R6, R4
    ADD R6, R7

    ; Максимальная длина Pascal-строки — 255
    CMP R6, #256
    JC pstr_concat_overflow

    INC R2
    ADD R2, R4
    INC R3

pstr_concat_loop:
    CMP R5, #0
    JZ pstr_concat_update_length

    LDB R6, [R3]
    STB [R2], R6

    INC R2
    INC R3
    DEC R5

    JMP pstr_concat_loop

pstr_concat_update_length:
    ADD R4, R7
    STB [R0], R4

    MOV R0, #1
    JMP pstr_concat_done

pstr_concat_overflow:
    MOV R0, #0

pstr_concat_done:
    POP R7
    POP R6
    POP R5
    POP R4
    POP R3
    POP R2
    RET


; R0 = адрес Pascal-строки
pstr_print:
    PUSH R2
    PUSH R3
    PUSH R4

    MOV R2, R0
    LDB R3, [R2]

    INC R2

pstr_print_loop:
    CMP R3, #0
    JZ pstr_print_done

    LDB R4, [R2]
    OUT PORT[0x84], R4

    INC R2
    DEC R3

    JMP pstr_print_loop

pstr_print_done:
    POP R4
    POP R3
    POP R2
    RET


.section .DATA

source:
    .pstr "HELLO"

other:
    .pstr "WORLD"

suffix:
    .pstr "!"

copy_buffer:
    .byte 0, 0, 0, 0, 0, 0, 0, 0

.align 4

length_result:
    .word 0

equal_result:
    .word 0

different_result:
    .word 0

concat_result:
    .word 0