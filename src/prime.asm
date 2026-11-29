
.section .TEXT

.global calculate
.global is_prime

calculate:
is_prime:
    ; Проверяем область допустимых значений
    CMP R0, #0
    JN invalid_number
    JZ invalid_number

    CMP R0, #1
    JZ not_prime

    MOV R1, #2

check_divisor:
    ; Проверяем, не превысил ли делитель квадратный корень
    MOV R2, R0
    DIV R2, R1

    CMP R1, R2
    JN check_remainder
    JZ check_remainder
    JMP prime

check_remainder:
    MOV R3, R0
    MOD R3, R1

    CMP R3, #0
    JZ not_prime

    INC R1
    JMP check_divisor

prime:
    MOV R0, #1
    RET

not_prime:
    MOV R0, #0
    RET

invalid_number:
    MOV R0, #-1
    RET
