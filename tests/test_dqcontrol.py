import sqlite3

import pytest

from dqcontrol import audit
from dqcontrol.checks import CHECKS
from dqcontrol.datagen import clean_tables, inject_defects
from dqcontrol.engine import (has_blocking_failure, load_rules, parse_params, run_rules,
                              write_quarantine)
from dqcontrol.evaluate import evaluate
from dqcontrol.suggest import suggest_rules
from pathlib import Path

RULES = Path(__file__).parent.parent / "control" / "rules.csv"


def rows(*vals, col="x"):
    return [{col: v} for v in vals]


def test_basic_checks():
    assert CHECKS["not_null"](rows("a", "", "  "), "x", {}, {}) == {1, 2}
    assert CHECKS["unique"](rows("a", "b", "a", ""), "x", {}, {}) == {2}
    assert CHECKS["range"](rows("1", "50", "abc", ""), "x", {"min": "1", "max": "10"}, {}) == {1, 2}
    assert CHECKS["allowed_values"](rows("a", "z"), "x", {"values": "a|b"}, {}) == {1}
    assert CHECKS["date_not_future"](rows("2020-01-01", "2030-01-01", "nope"), "x",
                                     {"as_of": "2026-01-01"}, {}) == {1, 2}
    ctx = {"t": [{"id": "1"}]}
    assert CHECKS["referential"](rows("1", "2"), "x", {"ref": "t.id"}, ctx) == {1}
    assert CHECKS["row_count_min"](rows("a"), "x", {"min": "5"}, {}) == {-1}


def test_compare_two_columns():
    orders = [{"ship": "2025-01-05", "order": "2025-01-01"},
              {"ship": "2024-12-30", "order": "2025-01-01"},
              {"ship": "", "order": "2025-01-01"},
              {"ship": "soon", "order": "2025-01-01"}]
    assert CHECKS["compare"](orders, "ship", {"op": ">=", "other": "order"}, {}) == {1, 3}
    numbers = [{"paid": "9", "total": "10"}, {"paid": "11", "total": "10"}]
    assert CHECKS["compare"](numbers, "paid", {"op": "<=", "other": "total"}, {}) == {1}
    assert parse_params("other=order;op=>=") == {"other": "order", "op": ">="}


def test_blank_values_are_reported_once_not_by_every_rule():
    assert CHECKS["regex"](rows(""), "x", {"pattern": "^a$"}, {}) == set()


def test_parse_params():
    assert parse_params("min=1;max=5") == {"min": "1", "max": "5"}
    assert parse_params("") == {}


def test_unknown_check_is_rejected(tmp_path):
    f = tmp_path / "r.csv"
    f.write_text("rule_id,table,column,check,params,severity\nR1,t,c,nonsense,,error\n")
    with pytest.raises(ValueError):
        load_rules(f)


def test_clean_data_passes_and_dirty_data_is_blocked():
    rules = load_rules(RULES)
    clean = clean_tables()
    assert not has_blocking_failure(run_rules(rules, clean))
    dirty, _ = inject_defects(clean)
    assert has_blocking_failure(run_rules(rules, dirty))


def test_audit_trail_and_quarantine(tmp_path):
    rules = load_rules(RULES)
    dirty, _ = inject_defects(clean_tables())
    results = run_rules(rules, dirty)
    db = tmp_path / "a.db"
    run_id = audit.record(db, results, "rules.csv", "data", True)
    assert run_id == 1 and audit.record(db, results, "rules.csv", "data", True) == 2
    assert len(audit.history(db)) == 2
    assert sqlite3.connect(db).execute("select count(*) from results").fetchone()[0] == 2 * len(rules)
    assert write_quarantine(results, dirty, tmp_path / "q") > 0


def test_suggestions_are_valid_rules_and_quiet_on_clean_data():
    clean = clean_tables()
    suggested = suggest_rules(clean)
    assert all(x["check"] in CHECKS for x in suggested)
    assert sum(x.failed for x in run_rules(suggested, clean)) == 0


def test_evaluation_floor_and_known_blind_spot():
    e = evaluate(load_rules(RULES))
    assert e["hand_written"]["precision"] >= 0.99
    assert e["hand_written"]["recall"] >= 0.85
    assert e["hand_written"]["false_alarms_on_clean_data"] == 0
    # nobody wrote a rule for blank names: the harness must keep showing that gap
    assert e["per_defect"]["name_blank"]["recall"] == 0.0
