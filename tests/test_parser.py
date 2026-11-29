"""Тесты синтаксического анализатора."""

import unittest

from assembler.lexer import Lexer
from assembler.parser import Parser, ParserError


class ParserTests(unittest.TestCase):
    def parse(self, source):
        tokens = Lexer(source).tokenize()
        return Parser(tokens).parse()

    def test_label(self):
        program = self.parse("_start:\n")

        self.assertEqual(
            program.statements[0].label,
            "_start",
        )

    def test_instruction(self):
        program = self.parse("MOV R1, #10\n")

        statement = program.statements[0]

        self.assertEqual(statement.operation, "MOV")
        self.assertEqual(len(statement.operands), 2)
        self.assertEqual(statement.operands[0].kind, "register")
        self.assertEqual(statement.operands[1].kind, "immediate")

    def test_memory_operand(self):
        program = self.parse("ADD R1, [R2+4]\n")

        operand = program.statements[0].operands[1]

        self.assertEqual(operand.kind, "memory")
        self.assertEqual(operand.text, "[R2+4]")

    def test_port_operand(self):
        program = self.parse("OUT PORT[0x84], R1\n")

        operand = program.statements[0].operands[0]

        self.assertEqual(operand.kind, "port")

    def test_string_operand(self):
        program = self.parse('.pstr "Hello"\n')

        operand = program.statements[0].operands[0]

        self.assertEqual(operand.kind, "string")
        self.assertEqual(operand.string, "Hello")

    def test_directive(self):
        program = self.parse(".section .text\n")

        statement = program.statements[0]

        self.assertTrue(statement.is_directive)
        self.assertEqual(statement.operation, ".SECTION")

    def test_label_and_instruction(self):
        program = self.parse("_start: HALT\n")

        statement = program.statements[0]

        self.assertEqual(statement.label, "_start")
        self.assertEqual(statement.operation, "HALT")

    def test_expression_precedence(self):
        program = self.parse("MOV R1, #(2+3*4)\n")

        expression = program.statements[0].operands[1].expression

        self.assertEqual(expression.kind, "binary")
        self.assertEqual(expression.value, "+")

        self.assertEqual(expression.right.kind, "binary")
        self.assertEqual(expression.right.value, "*")

    def test_nested_brackets(self):
        program = self.parse("MOV R1, [R2+(4*2)]\n")

        operand = program.statements[0].operands[1]

        self.assertEqual(operand.kind, "memory")

    def test_empty_operand(self):
        with self.assertRaises(ParserError):
            self.parse("MOV R1,\n")

    def test_unclosed_bracket(self):
        with self.assertRaises(ParserError):
            self.parse("MOV R1, [R2+4\n")

    def test_invalid_pstring(self):
        with self.assertRaises(ParserError):
            self.parse(".pstr 100\n")

    def test_invalid_directive_arity(self):
        with self.assertRaises(ParserError):
            self.parse(".org\n")


if __name__ == "__main__":
    unittest.main()
