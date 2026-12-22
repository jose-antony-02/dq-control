"""Propose control-table rules by profiling a table that is believed to be clean."""
from __future__ import annotations


def suggest_rules(tables: dict[str, list[dict]], max_categories: int = 8) -> list[dict]:
    out: list[dict] = []
    n = 0

    def add(table, col, check, params="", severity="error"):
        nonlocal n
        n += 1
        out.append({"rule_id": f"S{n:03d}", "table": table, "column": col, "check": check,
                    "params": params, "severity": severity})

    for table, rows in tables.items():
        if not rows:
            continue
        add(table, "*", "row_count_min", f"min={max(1, len(rows) // 2)}", "warn")
        for col in rows[0]:
            vals = [(r.get(col) or "").strip() for r in rows]
            filled = [v for v in vals if v]
            if len(filled) == len(vals):
                add(table, col, "not_null")
            if filled and len(set(filled)) == len(filled):
                add(table, col, "unique")
            elif filled and len(set(filled)) <= max_categories:
                add(table, col, "allowed_values", "values=" + "|".join(sorted(set(filled))))
            try:
                nums = [float(v) for v in filled]
            except ValueError:
                continue
            if nums and len(set(filled)) > max_categories:
                add(table, col, "range", f"min={min(nums)};max={max(nums)}")
    # row_count_min has no meaningful column
    for r in out:
        if r["check"] == "row_count_min":
            r["column"] = next(iter(tables[r["table"]][0]))
    return out
