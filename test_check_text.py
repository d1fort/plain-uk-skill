"""Run with python -m unittest -v from the repository root."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).parent / "scripts" / "check_text.py"


class CheckTextTests(unittest.TestCase):
    def run_cli(self, data=b"", path="-", options=()):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *options, str(path)],
            input=data, capture_output=True, timeout=10,
        )

    def inspect(self, text):
        result = self.run_cli(text.encode("utf-8"))
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["count"], len(report["findings"]))
        return report["findings"]

    def test_ukrainian_typography(self):
        text = "\ufeffЗвіт у Word. Об’єкт «А» — 12\u00a0кг, 15\u202fсм.\tЇжак."
        self.assertEqual(self.inspect(text), [])

    def structure(self, text):
        result = self.run_cli(text.encode("utf-8"), options=("--structure",))
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["mode"], "structure")
        self.assertEqual(report["count"], len(report["findings"]))
        return report["findings"]

    def test_repeated_openings_with_wrapping_and_case(self):
        text = ("Варто\nзазначити, що вартість робіт змінилася.\r\n\r\n"
                "ВАРТО зазначити, що умови залишилися чинними.\r\n \r\n"
                "Варто зазначити, що строки вже погоджено.")
        self.assertEqual(self.structure(text), [{"kind": "opening", "lines": [1, 4, 6]}])

    def test_ending_across_intervening_paragraph(self):
        text = ("Ми передамо вам дані після перевірки файлу.\n\n"
                "Нова версія вже готова до роботи.\n\n"
                "Ви побачите нову ціну після перевірки файлу.\n\n"
                "Система покаже всі помилки після перевірки файлу!")
        self.assertEqual(self.structure(text), [{"kind": "ending", "lines": [1, 5, 7]}])

    def test_short_runs_at_boundary_and_end(self):
        text = ("П’ять.\n\nБудь-який час.\n\nЗараз.\n\n"
                "Цей абзац має рівно шість окремих слів.\n\nА.\n\nБ.\n\nВ.")
        self.assertEqual(self.structure(text), [
            {"kind": "short_run", "lines": [1, 3, 5]},
            {"kind": "short_run", "lines": [9, 11, 13]},
        ])

    def test_no_pattern_in_two_paragraphs_or_wrapped_text(self):
        for text in ("", "Раз.\nДва.\nТри.", "Прошу дати відповідь.\n\nПрошу дати відповідь."):
            with self.subTest(text=text):
                self.assertEqual(self.structure(text), [])

    def test_default_mode_stays_separate(self):
        text = "Раз.\n\nДва.\n\nТри."
        self.assertEqual(self.inspect(text), [])
        self.assertEqual(self.structure("неви\u200bдимий"), [])

    def test_mixed_word_location(self):
        hits = self.inspect("Python і Excel\r\nМій звiт.")
        self.assertEqual(hits, [
            {"line": 2, "column": 5, "kind": "mixed_alphabets", "length": 4}
        ])

    def test_invisible_characters(self):
        hits = self.inspect("а\u200bб\u00adв\u202eг\u2009ґ\ufffd")
        self.assertEqual([(h["column"], h["code"], h["kind"]) for h in hits], [
            (2, "U+200B", "format_or_control"),
            (4, "U+00AD", "soft_hyphen"),
            (6, "U+202E", "direction"),
            (8, "U+2009", "unusual_space"),
            (10, "U+FFFD", "replacement"),
        ])

    def test_binary_and_invalid_utf8(self):
        for data in (b"PK\x03\x04", b"%PDF-1.7", b"a\x00b", b"\xff"):
            with self.subTest(data=data):
                self.assertEqual(self.run_cli(data).returncode, 2)

    def test_original_file_is_unchanged(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "Мій звіт.txt"
            original = "сло\u200bво".encode("utf-8")
            path.write_bytes(original)
            result = self.run_cli(path=path)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["count"], 1)
            self.assertEqual(path.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
