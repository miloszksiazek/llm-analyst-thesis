"""Unit tests for `broker.orders`.

The rebalance math is pure — no Alpaca client involved — so these tests
cover the only logic that needs to be correct before we ever go live.
Also covers the dry-run routing and the live-only idempotency gate.
"""

from __future__ import annotations

import json
from pathlib import Path

from broker.orders import (
    compute_rebalance, PlannedOrder, TARGET_WEIGHT,
    _dryrun_ledger_path, _has_live_ledger, _has_pending_ledger,
    _needs_work, _live_ledger_path,
    _latest_incomplete_run_dir, _find_run_dir,
    process_strategy, PendingLedgerError,
)
import broker.orders as orders_module


PICKS = ["AAPL", "MSFT", "JPM", "GOOGL"]


def _by_symbol(plan: list[PlannedOrder]) -> dict[str, PlannedOrder]:
    return {o.symbol: o for o in plan}


def test_flat_account_buys_target_in_each_pick():
    plan = compute_rebalance({}, PICKS, equity=100_000.0)
    bysym = _by_symbol(plan)
    assert set(bysym) == set(PICKS)
    target = 100_000.0 * TARGET_WEIGHT
    for sym in PICKS:
        assert bysym[sym].side == "buy"
        assert bysym[sym].reason == "new"
        assert bysym[sym].notional == target


def test_existing_pick_at_target_generates_no_order():
    target = 100_000.0 * TARGET_WEIGHT
    positions = {sym: target for sym in PICKS}
    plan = compute_rebalance(positions, PICKS, equity=100_000.0)
    assert plan == []


def test_overweight_pick_is_trimmed():
    target = 25_000.0
    # AAPL overweight, others at target
    positions = {"AAPL": 30_000.0, "MSFT": target, "JPM": target, "GOOGL": target}
    plan = compute_rebalance(positions, PICKS, equity=100_000.0)
    assert len(plan) == 1
    (o,) = plan
    assert o.symbol == "AAPL"
    assert o.side == "sell"
    assert o.reason == "trim"
    assert o.notional == 5_000.0


def test_underweight_pick_gets_top_up():
    target = 25_000.0
    positions = {"AAPL": 20_000.0, "MSFT": target, "JPM": target, "GOOGL": target}
    plan = compute_rebalance(positions, PICKS, equity=100_000.0)
    assert len(plan) == 1
    (o,) = plan
    assert o.symbol == "AAPL"
    assert o.side == "buy"
    assert o.reason == "top_up"
    assert o.notional == 5_000.0


def test_non_pick_positions_are_liquidated():
    positions = {"NVDA": 30_000.0, "AAPL": 25_000.0, "MSFT": 25_000.0,
                 "JPM": 25_000.0, "GOOGL": 25_000.0}
    plan = compute_rebalance(positions, PICKS, equity=130_000.0)
    bysym = _by_symbol(plan)
    # NVDA is liquidated; picks all underweight relative to new 32.5k target.
    assert bysym["NVDA"].side == "sell"
    assert bysym["NVDA"].reason == "liquidate"
    assert bysym["NVDA"].notional == 30_000.0
    for sym in PICKS:
        assert bysym[sym].side == "buy"
        assert bysym[sym].reason == "top_up"
        assert bysym[sym].notional == 130_000.0 * TARGET_WEIGHT - 25_000.0


def test_tiny_drift_is_ignored():
    # 1-cent drift per pick must not generate an order (below MIN_NOTIONAL).
    target = 25_000.0
    positions = {sym: target - 0.01 for sym in PICKS}
    plan = compute_rebalance(positions, PICKS, equity=100_000.0)
    assert plan == []


def test_full_rotation_liquidates_four_and_buys_four():
    # Prior-week picks {A,B,C,D} fully replaced by {E,F,G,H}.
    prev = ["A", "B", "C", "D"]
    new = ["E", "F", "G", "H"]
    positions = {sym: 25_000.0 for sym in prev}
    plan = compute_rebalance(positions, new, equity=100_000.0)
    bysym = _by_symbol(plan)
    assert set(bysym) == set(prev) | set(new)
    for sym in prev:
        assert bysym[sym].reason == "liquidate"
        assert bysym[sym].side == "sell"
        assert bysym[sym].notional == 25_000.0
    for sym in new:
        assert bysym[sym].reason == "new"
        assert bysym[sym].side == "buy"
        assert bysym[sym].notional == 25_000.0


