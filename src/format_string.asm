.section .text

.global format_string

format_string:
    MOV [input_ptr], R0
    MOV [input_size], R1

    MOV R5, #0
    MOV [format_error_flag], R5

    MOV R6, R0
    ADD R6, R1
    MOV [input_end], R6

    MOV R2, #0
    MOV R3, #0
    MOV R4, #0

find_end:
    CMP R2, R1
    JZ end_without_newline

    MOV R6, R0
    ADD R6, R2
    LDB R7, [R6]

    CMP R7, #10
    JZ end_with_newline

    INC R2
    CMP R2, #32
    JN find_end
    JZ find_end

    JMP format_too_long

end_with_newline:
    MOV R6, R0
    ADD R6, R2
    INC R6
    MOV [input_cursor], R6
    MOV [remaining_ptr], R6

    MOV R7, [input_size]
    MOV R5, R2
    INC R5
    SUB R7, R5
    MOV [remaining_length], R7

    MOV R5, #1
    MOV [format_has_newline], R5
    MOV [format_length], R2

    MOV R1, R2
    JMP scan_start

end_without_newline:
    MOV R6, R0
    ADD R6, R2
    MOV [input_cursor], R6
    MOV [remaining_ptr], R6

    MOV R7, #0
    MOV [remaining_length], R7
    MOV [format_has_newline], R7
    MOV [format_length], R2

    MOV R1, R2
    JMP scan_start

scan_start:
    MOV R2, #0
    JMP scan_format

scan_format:
    CMP R2, R1
    JZ scan_done

    MOV R6, R0
    ADD R6, R2
    LDB R7, [R6]

    CMP R7, #37
    JZ spec_start

    INC R2
    JMP scan_format

spec_start:
    MOV R5, R2
    INC R2

    CMP R2, R1
    JZ invalid_spec

    MOV R6, R0
    ADD R6, R2
    LDB R7, [R6]

    CMP R7, #37
    JZ scan_escaped_percent

    CMP R7, #45
    JNZ width_scan

    INC R2

width_scan:
    CMP R2, R1
    JZ invalid_spec

    MOV R6, R0
    ADD R6, R2
    LDB R7, [R6]

    CMP R7, #48
    JN spec_end

    CMP R7, #58
    JN scan_width_digit

    JMP spec_end

scan_width_digit:
    INC R2
    JMP width_scan

spec_end:
    CMP R7, #100
    JZ valid_spec
    JMP invalid_spec

scan_escaped_percent:
    INC R2
    JMP scan_format

invalid_spec:
    MOV R6, #1
    MOV [format_error_flag], R6
    MOV R2, R5
    INC R2
    JMP scan_format

valid_spec:
    INC R3
    INC R2
    JMP scan_format

scan_done:
    MOV [placeholder_count], R3
    MOV [format_length], R1

    CMP R3, #0
    JZ format_without_numbers

    MOV R5, [format_has_newline]
    CMP R5, #0
    JZ missing_input

    CALL parse_numbers
    CMP R0, #0
    JNZ parse_failed

    MOV R5, [format_error_flag]
    CMP R5, #0
    JNZ format_error

    CALL build_output
    MOV R0, #0
    MOV R1, [output_length]
    MOV R2, [placeholder_count]
    MOV R3, [remaining_ptr]
    MOV R4, [remaining_length]
    RET

parse_failed:
    MOV R1, #0
    MOV R2, [placeholder_count]
    RET

format_without_numbers:
    CALL build_output
    MOV R0, #0
    MOV R1, [output_length]
    MOV R2, #0
    MOV R3, [remaining_ptr]
    MOV R4, [remaining_length]
    RET

format_error:
    MOV R0, #-1
    MOV R1, #0
    MOV R2, [placeholder_count]
    MOV R3, [remaining_ptr]
    MOV R4, [remaining_length]
    RET

missing_input:
    MOV R0, #-1
    MOV R1, #0
    MOV R2, [placeholder_count]
    MOV R3, [input_ptr]
    MOV R4, [input_size]
    RET

format_too_long:
    MOV R0, #-1
    MOV R1, #0
    MOV R2, #0

    MOV R3, [input_ptr]
    ADD R3, #33

    MOV R4, [input_size]
    SUB R4, #33
    RET

parse_numbers:
    MOV R5, [input_cursor]
    MOV R6, #1

count_lines:
    CMP R5, [input_end]
    JZ count_lines_done

    LDB R7, [R5]
    CMP R7, #10
    JNZ count_next
    INC R6

count_next:
    INC R5
    JMP count_lines

