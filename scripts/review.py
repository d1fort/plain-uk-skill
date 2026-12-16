"""Local editorial signals for plain UTF-8 prose. No automatic edits or authorship score."""
import argparse
from collections import Counter, deque
from difflib import unified_diff
from itertools import combinations
import json
from pathlib import Path
import re
import sys

if __package__:
    from .check_text import inspect_structure, read_text
else:
    from check_text import inspect_structure, read_text

WORD = re.compile(r"\d+(?:[.,:/]\d+)+|[^\W_]+(?:['’ʼ-][^\W_]+)*")
LEXICON = json.loads(Path(__file__).with_name("phrases.json").read_text(encoding="utf8"))
STOP = set("та а і й що у в до про за на з із зі як для це цей ця ці також вже є при від по чи або тому було ми ви вони".split())
# Small, deliberately conservative groups for finding paraphrase candidates.
GROUPS = (
    "надсилати надіслати відправляти відправити надішліть надіслано надіслала надіслав відправте відправив відправила",
    "документ документи документів документа документами",
    "заявка заявку заяви заява заяву заявки заявок заяв",
    "оплата оплату платіж платежу заплатити сплатити оплатити",
    "клієнт клієнти клієнтам клієнтів замовники замовник замовникам замовників",
    "перевірити перевіряє перевірка перевірку перевіряють перевірив перевірила",
    "помилка помилки помилок помилку хиби хибу",
    "отримати одержати отримав отримала одержав одержала",
    "звіт звіту звіти звітів", "лист листа листи листів",
    "потрібно треба необхідно слід", "щодня щоденно",
    "завершити закінчити завершили закінчили",
    "зменшити скоротити знизити", "вартість ціна ціну вартості ціни",
    "зустріч зустрічі зустрічей", "наступного прийдешнього",
)
FORMS = {w: group.split()[0] for group in GROUPS for w in group.split()}
SIGNALS = re.compile(
    r"https?://\S+|[+−-]?\d+(?:[.,:/–-]\d+)*(?:[ \u00a0\u202f]?(?:%|₴|грн\b|кг\b|км\b|мл\b|днів\b|год\b))?"
    r"|\b(?:не|без|від|до|лише|крім|може|можуть|плануємо|спробую|гарантуємо|орієнтовно|щонайменше|щонайбільше)\b",
    re.I,
)


def norm(text):
    return text.lower().replace("’", "'").replace("ʼ", "'")


def paragraphs(lines):
    parts = []
    for i, line in enumerate(lines + [""], 1):
        if line.strip():
            if not parts:
                start = i
            parts.append(line.strip())
        elif parts:
            yield start, " ".join(parts)
            parts = []


def phrase_hits(lines):
    for line_no, line in enumerate(lines, 1):
        lowered = norm(line)
        for reason, phrases in LEXICON.items():
            for phrase in phrases:
                for hit in re.finditer(r"(?<!\w)" + re.escape(norm(phrase)).replace(r"\ ", r"\s+") + r"(?!\w)", lowered):
                    yield dict(line=line_no, column=hit.start()+1, phrase=phrase, review=reason)


def rhythm(parts):
    # Keep decimals and common abbreviations together. Sentence splitting remains approximate.
    sizes, runs, parallel = [], [], []
    for line, text in parts:
        text = re.sub(r"\b(ім|вул|рис|стор|напр|р|м|тис|табл|проф|доц|[А-ЯІЇЄҐ])\.", r"\1", text)
        local = []
        for chunk in re.split(r'[.!?…]+[»”")]*\s+', text):
            size = len(WORD.findall(chunk))
            if size:
                local.append(size)
                sizes.append((line, size))
        if local:
            parallel.append((line, local))
    for kind, seq, threshold, similar in (
        ("short_sentences", sizes, 4, lambda group: max(group) <= 5),
        ("even_sentences", sizes, 5, lambda group: min(group) > 5 and max(group)-min(group) <= 2),
        ("parallel_paragraphs", parallel, 3, lambda group: len(group[0]) >= 2 and all(x == group[0] for x in group)),
    ):
        previous = -2
        for i in range(len(seq)-threshold+1):
            if not similar([v for _, v in seq[i:i+threshold]]):
                continue
            if i != previous + 1:
                runs.append(dict(kind=kind, first=i+1, from_line=seq[i][0]))
            previous = i
            end = i + threshold - 1
            runs[-1].update(last=end+1, to_line=seq[end][0])
    return {"sentence_words": [size for _, size in sizes], "runs": runs}


def overlaps(parts):
    # Index recent paragraphs by shared terms, plus the first occurrence of each pair.
    first_pair = {}
    recent = deque(maxlen=40)
    for line, text in parts:
        terms = {FORMS.get(w, w) for w in WORD.findall(norm(text)) if w not in STOP}
        if len(terms) < 3:
            continue
        candidates = dict(recent)
        for pair in combinations(sorted(terms)[:16], 2):
            if pair in first_pair:
                prev, other = first_pair[pair]
                candidates[prev] = other
            else:
                first_pair[pair] = (line, terms)
        best = None
        for prev, other in candidates.items():
            shared = len(terms & other)
            score = 2 * shared / (len(terms) + len(other))
            if shared >= 3 and score >= 0.65 and (best is None or score > best[0]):
                best = (score, prev, shared)
        if best:
            yield dict(lines=[best[1], line], common_terms=best[2])
        recent.append((line, terms))


def review(text):
    lines = text.split("\n")
    parts = list(paragraphs(lines))
    return dict(phrases=list(phrase_hits(lines)), structure=list(inspect_structure(lines)),
                rhythm=rhythm(parts), possible_repeats=list(overlaps(parts)))


def compare(old, new):
    a, b = (Counter(SIGNALS.findall(s)) for s in (old, new))
    before, after = review(old), review(new)
    return dict(before=before, after=after, removed_signals=dict(a-b), added_signals=dict(b-a),
                diff=list(unified_diff(old.split("\n"), new.split("\n"),
                                       fromfile="before", tofile="after", lineterm="")))


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("original", help="UTF-8 file or - for stdin")
    cli.add_argument("revision", nargs="?", help="Optional second file to compare")
    args = cli.parse_args()
    if args.original == args.revision == "-":
        cli.error("Only one input can use stdin.")
    try:
        text = read_text(args.original)
        report = compare(text, read_text(args.revision)) if args.revision else review(text)
    except (OSError, ValueError) as exc:
        cli.error(str(exc))
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