def test_small_non_pick_leftover_is_ignored():
    # A 2-dollar stale position in a non-pick is below MIN_NOTIONAL; skip.
    positions = {"STALE": 2.0, "AAPL": 25_000.0, "MSFT": 25_000.0,
                 "JPM": 25_000.0, "GOOGL": 25_000.0}
    plan = compute_rebalance(positions, PICKS, equity=100_002.0)
    # Only tiny underweight top-ups allowed (0.50 per pick = below min),
    # STALE below min => no order expected.
    assert plan == []


# ── Dry-run routing + live-only idempotency ─────────────────────────────────

def _write(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj), encoding="utf-8")


def test_dryrun_path_lives_under_scratch(tmp_path, monkeypatch):
    # The path helper is deterministic — just assert the layout.
    p = _dryrun_ledger_path("2026-11-22", "claude_web")
    assert p.parent.parent.name == "orders_dryrun"
    assert p.parent.name == "2026-11-22"
    assert p.name == "claude_web.json"
    assert "data/scratch" in str(p)


def test_live_ledger_blocks_rerun(tmp_path):
    run_dir = tmp_path / "2026-11-22"
    live_path = _live_ledger_path(run_dir, "claude_web")
    _write(live_path, {"strategy": "claude_web", "live": True, "picks": []})
    assert _has_live_ledger(run_dir, "claude_web") is True


class _FakeTradingClient:
    """Fake Alpaca client for the pending-ledger tests."""

    def __init__(self, orders_since_entry: list | None = None):
        self._orders = orders_since_entry or []

    def get_account(self):
        class A: equity = "100000"
        return A()

    def get_all_positions(self):
        return []

    def get_orders(self, filter=None):  # noqa: A002 (match SDK kwarg)
        return list(self._orders)


def test_pending_with_submitted_ids_refuses(tmp_path, monkeypatch):
    """If the pending ledger records at least one submitted order id, the
    code MUST refuse — some orders may be live on Alpaca."""
    run_dir = tmp_path / "2027-01-10"  # Sunday
    live_path = _live_ledger_path(run_dir, "claude_web")
    _write(live_path, {
        "strategy": "claude_web", "live": True, "pending": True,
        "picks": ["AAPL", "MSFT", "JPM", "V"],
        "orders_submitted": [
            {"symbol": "MSFT", "id": "oid-MSFT", "status": "filled"},
        ],
    })
    monkeypatch.setattr(orders_module, "_make_client",
                        lambda _s: _FakeTradingClient(orders_since_entry=[]))

    try:
        process_strategy(
            strategy="claude_web",
            picks=["AAPL", "MSFT", "JPM", "V"],
            status="ok",
            run_dir=run_dir,
            live=True,
        )
    except PendingLedgerError as exc:
        assert "manual reconciliation" in str(exc).lower()
    else:
        raise AssertionError("expected PendingLedgerError")


def test_pending_no_ids_and_alpaca_empty_auto_retries(tmp_path, monkeypatch, caplog):
    """Pending ledger has no submitted ids AND Alpaca shows no orders since
    the entry session → auto-retry (log it) and run as if fresh."""
    run_dir = tmp_path / "2027-01-10"  # Sunday; entry = Mon 2027-01-11
    live_path = _live_ledger_path(run_dir, "claude_web")
    _write(live_path, {
        "strategy": "claude_web", "live": True, "pending": True,
        "picks": ["AAPL", "MSFT", "JPM", "V"],
        "orders_submitted": [],
        "note": "pending: before first submit (crashed)",
    })

    submits: list[str] = []
    def fake_submit(_c, order):
        submits.append(order.symbol)
        return {"id": f"oid-{order.symbol}", "status": "filled"}
    def fake_poll(_c, _id, timeout_s=30):
        return {"id": _id, "status": "filled", "filled_qty": 1,
                "filled_avg_price": 100.0, "filled_at": "x"}

    monkeypatch.setattr(orders_module, "_make_client",
                        lambda _s: _FakeTradingClient(orders_since_entry=[]))
    monkeypatch.setattr(orders_module, "_submit", fake_submit)
    monkeypatch.setattr(orders_module, "_poll_fill", fake_poll)

    caplog.set_level("INFO")
    rec = process_strategy(
        strategy="claude_web",
        picks=["AAPL", "MSFT", "JPM", "V"],
        status="ok",
        run_dir=run_dir,
        live=True,
    )
    final = json.loads(live_path.read_text())
    assert final["live"] is True and final["pending"] is False
    assert len(submits) == 4
    assert "auto-retr" in caplog.text.lower()


