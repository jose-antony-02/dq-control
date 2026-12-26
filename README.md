# dq-control

[![CI](https://github.com/jose-antony-02/dq-control/actions/workflows/ci.yml/badge.svg)](https://github.com/jose-antony-02/dq-control/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

A small data quality engine where **the rules live in a control table, not in code**, every run leaves an audit trail, and the rule set itself is scored against defects whose location is known.

Adding a quality rule means adding one row to a CSV. The engine, the audit trail and the pass/block decision stay the same.

No dependencies beyond the Python standard library.

## Architecture

```mermaid
flowchart LR
    CT[("Control table<br/>rules.csv")] --> E[Engine]
    D[("CSV tables")] --> E
    E --> R["Per-rule results<br/>pass / fail, failing rows"]
    R --> A[("Audit trail<br/>SQLite")]
    R --> Q["Quarantine<br/>failing rows + broken rules"]
    R --> G{"Any error-severity<br/>rule failed?"}
    G -- yes --> B["Exit 1: run blocked"]
    G -- no --> O["Exit 0: run passes"]
    P["Profiler<br/>suggest"] -. proposes rows .-> CT
```

The control table has one row per rule:

```csv
rule_id,table,column,check,params,severity
R02,customers,email,regex,pattern=^[^@\s]+@[^@\s]+\.[a-z]{2}[a-z]*$,error
R08,orders,customer_id,referential,ref=customers.customer_id,error
R07,orders,amount,range,min=0.01;max=100000,error
```

| Check | Fails a row when |
|---|---|
| `not_null` | the value is blank |
| `unique` | the value already appeared earlier in the table |
| `regex` | a non-blank value does not match the pattern |
| `allowed_values` | a non-blank value is outside the list |
| `range` | a non-blank value is outside `min`/`max`, or is not a number |
| `date_not_future` | a date is after `as_of`, or is not a valid date |
| `referential` | a non-blank value does not exist in another table's column |
| `compare` | `column op other` is false for two columns of the same row, such as `ship_date >= order_date` (`other=order_date;op=>=`; numbers or ISO dates) |
| `row_count_min` | the table has fewer rows than `min` |

Blank values are skipped by every check except `not_null`, so one problem is reported by one rule instead of by all of them. `error` rules block the run; `warn` rules are reported only.

## Results

The evaluation generates a clean customers and orders dataset, injects **220 defective rows** of ten known kinds into 2,540 rows, runs the rules, and compares what was flagged with what was injected.

| Rule set | Rules | Defects caught | Recall | Precision | False alarms on clean data |
|---|---|---|---|---|---|
| Hand-written control table | 10 | 210 / 220 | 0.955 | 1.000 | 0 |
| Auto-suggested from a clean sample | 18 | 166 / 220 | 0.755 | 1.000 | 0 |

Neither set is better everywhere. The per-defect view shows why:

| Injected defect | Hand-written | Auto-suggested |
|---|---|---|
| Blank email, bad country, invalid status, out-of-range amount, duplicates | 100% | 100% |
| Malformed email | 100% | 60% |
| Order pointing at a customer that does not exist | 100% | 0% |
| Signup date in the future | 100% | 0% |
| **Blank customer name** | **0%** | **100%** |

The useful finding is the last row. Nobody wrote a rule for blank names, so the hand-written set misses them completely, while the profiler suggested `not_null` on `name` only because it saw no blanks in clean data. The profiler cannot infer relationships or business meaning, which is why it misses orphans and future dates. A good rule set uses both: write the business rules, then let the profiler find the columns you forgot.

## Usage

```powershell
python -m dqcontrol generate                        # clean and dirty sample data under data/
python -m dqcontrol run --data data/dirty           # apply control/rules.csv, record the run, exit 1 if blocked
python -m dqcontrol run --data data/dirty --quarantine quarantine   # also write the failing rows
python -m dqcontrol suggest --data data/clean       # profile clean data and propose rules
python -m dqcontrol history                         # past runs from the audit trail
python -m dqcontrol evaluate                        # the table above, as JSON
python -m dqcontrol gate                            # exit 1 if detection quality falls below the floor (CI)
```

Run from a clone with `PYTHONPATH=src`, or `pip install -e .`. Tests: `pip install pytest && pytest`.

Example output on the dirty sample data:

```
FAIL  R02  customers.email        regex               10/510   @example.com | user@ | user@
FAIL  R08  orders.customer_id     referential         40/2040  C93400 | C95768 | C95601
...
run 1 recorded in audit.db; BLOCKED
```

## Audit trail

Every run writes to `audit.db` (SQLite): a `runs` table and a `results` table with one row per rule per run, including failed-row counts and a sample of offending values. Nothing is updated in place, so you can answer "what did the rules say last Tuesday?" from the file alone.

## Limitations

- The evaluation data is synthetic and the defects are ones I chose. Recall numbers describe this generator, not your data. What transfers is the method: inject known defects, count what is caught, count false alarms.
- Rules are deterministic row checks. Cross-column logic is limited to comparing two columns of the same row. There is no statistical drift detection and no streaming mode.
- Tables are read fully into memory, which is fine for files in the hundreds of thousands of rows and not beyond.
- The `unique` check flags the second and later occurrences, so which copy is "the duplicate" depends on row order.

## Why this exists

My day job includes building ingestion pipelines where every table is driven by a control table, with reusable data quality checks and a full audit trail. This is a small, open version of that pattern, plus the thing that is usually missing in practice: a way to measure whether the checks actually catch what they are meant to catch.

## License

MIT
