"""Тесты компоновщика CISC-32."""

import json
import tempfile
import unittest
from pathlib import Path

from assembler.linker import Linker, LinkerError


class LinkerTests(unittest.TestCase):
    def create_module(
        self,
        directory,
        filename,
        module,
    ):
        path = Path(directory, filename)

        path.write_text(
            json.dumps(module),
            encoding="utf-8",
        )

        return path

    def test_external_relocation(self):
        main = {
            "name": "main",
            "sections": {
                ".TEXT": {
                    "origin": 0x100,
                    "data": "0000000000000000",
                }
            },
            "symbols": {
                "_start": {
                    "section": ".TEXT",
                    "address": 0x100,
                    "global": True,
                }
            },
            "externals": ["calculate"],
            "relocations": [
                {
                    "section": ".TEXT",
                    "offset": 4,
                    "symbol": "calculate",
                    "addend": 0,
                    "kind": "ABS32",
                }
            ],
            "listing": ["0100 - 0000000000000000 - CALL calculate"],
        }

        library = {
            "name": "library",
            "sections": {
                ".TEXT": {
                    "origin": 0x100,
                    "data": "01000000",
                }
            },
            "symbols": {
                "calculate": {
                    "section": ".TEXT",
                    "address": 0x100,
                    "global": True,
                }
            },
            "externals": [],
            "relocations": [],
            "listing": ["0100 - 01000000 - RET"],
        }

        with tempfile.TemporaryDirectory() as directory:
            main_path = self.create_module(
                directory,
                "main.json",
                main,
            )

            library_path = self.create_module(
                directory,
                "library.json",
                library,
            )

            linker = Linker()

            result = linker.link(
                [
                    main_path,
                    library_path,
                ]
            )

        self.assertEqual(result.entry_point, 0x100)
        self.assertEqual(result.symbols["calculate"], 0x108)

        address = int.from_bytes(
            result.data[0x104:0x108],
            byteorder="little",
        )

        self.assertEqual(address, 0x108)
        self.assertEqual(len(result.data), 0x10000)

    def test_undefined_external(self):
        main = {
            "name": "main",
            "sections": {
                ".TEXT": {
                    "origin": 0x100,
                    "data": "00000000",
                }
            },
            "symbols": {
                "_start": {
                    "section": ".TEXT",
                    "address": 0x100,
                    "global": True,
                }
            },
            "externals": ["missing"],
            "relocations": [],
            "listing": [],
        }

        with tempfile.TemporaryDirectory() as directory:
            path = self.create_module(
                directory,
                "main.json",
                main,
            )

            with self.assertRaises(LinkerError):
                Linker().link([path])

    def test_duplicate_global(self):
        modules = []

        for index in range(2):
            modules.append(
                {
                    "name": f"module{index}",
                    "sections": {
                        ".TEXT": {
                            "origin": 0x100,
                            "data": "00000000",
                        }
                    },
                    "symbols": {
                        "function": {
                            "section": ".TEXT",
                            "address": 0x100,
                            "global": True,
                        }
                    },
                    "externals": [],
                    "relocations": [],
                    "listing": [],
                }
            )

        with tempfile.TemporaryDirectory() as directory:
            paths = [
                self.create_module(
                    directory,
                    f"module{index}.json",
                    module,
                )
                for index, module in enumerate(modules)
            ]

            with self.assertRaises(LinkerError):
                Linker().link(paths)


if __name__ == "__main__":
    unittest.main()