def test_pending_no_ids_but_alpaca_has_orders_refuses(tmp_path, monkeypatch):
    """Safety net: ledger has no ids but Alpaca shows some orders on this
    account since the entry session → refuse."""
    run_dir = tmp_path / "2027-01-10"
    live_path = _live_ledger_path(run_dir, "claude_web")
    _write(live_path, {
        "strategy": "claude_web", "live": True, "pending": True,
        "picks": ["AAPL", "MSFT", "JPM", "V"],
        "orders_submitted": [],
    })
    monkeypatch.setattr(
        orders_module, "_make_client",
        lambda _s: _FakeTradingClient(orders_since_entry=[{"id": "x", "symbol": "MSFT"}]),
    )

    try:
        process_strategy(
            strategy="claude_web", picks=["AAPL", "MSFT", "JPM", "V"],
            status="ok", run_dir=run_dir, live=True,
        )
    except PendingLedgerError:
        pass
    else:
        raise AssertionError("expected PendingLedgerError")


def test_reconciled_annotation_complete_skips(tmp_path, monkeypatch):
    """Operator annotation resolution=complete marks the pending ledger as
    done; no re-submit."""
    run_dir = tmp_path / "2027-01-10"
    live_path = _live_ledger_path(run_dir, "claude_web")
    _write(live_path, {"strategy": "claude_web", "live": True, "pending": True,
                        "orders_submitted": [{"id": "oid-X", "symbol": "MSFT"}]})
    ann_path = run_dir / "orders" / "claude_web.reconciled.json"
    _write(ann_path, {"resolution": "complete",
                       "operator": "miloksi",
                       "notes": "verified Alpaca holdings match target"})

    monkeypatch.setattr(orders_module, "_make_client", lambda _s: _FakeTradingClient())
    rec = process_strategy(
        strategy="claude_web", picks=["AAPL", "MSFT", "JPM", "V"],
        status="ok", run_dir=run_dir, live=True,
    )
    assert "skipped" in rec
    assert "complete" in rec["skipped"].lower()


def test_reconciled_annotation_retry_proceeds(tmp_path, monkeypatch):
    """Annotation resolution=retry overrides the "submitted ids" refusal."""
    run_dir = tmp_path / "2027-01-10"
    live_path = _live_ledger_path(run_dir, "claude_web")
    _write(live_path, {"strategy": "claude_web", "live": True, "pending": True,
                        "orders_submitted": [{"id": "oid-X", "symbol": "MSFT"}]})
    ann_path = run_dir / "orders" / "claude_web.reconciled.json"
    _write(ann_path, {"resolution": "retry",
                       "operator": "miloksi",
                       "notes": "manually cancelled oid-X on Alpaca"})

    submits: list[str] = []
    def fake_submit(_c, order):
        submits.append(order.symbol)
        return {"id": f"oid-{order.symbol}", "status": "filled"}
    monkeypatch.setattr(orders_module, "_make_client", lambda _s: _FakeTradingClient())
    monkeypatch.setattr(orders_module, "_submit", fake_submit)
    monkeypatch.setattr(orders_module, "_poll_fill",
                        lambda c, i, timeout_s=30: {"id": i, "status": "filled",
                                                     "filled_qty": 1,
                                                     "filled_avg_price": 100.0,
                                                     "filled_at": "x"})

    rec = process_strategy(
        strategy="claude_web", picks=["AAPL", "MSFT", "JPM", "V"],
        status="ok", run_dir=run_dir, live=True,
    )
    assert rec["live"] is True
    assert rec["pending"] is False
    assert len(submits) == 4


