"""Self-Service BI & Semantic Layer MVP (synthetic data, seed 42).

Governed metrics are defined ONCE in the METRICS catalogue below. Business
users pick metric + dimension names; the layer generates parameterised SQL
from that allow-list only -- no raw SQL ever comes from the user. Roles carry
a row-level-security (RLS) region scope that is injected into every query.
Outputs: output/dashboard.html, output/data_quality_report.md,
output/sales.csv, SQLite output/semantic_layer.db.
"""
import html
import os
import random
import sqlite3
from datetime import date, timedelta

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGIONS = ["North", "South", "East", "West"]
CHANNELS = ["Online", "Retail", "Partner"]
# category -> (unit-price range in INR, return probability)
CATEGORIES = {
    "Electronics": ((2000, 60000), 0.06),
    "Apparel": ((500, 5000), 0.18),
    "Home": ((800, 15000), 0.09),
    "Grocery": ((100, 2000), 0.02),
    "Beauty": ((300, 4000), 0.05),
}

# --- Governed metric catalogue: the single source of truth -----------------
# Every report, dashboard number and test reads these definitions; nobody
# re-derives "revenue" in their own SQL. Returned orders are excluded from
# revenue/orders/AOV everywhere, by definition, not by analyst habit.
_REVENUE = "SUM(CASE WHEN returned = 0 THEN revenue ELSE 0 END)"
_ORDERS = "SUM(CASE WHEN returned = 0 THEN 1 ELSE 0 END)"
METRICS = {
    "revenue": dict(
        label="Revenue (net, INR)", additive=True, sql=_REVENUE,
        definition="SUM(revenue) over non-returned orders; revenue = qty x unit price x (1 - discount)."),
    "orders": dict(
        label="Orders (completed)", additive=True, sql=_ORDERS,
        definition="COUNT of non-returned orders."),
    "aov": dict(
        label="Average order value (INR)", additive=False,
        sql=f"({_REVENUE}) * 1.0 / NULLIF({_ORDERS}, 0)",
        definition="Revenue / completed orders, from the governed definitions above."),
    "return_rate": dict(
        label="Return rate", additive=False, sql="AVG(CAST(returned AS REAL))",
        definition="Returned orders / all orders placed."),
    "repeat_customer_rate": dict(
        label="Repeat-customer rate", additive=False, sql=None,  # subquery metric, see build_query
        definition="Share of customers with >= 2 completed orders (within the selected breakdown)."),
}
DIMENSIONS = {
    "region": "region",
    "channel": "channel",
    "category": "category",
    "month": "strftime('%Y-%m', order_date)",
}
# Row-level security: role -> regions it may see (None = unrestricted admin).
ROLES = {
    "admin": None,
    "south_manager": ["South"],
    "north_manager": ["North"],
}


def generate_sales(n=8000, seed=42, n_customers=4000):
    rng = random.Random(seed)
    start = date(2026, 10, 1)
    rows = []
    for i in range(n):
        category = rng.choice(list(CATEGORIES))
        (lo, hi), return_p = CATEGORIES[category]
        qty = rng.randint(1, 4)
        unit_price = round(rng.uniform(lo, hi), 2)
        discount = rng.choice([0, 0, 0.05, 0.10, 0.15, 0.25])
        rows.append(dict(
            order_id=f"ORD{i:06d}",
            order_date=(start + timedelta(days=rng.randint(0, 89))).isoformat(),
            customer_id=f"CUST{rng.randint(0, n_customers - 1):04d}",
            region=rng.choice(REGIONS), channel=rng.choice(CHANNELS),
            category=category, quantity=qty, unit_price=unit_price,
            discount_pct=discount,
            revenue=round(qty * unit_price * (1 - discount), 2),
            returned=1 if rng.random() < return_p else 0,
        ))
    return pd.DataFrame(rows)


def _rls_clause(role):
    """Return (where_sql, params) for a role's region scope."""
    if role not in ROLES:
        raise ValueError(f"unknown role: {role!r}")
    regions = ROLES[role]
    if regions is None:
        return "", []
    return f"region IN ({', '.join('?' * len(regions))})", list(regions)