count_lines_done:
    CMP R6, [placeholder_count]
    JN missing_input

    MOV R5, #0
    MOV [number_index], R5

parse_next:
    MOV R5, [number_index]
    CMP R5, [placeholder_count]
    JZ parse_success

    MOV R1, [input_cursor]
    MOV [line_start], R1
    MOV R2, [input_end]

find_line_end:
    CMP R1, R2
    JZ line_found

    LDB R0, [R1]
    CMP R0, #10
    JZ line_found

    INC R1
    JMP find_line_end

line_found:
    MOV [line_end], R1
    MOV R2, R1
    MOV R1, [line_start]

    MOV R3, #0
    MOV R4, #0
    MOV R6, #0

    CMP R1, R2
    JZ no_digits

    LDB R0, [R1]
    CMP R0, #45
    JZ negative_sign

    CMP R0, #43
    JZ positive_sign

    JMP digit_loop

negative_sign:
    MOV R4, #1
    INC R1
    JMP digit_loop

positive_sign:
    INC R1

digit_loop:
    CMP R1, R2
    JZ digits_done

    LDB R0, [R1]

    CMP R0, #48
    JN digits_done

    CMP R0, #58
    JN digit_found

    JMP digits_done

digit_found:
    INC R1
    SUB R0, #48
    MOV R7, R0

    CMP R3, #-214748364
    JN number_overflow
    JNZ accumulate_digit

    CMP R4, #0
    JNZ negative_limit

    CMP R7, #8
    JN accumulate_digit
    JMP number_overflow

negative_limit:
    CMP R7, #9
    JN accumulate_digit
    JMP number_overflow

accumulate_digit:
    MUL R3, #10
    SUB R3, R7

    INC R6
    JMP digit_loop

digits_done:
    CMP R6, #0
    JZ no_digits

    CMP R1, R2
    JN invalid_character

    JMP valid_number

no_digits:
    CMP R1, R2
    JN invalid_character

    MOV R1, R2
    CMP R1, [input_end]
    JZ parse_error
    INC R1
    JMP parse_error

invalid_character:
    INC R1
    JMP parse_error

valid_number:
    CMP R4, #0
    JNZ save_number

    NEG R3

save_number:
    MOV R5, #numbers
    MOV R6, [number_index]
    SHL R6, #2
    ADD R5, R6
    MOV [R5], R3

    MOV R6, [number_index]
    INC R6
    MOV [number_index], R6

    MOV R1, [line_end]
    CMP R1, [input_end]
    JZ cursor_ready
    INC R1

cursor_ready:
    MOV [input_cursor], R1
    JMP parse_next

parse_success:
    MOV R0, #0
    MOV R3, [input_cursor]
    MOV R4, [input_end]
    SUB R4, R3

    MOV [remaining_ptr], R3
    MOV [remaining_length], R4
    RET

number_overflow:
    JMP parse_error

parse_error:
    MOV R0, #-1
    MOV R3, R1
    MOV R4, [input_end]
    SUB R4, R3

    MOV [remaining_ptr], R3
    MOV [remaining_length], R4
    RET

build_output:
    MOV R0, #0
    MOV [format_pos], R0
    MOV [output_length], R0
    MOV [number_index], R0

build_loop:
    MOV R1, [format_pos]
    CMP R1, [format_length]
    JZ build_done

    MOV R5, [input_ptr]
    ADD R5, R1
    LDB R0, [R5]

    CMP R0, #37
    JZ build_percent

    CALL emit_char
    MOV R1, [format_pos]
    INC R1
    MOV [format_pos], R1
    JMP build_loop

build_percent:
    MOV R5, [placeholder_count]
    CMP R5, #0
    JZ build_literal_percent

    MOV R1, [format_pos]
    INC R1
    MOV R5, [input_ptr]
    ADD R5, R1
    LDB R0, [R5]

    CMP R0, #37
    JZ build_escaped_percent

    MOV R6, #0
    MOV [left_flag], R6
    MOV [zero_flag], R6
    MOV [field_width], R6

    CMP R0, #45
    JNZ width_start

    MOV R6, #1
    MOV [left_flag], R6
    INC R1

width_start:
    MOV R5, [input_ptr]
    ADD R5, R1
    LDB R0, [R5]

    CMP R0, #48
    JNZ width_loop

    MOV R6, #1
    MOV [zero_flag], R6

width_loop:
    MOV R5, [input_ptr]
    ADD R5, R1
    LDB R0, [R5]

    CMP R0, #48
    JN width_done

    CMP R0, #58
    JN output_width_digit

    JMP width_done