def test_pending_ledger_write_precedes_submit(tmp_path, monkeypatch):
    """The first _submit must happen only after a pending ledger is on disk,
    so a crash mid-submit leaves evidence that blocks a retry.
    """
    run_dir = tmp_path / "2026-11-22"

    write_log: list[Path] = []
    submit_log: list[str] = []

    class FakeClient:
        def get_account(self):
            class A: equity = "100000"
            return A()
        def get_all_positions(self): return []

    def fake_make_client(_s): return FakeClient()

    def fake_submit(_c, order):
        # Assert pending ledger exists on disk at this point
        pend = _live_ledger_path(run_dir, "claude_web")
        assert pend.exists(), "pending ledger must be written BEFORE first _submit"
        rec = json.loads(pend.read_text())
        assert rec.get("pending") is True
        submit_log.append(order.symbol)
        return {"id": "oid-" + order.symbol, "status": "filled"}

    def fake_poll(_c, _id, timeout_s=30):
        return {"id": _id, "status": "filled", "filled_qty": 1,
                "filled_avg_price": 100.0, "filled_at": "x"}

    monkeypatch.setattr(orders_module, "_make_client", fake_make_client)
    monkeypatch.setattr(orders_module, "_submit", fake_submit)
    monkeypatch.setattr(orders_module, "_poll_fill", fake_poll)

    rec = process_strategy(
        strategy="claude_web",
        picks=["AAPL", "MSFT", "JPM", "V"],
        status="ok",
        run_dir=run_dir,
        live=True,
    )
    # After completion the ledger must have pending=False.
    final = json.loads(_live_ledger_path(run_dir, "claude_web").read_text())
    assert final.get("live") is True
    assert final.get("pending") is False
    # Four submits made (all picks, flat account)
    assert len(submit_log) == 4


def test_dryrun_file_in_weekly_does_not_block_rerun(tmp_path):
    # A leftover dry-run ledger (live=false) mistakenly stored in
    # data/weekly/<run>/orders/ must not be treated as a submitted ledger.
    run_dir = tmp_path / "2026-11-22"
    _write(_live_ledger_path(run_dir, "claude_web"),
           {"strategy": "claude_web", "live": False, "picks": []})
    assert _has_live_ledger(run_dir, "claude_web") is False


def test_needs_work_true_when_no_live_ledgers(tmp_path):
    run_dir = tmp_path / "2026-11-22"
    run_dir.mkdir()
    summary = {"strategies": {"claude_web": {"status": "ok"},
                               "claude_noweb": {"status": "ok"},
                               "xgb": {"status": "ok"}}}
    assert _needs_work(run_dir, summary) is True


def test_needs_work_false_when_all_live_ledgers_present(tmp_path):
    run_dir = tmp_path / "2026-11-22"
    for s in ("claude_web", "claude_noweb", "xgb"):
        _write(_live_ledger_path(run_dir, s),
               {"strategy": s, "live": True, "picks": []})
    summary = {"strategies": {"claude_web": {}, "claude_noweb": {}, "xgb": {}}}
    assert _needs_work(run_dir, summary) is False


def test_needs_work_ignores_dryrun_file_at_live_path(tmp_path):
    # A stray live=false file at the live path still counts as missing.
    run_dir = tmp_path / "2026-11-22"
    for s in ("claude_web", "claude_noweb"):
        _write(_live_ledger_path(run_dir, s),
               {"strategy": s, "live": True, "picks": []})
    _write(_live_ledger_path(run_dir, "xgb"),
           {"strategy": "xgb", "live": False, "picks": []})
    summary = {"strategies": {"claude_web": {}, "claude_noweb": {}, "xgb": {}}}
    assert _needs_work(run_dir, summary) is True


# ── Default run_date resolution (external-scheduler path) ───────────────────

def _mk_weekly(tmp_path: Path, run_date: str, strategies: dict[str, bool]) -> Path:
    """Create data/weekly/<run_date>/summary.json and, for each strategy whose
    value is True, a live orders file under orders/<strategy>.json.
    """
    run_dir = tmp_path / run_date
    run_dir.mkdir(parents=True, exist_ok=True)
    _write(run_dir / "summary.json",
           {"strategies": {s: {"status": "ok"} for s in strategies}})
    for s, live in strategies.items():
        if live:
            _write(_live_ledger_path(run_dir, s),
                   {"strategy": s, "live": True, "picks": []})
    return run_dir


