import os
import sys

try:
    import pytest
except ImportError:  # minimal shim so tests also run via plain python imports
    import contextlib

    class _Pytest:
        @staticmethod
        @contextlib.contextmanager
        def raises(exc):
            try:
                yield
            except exc:
                return
            raise AssertionError(f"expected {exc.__name__}")

    pytest = _Pytest()

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from pipeline import (build_query, connect, generate_sales, quality_checks,  # noqa: E402
                      reconciliation_checks, run_query)


def test_generation_deterministic():
    a, b = generate_sales(500), generate_sales(500)
    assert a.equals(b) and len(a) == 500


def test_catalogue_rejects_raw_sql_and_unknown_names():
    for bad in (["revenue; DROP TABLE sales"], ["profit"], []):
        with pytest.raises(ValueError):
            build_query(bad, ["region"])
    with pytest.raises(ValueError):
        build_query(["revenue"], ["region; DROP TABLE sales"])
    with pytest.raises(ValueError):
        build_query(["revenue"], ["region"], role="superuser")


def test_rls_scope_is_parameterised_not_interpolated():
    sql, params = build_query(["revenue"], ["region"], role="south_manager")
    assert "South" not in sql and params == ["South"] and "?" in sql


def test_metrics_reconcile_across_breakdowns():
    checks, _ = reconciliation_checks(connect(generate_sales()))
    assert all(checks.values()), checks


def test_rls_role_sees_only_its_region_and_less_than_admin():
    con = connect(generate_sales())
    south = run_query(con, ["revenue", "orders"], ["region"], role="south_manager")
    admin_total = run_query(con, ["revenue"]).iloc[0]["revenue"]
    assert list(south["region"]) == ["South"]
    assert 0 < south["revenue"].sum() < admin_total


def test_aov_identity_and_repeat_rate_bounds():
    total = run_query(connect(generate_sales()),
                      ["revenue", "orders", "aov", "repeat_customer_rate"]).iloc[0]
    assert abs(total["aov"] * total["orders"] - total["revenue"]) < 0.01
    assert 0 <= total["repeat_customer_rate"] <= 1


def test_quality_checks_pass():
    assert all(quality_checks(generate_sales(1000)).values())
