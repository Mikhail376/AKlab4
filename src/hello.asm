.section .text

.global _start

_start:
    MOV R1, #message
    LDB R2, [R1]
    INC R1

print_loop:
    CMP R2, #0
    JZ done

    LDB R0, [R1]
    OUT PORT[0x84], R0

    INC R1
    DEC R2
    JMP print_loop

done:
    HALT


.section .data

message:
    .pstr "Hello, World!"