def test_latest_incomplete_run_dir_picks_newest_with_missing_live(tmp_path, monkeypatch):
    monkeypatch.setattr(orders_module, "_WEEKLY", tmp_path)
    older = _mk_weekly(tmp_path, "2026-11-15",
                       {"claude_web": True, "claude_noweb": True, "xgb": True})
    newer = _mk_weekly(tmp_path, "2026-11-22",
                       {"claude_web": True, "claude_noweb": False, "xgb": True})
    assert _latest_incomplete_run_dir() == newer
    assert _find_run_dir(None) == newer
    _ = older  # keep for clarity: older is fully submitted, must not be chosen


def test_latest_incomplete_skips_newest_when_fully_submitted(tmp_path, monkeypatch):
    # If the newest dir is fully submitted but an older one is incomplete,
    # pick the older. In practice we would not go live for an old week, but
    # the caller gets to decide – the selector must be truthful.
    monkeypatch.setattr(orders_module, "_WEEKLY", tmp_path)
    incomplete_old = _mk_weekly(tmp_path, "2026-11-15",
                                {"claude_web": False, "claude_noweb": True, "xgb": True})
    _mk_weekly(tmp_path, "2026-11-22",
               {"claude_web": True, "claude_noweb": True, "xgb": True})
    assert _latest_incomplete_run_dir() == incomplete_old


def test_latest_incomplete_returns_none_when_all_submitted(tmp_path, monkeypatch):
    monkeypatch.setattr(orders_module, "_WEEKLY", tmp_path)
    _mk_weekly(tmp_path, "2026-11-22",
               {"claude_web": True, "claude_noweb": True, "xgb": True})
    assert _latest_incomplete_run_dir() is None


def test_find_run_dir_falls_back_to_latest_when_nothing_incomplete(tmp_path, monkeypatch):
    # When every recent dir is fully submitted, _find_run_dir(None) still
    # returns the latest so the caller can log the clean "nothing to do" exit.
    monkeypatch.setattr(orders_module, "_WEEKLY", tmp_path)
    _mk_weekly(tmp_path, "2026-11-15",
               {"claude_web": True, "claude_noweb": True, "xgb": True})
    newest = _mk_weekly(tmp_path, "2026-11-22",
                        {"claude_web": True, "claude_noweb": True, "xgb": True})
    assert _find_run_dir(None) == newest


def test_latest_incomplete_ignores_non_date_dirs(tmp_path, monkeypatch):
    monkeypatch.setattr(orders_module, "_WEEKLY", tmp_path)
    (tmp_path / "notes").mkdir()  # stray non-date folder must be skipped
    run_dir = _mk_weekly(tmp_path, "2026-11-22",
                        {"claude_web": False, "claude_noweb": True, "xgb": True})
    assert _latest_incomplete_run_dir() == run_dir


def test_latest_incomplete_skips_dirs_without_summary(tmp_path, monkeypatch):
    # A half-baked data/weekly/<date>/ with no summary.json must not be
    # picked – there's nothing to submit against.
    monkeypatch.setattr(orders_module, "_WEEKLY", tmp_path)
    half_baked = tmp_path / "2026-11-22"
    half_baked.mkdir()
    older = _mk_weekly(tmp_path, "2026-11-15",
                      {"claude_web": False, "claude_noweb": False, "xgb": False})
    assert _latest_incomplete_run_dir() == older


# ── Mode banner (first log line is LIVE or DRY-RUN) ─────────────────────────

