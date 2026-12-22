"""CLI: python -m dqcontrol {generate,run,suggest,history,evaluate,gate}"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from . import audit
from .datagen import clean_tables, inject_defects, write_tables
from .engine import has_blocking_failure, load_rules, load_tables, run_rules, write_quarantine
from .evaluate import evaluate
from .suggest import suggest_rules


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="dqcontrol")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate", help="write seeded clean and dirty sample data")
    g.add_argument("--out", default="data")
    r = sub.add_parser("run", help="apply a control table to a folder of CSV tables")
    r.add_argument("--rules", default="control/rules.csv")
    r.add_argument("--data", default="data/dirty")
    r.add_argument("--audit-db", default="audit.db")
    r.add_argument("--quarantine", default="")
    s = sub.add_parser("suggest", help="propose rules by profiling a clean folder")
    s.add_argument("--data", default="data/clean")
    s.add_argument("--out", default="control/suggested.csv")
    h = sub.add_parser("history")
    h.add_argument("--audit-db", default="audit.db")
    sub.add_parser("evaluate")
    sub.add_parser("gate")
    a = ap.parse_args(argv)

    if a.cmd == "generate":
        clean = clean_tables()
        dirty, _ = inject_defects(clean)
        write_tables(clean, Path(a.out) / "clean")
        write_tables(dirty, Path(a.out) / "dirty")
        print(f"wrote clean and dirty tables under {a.out}/")
    elif a.cmd == "run":
        rules, tables = load_rules(Path(a.rules)), load_tables(Path(a.data))
        results = run_rules(rules, tables)
        blocking = has_blocking_failure(results)
        for x in results:
            mark = "PASS" if x.status == "pass" else ("FAIL" if x.severity == "error" else "WARN")
            print(f"{mark}  {x.rule_id}  {x.table}.{x.column:<12} {x.check:<16} "
                  f"{x.failed:>4}/{x.total:<5} {' | '.join(x.sample)}")
        run_id = audit.record(Path(a.audit_db), results, a.rules, a.data, blocking)
        if a.quarantine:
            print(f"quarantined {write_quarantine(results, tables, Path(a.quarantine))} rows to {a.quarantine}/")
        print(f"run {run_id} recorded in {a.audit_db}; {'BLOCKED' if blocking else 'OK'}")
        return 1 if blocking else 0
    elif a.cmd == "suggest":
        rows = suggest_rules(load_tables(Path(a.data)))
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        with open(a.out, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f"wrote {len(rows)} suggested rules to {a.out}")
    elif a.cmd == "history":
        for run_id, ts, blocked, failed, total in audit.history(Path(a.audit_db)):
            print(f"run {run_id}  {ts}  {failed}/{total} rules failed  {'BLOCKED' if blocked else 'ok'}")
    elif a.cmd == "evaluate":
        print(json.dumps(evaluate(load_rules(Path("control/rules.csv"))), indent=2))
    elif a.cmd == "gate":
        m = evaluate(load_rules(Path("control/rules.csv")))["hand_written"]
        bad = m["recall"] < 0.85 or m["precision"] < 0.99 or m["false_alarms_on_clean_data"] > 0
        print("gate:", "FAIL" if bad else "pass", {k: m[k] for k in ("recall", "precision", "false_alarms_on_clean_data")})
        return 1 if bad else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