output_width_digit:
    SUB R0, #48

    MOV R7, [field_width]
    MUL R7, #10
    ADD R7, R0
    MOV [field_width], R7

    INC R1
    JMP width_loop

width_done:
    INC R1
    MOV [format_pos], R1

    CALL format_number
    JMP build_loop

build_escaped_percent:
    MOV R0, #37
    CALL emit_char

    MOV R1, [format_pos]
    ADD R1, #2
    MOV [format_pos], R1
    JMP build_loop

build_literal_percent:
    MOV R0, #37
    CALL emit_char

    MOV R1, [format_pos]
    INC R1
    MOV [format_pos], R1
    JMP build_loop

build_done:
    RET

format_number:
    MOV R5, #numbers
    MOV R6, [number_index]
    SHL R6, #2
    ADD R5, R6
    MOV R2, [R5]

    MOV R6, [number_index]
    INC R6
    MOV [number_index], R6

    MOV R0, #0
    MOV [negative_flag], R0

    CMP R2, #0
    JN number_negative
    JZ number_zero

    NEG R2
    JMP number_convert_start

number_negative:
    MOV R0, #1
    MOV [negative_flag], R0
    JMP number_convert_start

number_zero:
    MOV R5, #digit_buffer
    MOV R0, #48
    STB [R5], R0

    MOV R0, #1
    MOV [digit_count], R0
    JMP number_digits_ready

number_convert_start:
    MOV R0, #0
    MOV [digit_count], R0

number_convert_loop:
    MOV R3, R2
    DIV R2, #10
    MOD R3, #10
    NEG R3
    ADD R3, #48

    MOV R5, #digit_buffer
    MOV R6, [digit_count]
    ADD R5, R6
    STB [R5], R3

    INC R6
    MOV [digit_count], R6

    CMP R2, #0
    JNZ number_convert_loop

number_digits_ready:
    MOV R5, [digit_count]
    MOV R6, [negative_flag]
    ADD R5, R6

    MOV R7, [field_width]
    CMP R7, R5
    JN no_padding

    SUB R7, R5
    MOV [padding_count], R7
    JMP choose_alignment

no_padding:
    MOV R7, #0
    MOV [padding_count], R7

choose_alignment:
    MOV R5, [left_flag]
    CMP R5, #0
    JNZ left_alignment

    MOV R5, [zero_flag]
    CMP R5, #0
    JNZ zero_alignment

    CALL output_spaces
    CALL output_sign
    CALL output_digits
    RET

zero_alignment:
    CALL output_sign
    CALL output_zeros
    CALL output_digits
    RET

left_alignment:
    CALL output_sign
    CALL output_digits
    CALL output_spaces
    RET

output_sign:
    MOV R0, [negative_flag]
    CMP R0, #0
    JZ output_sign_done

    MOV R0, #45
    CALL emit_char

output_sign_done:
    RET

output_digits:
    MOV R6, [digit_count]

output_digit_loop:
    CMP R6, #0
    JZ output_digits_done

    DEC R6
    MOV R5, #digit_buffer
    ADD R5, R6
    LDB R0, [R5]

    CALL emit_char
    JMP output_digit_loop

output_digits_done:
    RET

output_spaces:
    MOV R6, [padding_count]

output_spaces_loop:
    CMP R6, #0
    JZ output_spaces_done

    MOV R0, #32
    CALL emit_char

    DEC R6
    JMP output_spaces_loop

output_spaces_done:
    RET

output_zeros:
    MOV R6, [padding_count]

output_zeros_loop:
    CMP R6, #0
    JZ output_zeros_done

    MOV R0, #48
    CALL emit_char

    DEC R6
    JMP output_zeros_loop

output_zeros_done:
    RET

emit_char:
    OUT PORT[0x84], R0

    MOV R7, [output_length]
    INC R7
    MOV [output_length], R7
    RET


.section .data

input_ptr:
    .word 0

input_size:
    .word 0

remaining_ptr:
    .word 0

remaining_length:
    .word 0

format_length:
    .word 0

format_has_newline:
    .word 0

placeholder_count:
    .word 0

input_cursor:
    .word 0

input_end:
    .word 0

line_start:
    .word 0

line_end:
    .word 0

number_index:
    .word 0

negative_flag:
    .word 0

numbers:
    .word 0, 0, 0, 0
    .word 0, 0, 0, 0
    .word 0, 0, 0, 0
    .word 0, 0, 0, 0

format_pos:
    .word 0

output_length:
    .word 0

left_flag:
    .word 0

zero_flag:
    .word 0

field_width:
    .word 0

digit_count:
    .word 0

padding_count:
    .word 0

digit_buffer:
    .byte 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0

format_error_flag:
    .word 0