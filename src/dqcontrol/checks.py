"""Reusable checks. Each returns the set of failing row indexes (0-based).

A table-level failure is reported as {-1}. Blank values are skipped by every check except
`not_null`, so one problem is reported by one rule rather than by all of them.
"""
from __future__ import annotations

import operator
import re
from datetime import date
from typing import Callable

Rows = list[dict]
CHECKS: dict[str, Callable] = {}


def check(name: str):
    def wrap(fn):
        CHECKS[name] = fn
        return fn
    return wrap


def _v(row: dict, col: str) -> str:
    return (row.get(col) or "").strip()


@check("not_null")
def not_null(rows, col, p, ctx):
    return {i for i, r in enumerate(rows) if not _v(r, col)}


@check("unique")
def unique(rows, col, p, ctx):
    seen, bad = set(), set()
    for i, r in enumerate(rows):
        v = _v(r, col)
        if not v:
            continue
        if v in seen:
            bad.add(i)
        seen.add(v)
    return bad


@check("regex")
def regex(rows, col, p, ctx):
    pat = re.compile(p["pattern"])
    return {i for i, r in enumerate(rows) if _v(r, col) and not pat.search(_v(r, col))}


@check("allowed_values")
def allowed_values(rows, col, p, ctx):
    ok = set(p["values"].split("|"))
    return {i for i, r in enumerate(rows) if _v(r, col) and _v(r, col) not in ok}


@check("range")
def value_range(rows, col, p, ctx):
    lo, hi = float(p.get("min", "-inf")), float(p.get("max", "inf"))
    bad = set()
    for i, r in enumerate(rows):
        v = _v(r, col)
        if not v:
            continue
        try:
            x = float(v)
        except ValueError:
            bad.add(i)
            continue
        if x < lo or x > hi:
            bad.add(i)
    return bad


@check("date_not_future")
def date_not_future(rows, col, p, ctx):
    as_of = date.fromisoformat(p["as_of"]) if "as_of" in p else date.today()
    bad = set()
    for i, r in enumerate(rows):
        v = _v(r, col)
        if not v:
            continue
        try:
            if date.fromisoformat(v) > as_of:
                bad.add(i)
        except ValueError:
            bad.add(i)
    return bad


@check("referential")
def referential(rows, col, p, ctx):
    table, ref_col = p["ref"].split(".")
    valid = {_v(r, ref_col) for r in ctx[table]}
    return {i for i, r in enumerate(rows) if _v(r, col) and _v(r, col) not in valid}


@check("row_count_min")
def row_count_min(rows, col, p, ctx):
    return {-1} if len(rows) < int(p["min"]) else set()


OPERATORS = {">=": operator.ge, ">": operator.gt, "<=": operator.le, "<": operator.lt, "==": operator.eq}


def _comparable(a: str, b: str):
    """Read both values the same way: as numbers, else as ISO dates."""
    for parse in (float, date.fromisoformat):
        try:
            return parse(a), parse(b)
        except ValueError:
            pass
    return None


@check("compare")
def compare(rows, col, p, ctx):
    """Fails a row when `column op other` is false, for example ship_date >= order_date."""
    op, other = OPERATORS[p["op"]], p["other"]
    bad = set()
    for i, r in enumerate(rows):
        a, b = _v(r, col), _v(r, other)
        if not a or not b:
            continue
        pair = _comparable(a, b)
        if pair is None or not op(*pair):
            bad.add(i)
    return bad
