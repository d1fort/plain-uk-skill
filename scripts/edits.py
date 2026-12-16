"""Manage explicitly approved editorial examples locally, outside the skill folder."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

DB = Path.home() / ".plain-uk" / "edits.sqlite3"


def run(args):
    if args.action == "add":
        if not args.approved:
            raise ValueError("Use --approved only with explicit consent to remember this edit.")
        data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
        if not isinstance(data, dict) or set(data) != {"before", "after", "scope"}:
            raise ValueError("Expected before, after and scope.")
        before, after, scope = (data[k] for k in ("before", "after", "scope"))
        if not all(isinstance(s, str) and s.strip() and len(s) <= limit
                   for s, limit in ((before, 500), (after, 500), (scope, 80))):
            raise ValueError("Use brief, non-empty examples and a short scope.")
        if before.strip() == after.strip():
            raise ValueError("The two examples are identical.")
        DB.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    elif not DB.is_file():
        return [] if args.action == "list" else {"deleted": 0}

    mode = {"add": "rwc", "list": "ro", "forget": "rw"}[args.action]
    with closing(sqlite3.connect(DB.as_uri() + "?mode=" + mode, uri=True)) as db, db:
        db.row_factory = sqlite3.Row
        if args.action == "list":
            rows = db.execute("SELECT * FROM edits WHERE (? IS NULL OR scope=?) ORDER BY id DESC",
                              (args.scope, args.scope))
            return [dict(r) for r in rows]
        if args.action == "forget":
            return {"deleted": db.execute("DELETE FROM edits WHERE id=?", (args.id,)).rowcount}
        db.execute("""CREATE TABLE IF NOT EXISTS edits (
            id INTEGER PRIMARY KEY AUTOINCREMENT, scope TEXT, before TEXT, after TEXT,
            UNIQUE(scope, before, after))""")
        values = (scope.strip(), before, after)
        added = db.execute("INSERT OR IGNORE INTO edits(scope,before,after) VALUES(?,?,?)", values)
        row = db.execute("SELECT id FROM edits WHERE scope=? AND before=? AND after=?", values).fetchone()
        return {"id": row["id"], "added": added.rowcount}


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    commands.add_parser("list").add_argument("--scope")
    commands.add_parser("forget").add_argument("id", type=int)
    commands.add_parser("add").add_argument("--approved", action="store_true")
    try:
        result = run(cli.parse_args())
    except (ValueError, OSError, sqlite3.Error) as exc:
        cli.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
