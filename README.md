# Self-Service BI & Semantic Layer

**Status:** MVP built locally, not yet uploaded. Project 8 of 10 data projects. Synthetic data (seed 42) — no real sales.

Governed metric definitions so business users build reports by picking metrics + dimensions, never by writing raw SQL — every number reconciles.

## Architecture
```
METRICS catalogue   -> 5 governed metrics defined once (revenue, orders,
                       AOV, return rate, repeat-customer rate)
DIMENSIONS / ROLES  -> region, channel, category, month; admin /
                       south_manager / north_manager (row-level security)
build_query()       -> parameterised SQL from catalogue names only;
                       unknown names / raw SQL raise ValueError
run_query()         -> executes against SQLite sales table (8,000 orders)
reconciliation_checks() -> same metric across breakdowns + roles must match
main()              -> output/dashboard.html, data_quality_report.md,
                       sales.csv, semantic_layer.db
```

## Results (synthetic, seed 42)
- 8,000 orders placed · 7,370 completed · **revenue ₹15,35,04,048** (₹15.35 cr)
- **AOV ₹20,828** · return rate **7.9%** · repeat-customer rate **65.0%**
- West is the top region (₹3,99,86,386); Apparel has the worst return rate
  (18.2% vs 1.6% for Grocery) — the injected category signal is visible
- Row-level security: `south_manager` sees only South (₹3,69,75,949,
  1,781 orders), exactly matching admin's South slice; `north_manager`
  likewise sees only North (₹3,75,80,242)
- Data-quality checks: 6/6 PASS · reconciliation checks: 14/14 PASS
  (revenue/orders by region, channel, category and month all sum to the
  governed total; AOV × orders = revenue; catalogue = raw-table totals)
- Tests: 7/7 pass

## Run it
```bash
pip install pandas pytest
python src/pipeline.py
pytest -q
open output/dashboard.html
```

## Design decisions
- One governed definition per metric: returned orders are excluded from
  revenue/orders/AOV in the catalogue, so two analysts cannot disagree.
- Allow-list SQL generation: callers pass names, not SQL; the RLS region
  scope is a bound parameter (`region IN (?)`), never string interpolation.
- Repeat-customer rate is computed within the selected breakdown, so it is
  65.0% overall but ~21% inside a single region — documented, not a bug.
- SQLite now for portability; generated SQL is plain and PostgreSQL-ready.

## 60-second interview explanation
"Business users kept computing revenue differently, so I built a semantic
layer: five metrics defined once in a catalogue, and users pick metrics and
dimensions while the layer generates parameterised SQL — raw SQL from users
is rejected. Roles carry row-level security, so a south manager's report is
automatically scoped to the South and reconciles exactly with admin's South
slice. Fourteen reconciliation checks prove revenue and orders sum to the
same total across region, channel, category and month, and the dashboard
shows the catalogue plus per-role example reports."

## Roadmap
- [x] Metric catalogue, SQL generation, RLS demo, reconciliation, dashboard, tests
- [ ] Report-builder UI (Streamlit); saved reports and scheduled exports
- [ ] PostgreSQL + Power BI on top of the same governed definitions
- [ ] Metric versioning/lineage, query audit log, dbt semantic layer comparison

## Honesty note
Scaffolded and built with AI assistance; explained incrementally by visma rai.
Data is synthetic and labelled as such; metrics above are from the seed-42 run.
