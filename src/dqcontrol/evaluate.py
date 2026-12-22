"""Score a rule set by how many injected defects it flags, and how many false alarms it raises."""
from __future__ import annotations

from .datagen import clean_tables, inject_defects
from .engine import Result, run_rules
from .suggest import suggest_rules

# which hand-written rule is meant to catch which injected defect
EXPECTED = {
    "email_blank": "R01", "email_malformed": "R02", "duplicate_customer": "R03",
    "country_invalid": "R04", "signup_in_future": "R05", "amount_out_of_range": "R07",
    "orphan_customer": "R08", "status_invalid": "R09", "duplicate_order": "R10",
}


def _flagged(results: list[Result]) -> set[tuple[str, int]]:
    return {(x.table, i) for x in results for i in x.failing}


def _score(flagged: set, injected: set) -> dict:
    hit = len(flagged & injected)
    return {"injected_rows": len(injected), "flagged_rows": len(flagged), "caught": hit,
            "recall": round(hit / len(injected), 4) if injected else 1.0,
            "precision": round(hit / len(flagged), 4) if flagged else 1.0}


def evaluate(rules: list[dict], seed: int = 11, rate: float = 0.02) -> dict:
    clean = clean_tables(seed=seed)
    dirty, truth = inject_defects(clean, rate=rate, seed=seed + 1)
    injected = {(table, i) for table, idx in truth.values() for i in idx}

    false_alarms = sum(x.failed for x in run_rules(rules, clean))
    results = run_rules(rules, dirty)
    per_defect = {}
    for name, (table, idx) in sorted(truth.items()):
        rule = EXPECTED.get(name)
        got = next((x.failing for x in results if x.rule_id == rule), set()) if rule else set()
        per_defect[name] = {"rule": rule or "none", "injected": len(idx), "caught": len(idx & got),
                            "recall": round(len(idx & got) / len(idx), 4)}

    suggested = suggest_rules(clean_tables(seed=seed))
    sug_results = run_rules(suggested, dirty)
    sug_flagged = _flagged(sug_results)
    for name, (table, idx) in truth.items():
        got = {i for i in idx if (table, i) in sug_flagged}
        per_defect[name]["auto_suggested_recall"] = round(len(got) / len(idx), 4)
    sug_false = sum(x.failed for x in run_rules(suggested, clean))
    return {
        "hand_written": {**_score(_flagged(results), injected), "false_alarms_on_clean_data": false_alarms,
                         "rules": len(rules)},
        "auto_suggested": {**_score(_flagged(sug_results), injected), "false_alarms_on_clean_data": sug_false,
                           "rules": len(suggested)},
        "per_defect": per_defect,
    }