def test_run_logs_live_banner_first(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(orders_module, "_WEEKLY", tmp_path)
    monkeypatch.setattr(orders_module, "_ROOT", tmp_path)
    monkeypatch.setattr(orders_module, "_load_settings",
                        lambda: {"broker_live": True})
    _mk_weekly(tmp_path, "2026-11-22",
               {"claude_web": True, "claude_noweb": True, "xgb": True})
    with caplog.at_level("INFO", logger="broker.orders"):
        rc = orders_module.run(run_date=None, dry_run=False)
    assert rc == 0
    assert caplog.records, "expected at least one log record"
    first = caplog.records[0].getMessage()
    assert "LIVE" in first and "DRY-RUN" not in first


def test_run_logs_dryrun_banner_when_flag_off(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(orders_module, "_WEEKLY", tmp_path)
    monkeypatch.setattr(orders_module, "_ROOT", tmp_path)
    monkeypatch.setattr(orders_module, "_load_settings",
                        lambda: {"broker_live": False})
    _mk_weekly(tmp_path, "2026-11-22",
               {"claude_web": True, "claude_noweb": True, "xgb": True})
    with caplog.at_level("INFO", logger="broker.orders"):
        orders_module.run(run_date=None, dry_run=False)
    assert "DRY-RUN" in caplog.records[0].getMessage()


def test_run_logs_dryrun_banner_when_cli_override(tmp_path, monkeypatch, caplog):
    # broker_live=true but --dry-run forces DRY-RUN; banner must reflect that.
    monkeypatch.setattr(orders_module, "_WEEKLY", tmp_path)
    monkeypatch.setattr(orders_module, "_ROOT", tmp_path)
    monkeypatch.setattr(orders_module, "_load_settings",
                        lambda: {"broker_live": True})
    _mk_weekly(tmp_path, "2026-11-22",
               {"claude_web": True, "claude_noweb": True, "xgb": True})
    with caplog.at_level("INFO", logger="broker.orders"):
        orders_module.run(run_date=None, dry_run=True)
    assert "DRY-RUN" in caplog.records[0].getMessage()


# ── Non-zero exit when a strategy raises in the submission loop ─────────────

def test_run_returns_nonzero_when_any_strategy_raises(tmp_path, monkeypatch):
    """A green workflow with no ledgers is exactly the bug we saw on 2026-11-30:
    all three strategies raised inside the submission loop, the broad except
    swallowed the traceback, and `run()` still returned 0. After the fix,
    run() must return a non-zero exit code so Actions turns the job red."""
    monkeypatch.setattr(orders_module, "_WEEKLY", tmp_path)
    monkeypatch.setattr(orders_module, "_ROOT", tmp_path)
    monkeypatch.setattr(orders_module, "_load_settings",
                        lambda: {"broker_live": True})
    # Fresh weekly dir with picks for every strategy and no live ledgers.
    run_dir = _mk_weekly(tmp_path, "2026-11-29",
                        {"claude_web": False, "claude_noweb": False, "xgb": False})
    # Give each strategy actual picks so process_strategy enters the submit path.
    import json
    summary = {
        "strategies": {
            "claude_web":   {"status": "ok", "picks": ["AAPL", "MSFT", "JPM", "GOOGL"]},
            "claude_noweb": {"status": "ok", "picks": ["AAPL", "MSFT", "JPM", "GOOGL"]},
            "xgb":          {"status": "ok", "picks": ["AAPL", "MSFT", "JPM", "GOOGL"]},
        }
    }
    (run_dir / "summary.json").write_text(json.dumps(summary), encoding="utf-8")

    # Market-open gate must pass; make it look open and avoid real Alpaca.
    monkeypatch.setattr(orders_module, "_make_client", lambda strategy: object())
    monkeypatch.setattr(orders_module, "_market_is_open", lambda client: True)

    # Every strategy raises inside process_strategy – simulates the Nov 30 incident.
    def _boom(*args, **kwargs):
        raise RuntimeError("simulated Alpaca failure")
    monkeypatch.setattr(orders_module, "process_strategy", _boom)

    rc = orders_module.run(run_date=None, dry_run=False)
    assert rc != 0, "run() must exit non-zero when every strategy raised"
    # And no live ledgers should have been written.
    for s in orders_module.STRATEGIES:
        assert not _live_ledger_path(run_dir, s).exists()


def test_run_returns_nonzero_when_some_strategy_raises(tmp_path, monkeypatch):
    """A partial-failure run (one strategy down) must also be red – we never
    want a silent 'only 2 of 3 strategies traded this week' scenario."""
    monkeypatch.setattr(orders_module, "_WEEKLY", tmp_path)
    monkeypatch.setattr(orders_module, "_ROOT", tmp_path)
    monkeypatch.setattr(orders_module, "_load_settings",
                        lambda: {"broker_live": True})
    run_dir = _mk_weekly(tmp_path, "2026-11-29",
                        {"claude_web": False, "claude_noweb": False, "xgb": False})
    import json
    summary = {
        "strategies": {
            "claude_web":   {"status": "ok", "picks": ["AAPL", "MSFT", "JPM", "GOOGL"]},
            "claude_noweb": {"status": "ok", "picks": ["AAPL", "MSFT", "JPM", "GOOGL"]},
            "xgb":          {"status": "ok", "picks": ["AAPL", "MSFT", "JPM", "GOOGL"]},
        }
    }
    (run_dir / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    monkeypatch.setattr(orders_module, "_make_client", lambda strategy: object())
    monkeypatch.setattr(orders_module, "_market_is_open", lambda client: True)

    def _flaky(strategy, picks, status, run_dir, live):
        if strategy == "xgb":
            raise RuntimeError("simulated submit failure for xgb")
        # Simulate the two healthy strategies writing their live ledgers.
        p = _live_ledger_path(run_dir, strategy)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"strategy": strategy, "live": True, "picks": picks}),
                     encoding="utf-8")
        return {"strategy": strategy, "live": True}
    monkeypatch.setattr(orders_module, "process_strategy", _flaky)

    rc = orders_module.run(run_date=None, dry_run=False)
    assert rc != 0, "run() must exit non-zero if any strategy raised"
    # The two healthy strategies still committed their ledgers.
    for s in ("claude_web", "claude_noweb"):
        assert _has_live_ledger(run_dir, s)
    # The failed one did not.
    assert not _has_live_ledger(run_dir, "xgb")


