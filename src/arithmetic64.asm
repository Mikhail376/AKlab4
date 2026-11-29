.section .text

.global _start

_start:
    MOV R0, [a_low]
    MOV R1, [b_low]

    MOV R5, R0
    MOV R6, R1

    ADD R0, R1

    MOV R7, R5
    AND R7, R6

    MOV R1, R5
    OR R1, R6

    MOV R2, R0
    NOT R2

    AND R1, R2
    OR R7, R1
    SHR R7, #31

    MOV R3, [a_high]
    MOV R4, [b_high]

    ADD R3, R4
    ADD R3, R7

    MOV [result_low], R0
    MOV [result_high], R3

    MOV R3, [result_high]
    CALL print_hex32

    MOV R0, #58
    OUT PORT[0x84], R0

    MOV R3, [result_low]
    CALL print_hex32

    MOV R0, #10
    OUT PORT[0x84], R0

    HALT


print_hex32:
    MOV R0, R3
    SHR R0, #28
    AND R0, #15
    MOV R1, #hex_digits
    ADD R1, R0
    LDB R0, [R1]
    OUT PORT[0x84], R0
    SHL R3, #4

    MOV R0, R3
    SHR R0, #28
    AND R0, #15
    MOV R1, #hex_digits
    ADD R1, R0
    LDB R0, [R1]
    OUT PORT[0x84], R0
    SHL R3, #4

    MOV R0, R3
    SHR R0, #28
    AND R0, #15
    MOV R1, #hex_digits
    ADD R1, R0
    LDB R0, [R1]
    OUT PORT[0x84], R0
    SHL R3, #4

    MOV R0, R3
    SHR R0, #28
    AND R0, #15
    MOV R1, #hex_digits
    ADD R1, R0
    LDB R0, [R1]
    OUT PORT[0x84], R0
    SHL R3, #4

    MOV R0, R3
    SHR R0, #28
    AND R0, #15
    MOV R1, #hex_digits
    ADD R1, R0
    LDB R0, [R1]
    OUT PORT[0x84], R0
    SHL R3, #4

    MOV R0, R3
    SHR R0, #28
    AND R0, #15
    MOV R1, #hex_digits
    ADD R1, R0
    LDB R0, [R1]
    OUT PORT[0x84], R0
    SHL R3, #4

    MOV R0, R3
    SHR R0, #28
    AND R0, #15
    MOV R1, #hex_digits
    ADD R1, R0
    LDB R0, [R1]
    OUT PORT[0x84], R0
    SHL R3, #4

    MOV R0, R3
    SHR R0, #28
    AND R0, #15
    MOV R1, #hex_digits
    ADD R1, R0
    LDB R0, [R1]
    OUT PORT[0x84], R0

    RET

hex_loop:
    MOV R0, R3
    SHR R0, R4
    AND R0, #15

    CMP R0, #10
    JN hex_digit

    ADD R0, #55
    JMP hex_output

hex_digit:
    ADD R0, #48

hex_output:
    OUT PORT[0x84], R0

    SUB R4, #4
    JN hex_done
    JMP hex_loop

hex_done:
    RET


.section .data

a_high:
    .word 1

a_low:
    .word -16

b_high:
    .word 2

b_low:
    .word 48

result_high:
    .word 0

result_low:
    .word 0

hex_digits:
    .byte 48, 49, 50, 51
    .byte 52, 53, 54, 55
    .byte 56, 57, 65, 66
    .byte 67, 68, 69, 70