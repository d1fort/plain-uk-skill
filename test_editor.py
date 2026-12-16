"""Run tests with unittest. To check actual responses: python test_editor.py answers.json"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from scripts.review import review, compare, LEXICON

ROOT = Path(__file__).resolve().parent
CASES = json.loads((ROOT / "writing_cases.json").read_text(encoding="utf8"))


def check_answers(answers):
    errors = []
    if not isinstance(answers, dict):
        raise ValueError("Expected a JSON object keyed by genre.")
    for case in CASES:
        key = case["genre"]
        text = answers.get(key)
        if not isinstance(text, str) or not text.strip():
            errors.append([key, "missing"])
            continue
        for rule in ("required", "forbidden"):
            for pattern in case[rule]:
                if bool(re.search(pattern, text, re.I)) != (rule == "required"):
                    errors.append([key, rule, pattern])
    return errors


class ReviewTests(unittest.TestCase):
    def test_examples(self):
        self.assertEqual(check_answers({c["genre"]: c["example"] for c in CASES}), [])

    def test_incomplete_or_changed_outputs(self):
        errors = check_answers({"Оголошення": "Ціна 200 грн до 18:00",
                                "Звіт": "Програма на Python працює безпомилково."})
        self.assertIn(["Оголошення", "required", "від 200 грн"], errors)
        self.assertTrue(any(e[:2] == ["Звіт", "forbidden"] for e in errors))
        self.assertIn(["Лист", "missing"], errors)

    def test_lexicon(self):
        for phrases in LEXICON.values():
            for phrase in phrases:
                self.assertTrue(review(phrase.upper().replace("’", "'"))["phrases"])
        self.assertFalse(review("Невідомо, як виконати перевірку.")["phrases"])

    def test_rhythm(self):
        r = review("Що? Як? Де? Чому? Коли?")["rhythm"]
        self.assertEqual(r["runs"][0]["last"], 5)
        self.assertEqual(review("Ціна 2.5 грн.")["rhythm"]["sentence_words"], [3])
        self.assertEqual(review("Ціна 2,50 грн. Далі о 12:30.")["rhythm"]["sentence_words"], [3, 3])
        even = review("Це речення містить рівно шість слів. " * 5)
        self.assertEqual(even["rhythm"]["runs"][0]["kind"], "even_sentences")
        parallel = review("Почав. Перше речення.\n\nЗробив. Друге речення.\n\nЗавершив. Третє речення.")
        self.assertIn("parallel_paragraphs", [r["kind"] for r in parallel["rhythm"]["runs"]])

    def test_overlap_and_unrelated(self):
        text = "Потрібно надіслати документи замовникам.\n\nТреба відправити клієнтам документи."
        self.assertEqual(review(text)["possible_repeats"][0]["lines"], [1, 3])
        self.assertFalse(review("Ціна нового квитка.\n\nРозклад потягів на завтра.")["possible_repeats"])

    def test_cli_compare(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "вхід.txt"
            a = "Варто зазначити, що ціна від 200 грн."
            path.write_text(a, encoding="utf8")
            cmd = [sys.executable, str(ROOT / "scripts/review.py"), str(path), "-"]
            report = json.loads(subprocess.check_output(cmd, input="Ціна 250 грн.".encode("utf8")))
            self.assertIn("від", report["removed_signals"])
            self.assertIn("250 грн", report["added_signals"])
            self.assertTrue(report["before"]["phrases"])
            self.assertFalse(report["after"]["phrases"])
            self.assertEqual(a, path.read_text(encoding="utf8"))
            self.assertTrue(report["diff"])
            self.assertFalse(compare(a, a)["diff"])


class EditTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.data = {"scope": "лист", "before": "Буду вдячний за відповідь", "after": "Дайте знати"}

    def run_edit(self, *args, data=None, ok=True):
        cmd = [sys.executable, str(ROOT / "scripts/edits.py"), *args]
        result = subprocess.run(cmd, input=json.dumps(data).encode(),
                                env=dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home)),
                                capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0 if ok else 2, result.stderr)
        if ok:
            return json.loads(result.stdout)

    def test_opt_in(self):
        self.assertEqual(self.run_edit("list"), [])
        self.run_edit("add", data=self.data, ok=False)
        self.run_edit("add", "--approved", data={}, ok=False)
        self.assertFalse((self.home / ".plain-uk").exists())

    def test_scope_deduplication_forget(self):
        item = self.run_edit("add", "--approved", data=self.data)
        self.assertEqual(item["added"], 1)
        self.assertEqual(self.run_edit("add", "--approved", data=self.data)["added"], 0)
        self.assertEqual(self.run_edit("list", "--scope", "звіт"), [])
        self.assertEqual(self.run_edit("list", "--scope", "лист")[0]["after"], self.data["after"])
        self.assertEqual(self.run_edit("forget", str(item["id"]))["deleted"], 1)
        self.assertEqual(self.run_edit("list"), [])


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1].endswith(".json"):
        results = check_answers(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig")))
        print(json.dumps({"cases": len(CASES), "errors": results}))
        sys.exit(int(bool(results)))
    unittest.main()