# ── Liquidation uses close_position, not notional sell ─────────────────────

class _FakeOrder:
    def __init__(self, oid="o1", status="accepted"):
        self.id = oid
        self.status = status


class _FakeClient:
    """Records calls so we can assert close_position is used for liquidate
    and submit_order for everything else."""
    def __init__(self):
        self.close_calls: list[str] = []
        self.submit_calls: list = []

    def close_position(self, symbol):
        self.close_calls.append(symbol)
        return _FakeOrder(oid=f"close-{symbol}")

    def submit_order(self, req):
        self.submit_calls.append(req)
        return _FakeOrder(oid=f"submit-{req.symbol}")


def test_submit_liquidate_uses_close_position():
    """The 2026-11-30 rejection was 'insufficient qty available' because
    _submit converted a liquidation to a notional sell which Alpaca then
    re-divided by the live mark. close_position avoids that drift."""
    from broker.orders import _submit, PlannedOrder
    c = _FakeClient()
    order = PlannedOrder(symbol="GS", side="sell", notional=26705.02,
                         reason="liquidate")
    rec = _submit(c, order)
    assert c.close_calls == ["GS"]
    assert c.submit_calls == []
    assert rec["id"] == "close-GS"


def test_submit_trim_still_uses_notional_order():
    from broker.orders import _submit, PlannedOrder
    c = _FakeClient()
    order = PlannedOrder(symbol="GOOGL", side="sell", notional=1099.83,
                         reason="trim")
    rec = _submit(c, order)
    assert c.close_calls == []
    assert len(c.submit_calls) == 1
    req = c.submit_calls[0]
    assert req.symbol == "GOOGL"
    assert float(req.notional) == 1099.83
    assert rec["id"] == "submit-GOOGL"


def test_submit_buy_uses_notional_order():
    from broker.orders import _submit, PlannedOrder
    c = _FakeClient()
    order = PlannedOrder(symbol="AMZN", side="buy", notional=26526.46,
                         reason="new")
    rec = _submit(c, order)
    assert c.close_calls == []
    assert len(c.submit_calls) == 1
    assert c.submit_calls[0].symbol == "AMZN"
    assert rec["id"] == "submit-AMZN"


def test_run_returns_zero_on_market_closed(tmp_path, monkeypatch):
    """Market-closed is still a legitimate no-op (saves the retry for later).
    Not a failure; must stay green so cron doesn't spam us with alerts."""
    monkeypatch.setattr(orders_module, "_WEEKLY", tmp_path)
    monkeypatch.setattr(orders_module, "_ROOT", tmp_path)
    monkeypatch.setattr(orders_module, "_load_settings",
                        lambda: {"broker_live": True})
    _mk_weekly(tmp_path, "2026-11-29",
               {"claude_web": False, "claude_noweb": False, "xgb": False})
    monkeypatch.setattr(orders_module, "_make_client", lambda strategy: object())
    monkeypatch.setattr(orders_module, "_market_is_open", lambda client: False)

    rc = orders_module.run(run_date=None, dry_run=False)
    assert rc == 0, "market-closed path must stay green"
