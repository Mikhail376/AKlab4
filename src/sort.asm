.equ MAX_ITEMS, 32
.equ ASCII_ZERO, 48
.equ ASCII_MINUS, 45
.equ ASCII_ONE, 49
.equ ASCII_COMMA, 44
.equ ASCII_SPACE, 32
.equ ASCII_NEWLINE, 10

.section .text

.global _start
.global input_handler

_start:
    EI

wait_input:
    MOV R0, [input_done]
    CMP R0, #0
    JZ wait_input

    MOV R0, [input_error]
    CMP R0, #0
    JNZ output_error

    MOV R2, [array_length]
    CMP R2, #0
    JZ output_start
    DEC R2

outer_loop:
    CMP R2, #0
    JZ output_start

    MOV R3, #numbers
    MOV R4, R2

inner_loop:
    CMP R4, #0
    JZ next_pass

    LDB R5, [R3]

    MOV R6, R3
    INC R6

    LDB R7, [R6]

    CMP R5, R7
    JZ no_swap
    JC swap_values
    JMP no_swap

swap_values:
    STB [R3], R7
    STB [R6], R5

no_swap:
    INC R3
    DEC R4
    JMP inner_loop

next_pass:
    DEC R2
    JMP outer_loop

output_start:
    MOV R1, #numbers
    MOV R2, [array_length]

output_loop:
    CMP R2, #0
    JZ output_newline

    LDB R5, [R1]
    CALL print_number

    INC R1
    DEC R2

    CMP R2, #0
    JZ output_newline

    MOV R0, #ASCII_COMMA
    OUT PORT[0x84], R0

    MOV R0, #ASCII_SPACE
    OUT PORT[0x84], R0

    JMP output_loop

print_number:
    PUSH R1

    MOV R0, R5
    MOV R1, #100
    DIV R0, R1
    MOV R6, R0

    MOV R0, R5
    MOV R1, #100
    MOD R0, R1
    MOV R7, R0

    MOV R1, #10
    MOV R0, R7
    DIV R0, R1
    MOV R3, R0

    MOV R0, R7
    MOV R1, #10
    MOD R0, R1
    MOV R7, R0

    CMP R6, #0
    JZ check_tens

    MOV R0, R6
    ADD R0, #ASCII_ZERO
    OUT PORT[0x84], R0

    MOV R0, R3
    ADD R0, #ASCII_ZERO
    OUT PORT[0x84], R0
    JMP output_units

check_tens:
    CMP R3, #0
    JZ output_units

    MOV R0, R3
    ADD R0, #ASCII_ZERO
    OUT PORT[0x84], R0

output_units:
    MOV R0, R7
    ADD R0, #ASCII_ZERO
    OUT PORT[0x84], R0

    POP R1
    RET

output_newline:
    MOV R0, #ASCII_NEWLINE
    OUT PORT[0x84], R0
    HALT

output_error:
    MOV R0, #ASCII_MINUS
    OUT PORT[0x84], R0
    MOV R0, #ASCII_ONE
    OUT PORT[0x84], R0
    MOV R0, #ASCII_NEWLINE
    OUT PORT[0x84], R0
    HALT

input_handler:
    PUSH R0
    PUSH R1
    PUSH R2

    IN R0, PORT[0x80]

    MOV R1, [length_received]
    CMP R1, #0
    JNZ store_number

    CMP R0, #33
    JC invalid_length

valid_length:
    MOV [array_length], R0
    MOV R1, #1
    MOV [length_received], R1

    CMP R0, #0
    JZ input_finished
    JMP handler_exit

invalid_length:
    MOV R1, #1
    MOV [input_error], R1
    MOV [input_done], R1
    JMP handler_exit

store_number:
    MOV R1, [input_index]
    MOV R2, #numbers
    ADD R2, R1
    STB [R2], R0

    INC R1
    MOV [input_index], R1

    MOV R2, [array_length]
    CMP R1, R2
    JZ input_finished
    JMP handler_exit

input_finished:
    MOV R1, #1
    MOV [input_done], R1

handler_exit:
    POP R2
    POP R1
    POP R0
    IRET

.section .data

.align 4
array_length:
    .word 0

length_received:
    .word 0

input_index:
    .word 0

input_done:
    .word 0

input_error:
    .word 0

numbers:
    .byte 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0
