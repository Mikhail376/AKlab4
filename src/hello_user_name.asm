.section .text

.global _start
.global input_handler

_start:
    EI

    MOV R1, #prompt
    LDB R2, [R1]
    INC R1

print_prompt:
    CMP R2, #0
    JZ wait_input

    LDB R0, [R1]
    OUT PORT[0x84], R0

    INC R1
    DEC R2
    JMP print_prompt

wait_input:
    MOV R0, [input_done]
    CMP R0, #0
    JZ wait_input

    MOV R1, #greeting
    LDB R2, [R1]
    INC R1

print_greeting:
    CMP R2, #0
    JZ print_name_start

    LDB R0, [R1]
    OUT PORT[0x84], R0

    INC R1
    DEC R2
    JMP print_greeting

print_name_start:
    MOV R1, #name_buffer
    LDB R2, [R1]
    INC R1

print_name:
    CMP R2, #0
    JZ print_suffix_start

    LDB R0, [R1]
    OUT PORT[0x84], R0

    INC R1
    DEC R2
    JMP print_name

print_suffix_start:
    MOV R1, #suffix
    LDB R2, [R1]
    INC R1

print_suffix:
    CMP R2, #0
    JZ done

    LDB R0, [R1]
    OUT PORT[0x84], R0

    INC R1
    DEC R2
    JMP print_suffix

done:
    HALT

input_handler:
    PUSH R0
    PUSH R1
    PUSH R2

    IN R0, PORT[0x80]

    CMP R0, #10
    JZ input_finished

    MOV R1, #name_buffer
    LDB R2, [R1]

    CMP R2, #64
    JZ handler_exit

    INC R1
    ADD R1, R2
    STB [R1], R0

    MOV R1, #name_buffer
    LDB R2, [R1]
    INC R2
    STB [R1], R2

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

prompt:
    .pstr "What is your name?\n"

greeting:
    .pstr "Hello, "

suffix:
    .pstr "!"

name_buffer:
    .byte 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0

.align 4

input_done:
    .word 0
