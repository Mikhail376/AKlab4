
.section .TEXT

.global _start

_start:
    IN R0, PORT[0x80]
    OUT PORT[0x84], R0

    MOV R1, #321
    OUT PORT[0x84], R1

    HALT
