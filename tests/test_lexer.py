"""Тесты лексического анализатора."""

import unittest

from assembler.lexer import Lexer, LexerError


class LexerTests(unittest.TestCase):
    def tokenize(self, source):
        return [token for token in Lexer(source).tokenize() if token.kind != "NEWLINE"]

    def test_instruction(self):
        tokens = self.tokenize("MOV R1, #10")

        self.assertEqual(
            [token.kind for token in tokens],
            ["IDENT", "IDENT", "COMMA", "HASH", "NUMBER"],
        )

    def test_directives(self):
        tokens = self.tokenize(".section .text")

        self.assertEqual(
            [token.value for token in tokens],
            [".section", ".text"],
        )

    def test_label(self):
        tokens = self.tokenize("_start:")

        self.assertEqual(tokens[0].value, "_start")
        self.assertEqual(tokens[1].kind, "COLON")

    def test_number_formats(self):
        tokens = self.tokenize("10 0x10 0b1010 0o12")

        self.assertEqual(
            [token.value for token in tokens],
            ["10", "0x10", "0b1010", "0o12"],
        )

    def test_string(self):
        tokens = self.tokenize(r'"Hello\nWorld"')

        self.assertEqual(tokens[0].kind, "STRING")
        self.assertEqual(tokens[0].value, "Hello\nWorld")

    def test_comment(self):
        tokens = self.tokenize("MOV R1, #10 ; comment")

        self.assertEqual(len(tokens), 5)

    def test_memory_expression(self):
        tokens = self.tokenize("[R1+4]")

        self.assertEqual(
            [token.kind for token in tokens],
            ["LBRACKET", "IDENT", "PLUS", "NUMBER", "RBRACKET"],
        )

    def test_comparison_operators(self):
        tokens = self.tokenize("A == B && C >= D")

        self.assertEqual(
            [token.kind for token in tokens],
            [
                "IDENT",
                "EQEQ",
                "IDENT",
                "ANDAND",
                "IDENT",
                "GE",
                "IDENT",
            ],
        )

    def test_multiple_lines(self):
        tokens = Lexer("MOV R1, #1\nHALT").tokenize()

        self.assertEqual(
            [token.kind for token in tokens].count("NEWLINE"),
            2,
        )

    def test_invalid_character(self):
        with self.assertRaises(LexerError):
            self.tokenize("MOV R1, @")

    def test_unclosed_string(self):
        with self.assertRaises(LexerError):
            self.tokenize('"Hello')

    def test_invalid_number(self):
        with self.assertRaises(LexerError):
            self.tokenize("0xGG")


if __name__ == "__main__":
    unittest.main()