def build_query(metrics, dimensions=(), role="admin"):
    """Generate parameterised SQL from catalogue names only.

    Any metric/dimension not in the catalogue raises ValueError, so a caller
    can never smuggle raw SQL (e.g. "revenue; DROP TABLE sales") through.
    """
    metrics, dimensions = list(metrics), list(dimensions)
    for m in metrics:
        if m not in METRICS:
            raise ValueError(f"unknown metric: {m!r} (not in governed catalogue)")
    for d in dimensions:
        if d not in DIMENSIONS:
            raise ValueError(f"unknown dimension: {d!r} (not in governed catalogue)")
    if not metrics:
        raise ValueError("select at least one metric")
    where, params = _rls_clause(role)
    dim_select = [f"{DIMENSIONS[d]} AS {d}" for d in dimensions]
    plain = [m for m in metrics if METRICS[m]["sql"] is not None]
    select = dim_select + [f"{METRICS[m]['sql']} AS {m}" for m in plain]
    sql = f"SELECT {', '.join(select)} FROM sales"
    if where:
        sql += f" WHERE {where}"
    if dimensions:
        sql += f" GROUP BY {', '.join(DIMENSIONS[d] for d in dimensions)}"
    if "repeat_customer_rate" in metrics:
        # Per-customer order counts first, then share with >= 2, per group.
        inner_dims = [f"{DIMENSIONS[d]} AS {d}" for d in dimensions]
        inner = ("SELECT " + ", ".join(inner_dims + ["customer_id", "COUNT(*) AS cnt"])
                 + " FROM sales WHERE returned = 0"
                 + (f" AND {where}" if where else "")
                 + " GROUP BY " + ", ".join([DIMENSIONS[d] for d in dimensions] + ["customer_id"]))
        sub = ("SELECT " + ", ".join(dimensions + [
            "AVG(CASE WHEN cnt >= 2 THEN 1.0 ELSE 0.0 END) AS repeat_customer_rate"])
            + f" FROM ({inner})"
            + (f" GROUP BY {', '.join(dimensions)}" if dimensions else ""))
        if dimensions:
            join = " AND ".join(f"base.{d} = rep.{d}" for d in dimensions)
            sql = (f"SELECT base.*, rep.repeat_customer_rate FROM ({sql}) base "
                   f"LEFT JOIN ({sub}) rep ON {join}")
        else:
            sql = f"SELECT base.*, rep.repeat_customer_rate FROM ({sql}) base CROSS JOIN ({sub}) rep"
        params = params + params  # RLS scope applies to both halves
    if dimensions:
        sql += f" ORDER BY {', '.join(dimensions)}"
    return sql, params


def run_query(con, metrics, dimensions=(), role="admin"):
    sql, params = build_query(metrics, dimensions, role)
    return pd.read_sql_query(sql, con, params=params)


def connect(sales):
    con = sqlite3.connect(":memory:")
    sales.to_sql("sales", con, index=False)
    return con


def quality_checks(sales):
    return {
        "no duplicate order ids": sales["order_id"].is_unique,
        "no nulls in key columns": bool(sales[["order_id", "customer_id", "region",
                                               "revenue"]].notna().all().all()),
        "positive revenue": bool((sales["revenue"] > 0).all()),
        "returned flag is 0/1": bool(sales["returned"].isin([0, 1]).all()),
        "regions within governed list": bool(sales["region"].isin(REGIONS).all()),
        "revenue = qty x price x (1 - discount)": bool(
            (sales["revenue"] - (sales["quantity"] * sales["unit_price"]
                                 * (1 - sales["discount_pct"])).round(2)).abs().max() <= 0.011),  # 1-paisa rounding
    }


def reconciliation_checks(con):
    """Same governed metric must reconcile across every breakdown and role."""
    checks = {}
    total = run_query(con, ["revenue", "orders", "aov", "return_rate",
                            "repeat_customer_rate"]).iloc[0]
    for dim in DIMENSIONS:
        by = run_query(con, ["revenue", "orders"], [dim])
        checks[f"revenue by {dim} sums to total"] = bool(
            abs(by["revenue"].sum() - total["revenue"]) < 0.01)
        checks[f"orders by {dim} sums to total"] = bool(
            by["orders"].sum() == total["orders"])
    checks["AOV x orders = revenue"] = bool(
        abs(total["aov"] * total["orders"] - total["revenue"]) < 0.01)
    raw = pd.read_sql_query(
        "SELECT SUM(CASE WHEN returned=0 THEN revenue ELSE 0 END) rev, "
        "AVG(CAST(returned AS REAL)) rr FROM sales", con).iloc[0]
    checks["catalogue revenue = raw-table total"] = bool(abs(raw["rev"] - total["revenue"]) < 0.01)
    checks["catalogue return_rate = raw-table rate"] = bool(abs(raw["rr"] - total["return_rate"]) < 1e-9)
    south = run_query(con, ["revenue"], ["region"], role="south_manager")
    admin_south = run_query(con, ["revenue"], ["region"]).set_index("region").loc["South", "revenue"]
    checks["RLS: south_manager sees only South"] = bool(list(south["region"]) == ["South"])
    checks["RLS: south_manager revenue = admin's South slice"] = bool(
        abs(south["revenue"].iloc[0] - admin_south) < 0.01)
    checks["repeat_customer_rate within [0, 1]"] = bool(0 <= total["repeat_customer_rate"] <= 1)
    return checks, total


