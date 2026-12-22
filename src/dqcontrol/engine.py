"""Reads a control table of rules and applies them to CSV tables."""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path

from .checks import CHECKS


@dataclass
class Result:
    rule_id: str
    table: str
    column: str
    check: str
    severity: str
    total: int
    failed: int
    status: str  # "pass" | "fail"
    failing: set = field(default_factory=set, repr=False)
    sample: list = field(default_factory=list)


def parse_params(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in filter(None, (text or "").split(";")):
        k, _, v = part.partition("=")
        out[k.strip()] = v.strip()
    return out


def load_rules(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as fh:
        rules = list(csv.DictReader(fh))
    for r in rules:
        if r["check"] not in CHECKS:
            raise ValueError(f"rule {r['rule_id']}: unknown check '{r['check']}'")
        r["params"] = parse_params(r.get("params", ""))
    return rules


def load_tables(folder: Path) -> dict[str, list[dict]]:
    tables = {}
    for p in sorted(folder.glob("*.csv")):
        with p.open(newline="", encoding="utf-8") as fh:
            tables[p.stem] = list(csv.DictReader(fh))
    return tables


def run_rules(rules: list[dict], tables: dict[str, list[dict]]) -> list[Result]:
    results = []
    for r in rules:
        rows = tables.get(r["table"])
        if rows is None:
            raise ValueError(f"rule {r['rule_id']}: table '{r['table']}' not found")
        params = parse_params(r["params"]) if isinstance(r["params"], str) else r["params"]
        failing = CHECKS[r["check"]](rows, r["column"], params, tables)
        real = {i for i in failing if i >= 0}
        failed = len(failing) if -1 in failing else len(real)
        sample = [(rows[i].get(r["column"]) or "") for i in sorted(real)[:3]]
        results.append(Result(r["rule_id"], r["table"], r["column"], r["check"], r["severity"],
                              len(rows), failed, "fail" if failed else "pass", real, sample))
    return results


def has_blocking_failure(results: list[Result]) -> bool:
    return any(x.status == "fail" and x.severity == "error" for x in results)


def write_quarantine(results: list[Result], tables: dict[str, list[dict]], folder: Path) -> int:
    """Write every failing row once per table, with the rules it broke."""
    folder.mkdir(parents=True, exist_ok=True)
    n = 0
    for table, rows in tables.items():
        broken: dict[int, list[str]] = {}
        for x in results:
            if x.table == table:
                for i in x.failing:
                    broken.setdefault(i, []).append(x.rule_id)
        if not broken:
            continue
        cols = list(rows[0]) + ["broken_rules"]
        with (folder / f"{table}__quarantine.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            for i in sorted(broken):
                w.writerow({**rows[i], "broken_rules": ",".join(sorted(broken[i]))})
                n += 1
    return n