def _table(df, money=(), pct=()):
    df = df.copy()
    for c in money:
        df[c] = df[c].map(lambda v: f"₹{v:,.0f}")
    for c in pct:
        df[c] = df[c].map(lambda v: f"{v * 100:.1f}%")
    return df.to_html(index=False, border=1)


def main():
    sales = generate_sales()
    con = connect(sales)
    dq, (recon, total) = quality_checks(sales), reconciliation_checks(con)
    by_region = run_query(con, ["revenue", "orders", "aov", "return_rate",
                                "repeat_customer_rate"], ["region"])
    by_channel = run_query(con, ["revenue", "orders", "aov", "return_rate"], ["channel"])
    by_category = run_query(con, ["revenue", "orders", "return_rate"], ["category"])
    role_reports = {role: run_query(con, ["revenue", "orders", "aov", "return_rate"],
                                    ["region"], role=role) for role in ROLES}
    example_sql, _ = build_query(["revenue", "aov"], ["region", "channel"], role="south_manager")

    out = os.path.join(ROOT, "output")
    os.makedirs(out, exist_ok=True)
    sales.to_csv(os.path.join(out, "sales.csv"), index=False)
    db = sqlite3.connect(os.path.join(out, "semantic_layer.db"))
    sales.to_sql("sales", db, if_exists="replace", index=False)
    db.close()
    report = "# Data quality & reconciliation report\n\n## Data quality\n" + "\n".join(
        f"- {'PASS' if ok else 'FAIL'}: {name}" for name, ok in dq.items())
    report += "\n\n## Metric reconciliation (governed catalogue)\n" + "\n".join(
        f"- {'PASS' if ok else 'FAIL'}: {name}" for name, ok in recon.items()) + "\n"
    open(os.path.join(out, "data_quality_report.md"), "w").write(report)

    catalogue = pd.DataFrame(
        [(m, v["label"], v["definition"], "yes" if v["additive"] else "no")
         for m, v in METRICS.items()],
        columns=["metric", "label", "governed definition", "additive"])
    roles_html = "".join(
        f"<h3>Role: {role} (sees: {', '.join(ROLES[role]) if ROLES[role] else 'all regions'})</h3>"
        + _table(df, money=["revenue", "aov"], pct=["return_rate"])
        for role, df in role_reports.items())
    page = f"""<html><head><title>Self-Service BI &amp; Semantic Layer</title></head>
<body style="font-family:sans-serif;max-width:900px;margin:2rem auto">
<h1>Self-Service BI &amp; Semantic Layer</h1>
<p>Synthetic data (seed 42), {len(sales):,} orders. Users pick governed metrics +
dimensions; the layer generates the SQL. No raw SQL from users.</p>
<p>Revenue: <b>₹{total['revenue']:,.0f}</b> · Completed orders: {int(total['orders']):,} ·
AOV: ₹{total['aov']:,.0f} · Return rate: {total['return_rate'] * 100:.1f}% ·
Repeat-customer rate: {total['repeat_customer_rate'] * 100:.1f}%</p>
<h2>Governed metric catalogue</h2>{catalogue.to_html(index=False, border=1)}
<h2>Revenue by region</h2>{_table(by_region, money=["revenue", "aov"], pct=["return_rate", "repeat_customer_rate"])}
<h2>By channel</h2>{_table(by_channel, money=["revenue", "aov"], pct=["return_rate"])}
<h2>By category</h2>{_table(by_category, money=["revenue"], pct=["return_rate"])}
<h2>Example reports per role (row-level security)</h2>{roles_html}
<h2>Generated SQL example (south_manager, revenue + AOV by region/channel)</h2>
<pre>{html.escape(example_sql)}</pre>
<p>Region scope is a bound parameter, never string-interpolated user input.</p>
</body></html>"""
    open(os.path.join(out, "dashboard.html"), "w").write(page)

    metrics = dict(
        orders_placed=len(sales), revenue=round(float(total["revenue"]), 2),
        completed_orders=int(total["orders"]), aov=round(float(total["aov"]), 2),
        return_rate_pct=round(float(total["return_rate"]) * 100, 2),
        repeat_customer_rate_pct=round(float(total["repeat_customer_rate"]) * 100, 2),
        south_revenue=round(float(role_reports["south_manager"]["revenue"].sum()), 2),
        north_revenue=round(float(role_reports["north_manager"]["revenue"].sum()), 2),
        dq_pass=f"{sum(dq.values())}/{len(dq)}",
        recon_pass=f"{sum(recon.values())}/{len(recon)}",
    )
    print(metrics)
    print("checks:", {**dq, **recon})
    return metrics


if __name__ == "__main__":
    main()
