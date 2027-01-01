#!/usr/bin/env python3
"""Build the interactive standalone HTML Trading Portfolio Tearsheet."""
import datetime
import json
import math
import sqlite3
import statistics
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

DB_PATH = "/home/ubuntu/repos/faide/faide-trader/faide-trader-backend/faide_trader.db"
OUT_PATH = Path("/home/ubuntu/repos/trading-portfolio-report/index.html")


def fetch_benchmarks(start_ts: int, end_ts: int) -> dict:
    specs = [
        ("sp500", "^GSPC", "S&P 500", "#f59e0b"),
        ("ndx", "^NDX", "Nasdaq 100", "#a855f7"),
        ("btc", "BTC-USD", "Bitcoin (BTC)", "#f97316"),
        ("qai", "QAI", "Hedge Fund Index (QAI)", "#06b6d4"),
        ("dbmf", "DBMF", "Managed Futures (DBMF)", "#ec4899"),
    ]
    out = {}
    for key, sym, label, color in specs:
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?period1={start_ts}&period2={end_ts}&interval=1d"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            d = json.loads(resp.read())
        res = d["chart"]["result"][0]
        ts = res["timestamp"]
        cl = res["indicators"]["quote"][0]["close"]
        series = {}
        for t, c in zip(ts, cl):
            if c is not None:
                dt = datetime.datetime.fromtimestamp(t, datetime.UTC).strftime("%Y-%m-%d")
                series[dt] = round(float(c), 4)
        out[key] = {"key": key, "symbol": sym, "label": label, "color": color, "prices": series}
    return out


def compute_entity_metrics(trades, transactions, initial_balance, all_dates_range, is_portfolio=False):
    """Compute comprehensive, accurate trading + cash-flow metrics."""
    # Cash flows
    total_deposits = sum(tx["amount"] for tx in transactions if tx["type"] == "deposit")
    total_withdrawals = sum(tx["amount"] for tx in transactions if tx["type"] == "withdrawal")
    total_tin = sum(tx["amount"] for tx in transactions if tx["type"] == "transfer_in")
    total_tout = sum(tx["amount"] for tx in transactions if tx["type"] == "transfer_out")
    total_transfers = max(total_tin, total_tout)
    net_flows = (total_deposits + total_tin) - (total_withdrawals + total_tout)
    net_external_flows = total_deposits - total_withdrawals

    # Trades sorted chronologically
    trades_sorted = sorted(trades, key=lambda t: t["ts"])
    pnls = [t["pnl"] for t in trades_sorted]
    fees = [t["fee"] for t in trades_sorted]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p <= 0]

    total_trades = len(trades_sorted)
    win_count = len(wins)
    loss_count = len(losses)
    total_fees = sum(fees)
    net_pnl = sum(pnls)
    gross_pnl = net_pnl + total_fees
    win_rate = (win_count / total_trades * 100.0) if total_trades else 0.0
    avg_win = (sum(wins) / win_count) if win_count else 0.0
    avg_loss = (sum(losses) / loss_count) if loss_count else 0.0
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else (99.99 if gross_profit > 0 else 0.0)
    payoff_ratio = (avg_win / abs(avg_loss)) if avg_loss < 0 else 0.0
    avg_trade = (net_pnl / total_trades) if total_trades else 0.0
    expectancy = (win_rate / 100.0) * avg_win + (1.0 - win_rate / 100.0) * avg_loss if total_trades else 0.0

    # Max consecutive wins / losses
    max_cw = max_cl = cw = cl = 0
    for p in pnls:
        if p > 0:
            cw += 1
            cl = 0
            max_cw = max(max_cw, cw)
        else:
            cl += 1
            cw = 0
            max_cl = max(max_cl, cl)

    # Outlier-filtered best/worst trade (same MAD rule as backend)
    best_trade = max(pnls) if pnls else 0.0
    worst_trade = min(pnls) if pnls else 0.0
    if len(pnls) >= 20:
        mags = [abs(p) for p in pnls]
        med = statistics.median(mags)
        mad = statistics.median([abs(m - med) for m in mags])
        thresh = (med + 40.0 * mad * 1.4826) if mad > 0 else (med * 40.0 if med > 0 else float("inf"))
        clean = [p for p in pnls if abs(p) <= thresh] or pnls
        best_trade = max(clean)
        worst_trade = min(clean)

    # Daily aggregation
    daily_pnl_map = defaultdict(float)
    daily_trades_map = defaultdict(int)
    daily_wins_map = defaultdict(int)
    daily_dep_map = defaultdict(float)
    daily_wd_map = defaultdict(float)
    daily_tin_map = defaultdict(float)
    daily_tout_map = defaultdict(float)

    for t in trades_sorted:
        d = t["date"]
        daily_pnl_map[d] += t["pnl"]
        daily_trades_map[d] += 1
        if t["pnl"] > 0:
            daily_wins_map[d] += 1

    for tx in transactions:
        d = tx["date"]
        if tx["type"] == "deposit":
            daily_dep_map[d] += tx["amount"]
        elif tx["type"] == "withdrawal":
            daily_wd_map[d] += tx["amount"]
        elif tx["type"] == "transfer_in":
            daily_tin_map[d] += tx["amount"]
        elif tx["type"] == "transfer_out":
            daily_tout_map[d] += tx["amount"]

    active_dates = sorted(set(daily_pnl_map.keys()) | set(daily_dep_map.keys()) | set(daily_wd_map.keys()) | set(daily_tin_map.keys()) | set(daily_tout_map.keys()))

    # Build daily equity curve on active dates
    curve = []
    cum_pnl = 0.0
    cum_flows = 0.0
    peak_trading = initial_balance
    peak_bal = initial_balance
    max_dd_trading = 0.0
    max_dd_trading_pct = 0.0
    max_dd_trading_date = None
    max_dd_flows = 0.0
    max_dd_flows_pct = 0.0
    max_dd_flows_date = None

    # Capital base for percentage return:
    # - Portfolio: external capital funded = initial_balance + total_deposits (internal transfers net to $0)
    # - Individual account: initial_balance + total_deposits + total_tin
    capital_base = initial_balance + total_deposits + (0.0 if is_portfolio else total_tin)
    if capital_base <= 0:
        capital_base = max(abs(net_pnl), 1000.0)

    for d in active_dates:
        dp = daily_pnl_map[d]
        dep = daily_dep_map[d]
        wd = daily_wd_map[d]
        tin = daily_tin_map[d]
        tout = daily_tout_map[d]
        cum_pnl += dp
        cum_flows += (dep + tin) - (wd + tout)
        trading_eq = initial_balance + cum_pnl
        bal = initial_balance + cum_pnl + cum_flows

        if trading_eq > peak_trading:
            peak_trading = trading_eq
        dd_t = max(0.0, peak_trading - trading_eq)
        dd_t_pct = (dd_t / peak_trading * 100.0) if peak_trading > 100 else 0.0
        if dd_t > max_dd_trading:
            max_dd_trading = dd_t
            max_dd_trading_date = d
        if dd_t >= 100 and dd_t_pct > max_dd_trading_pct:
            max_dd_trading_pct = dd_t_pct

        if bal > peak_bal:
            peak_bal = bal
        dd_f = max(0.0, peak_bal - bal)
        dd_f_pct = (dd_f / peak_bal * 100.0) if peak_bal > 100 else 0.0
        if dd_f > max_dd_flows:
            max_dd_flows = dd_f
            max_dd_flows_date = d
        if dd_f >= 100 and dd_f_pct > max_dd_flows_pct:
            max_dd_flows_pct = dd_f_pct

        curve.append({
            "date": d,
            "daily_pnl": round(dp, 2),
            "cum_pnl": round(cum_pnl, 2),
            "balance": round(bal, 2),
            "trading_eq": round(trading_eq, 2),
            "dd_trading": round(dd_t, 2),
            "dd_flows": round(dd_f, 2),
            "deposits": round(dep, 2),
            "withdrawals": round(wd, 2),
            "transfers": round(max(tin, tout), 2),
            "trades": daily_trades_map[d],
            "wins": daily_wins_map[d],
        })

    # Trading days & calendar days
    trading_days = sorted(daily_pnl_map.keys())
    num_trading_days = len(trading_days)
    if trading_days:
        d0 = datetime.date.fromisoformat(trading_days[0])
        d1 = datetime.date.fromisoformat(trading_days[-1])
        cal_days = max((d1 - d0).days + 1, 1)
    else:
        cal_days = 0

    daily_vals = [daily_pnl_map[d] for d in trading_days]
    avg_daily_pnl_active = (net_pnl / num_trading_days) if num_trading_days else 0.0
    avg_daily_pnl_cal = (net_pnl / cal_days) if cal_days else 0.0
    median_daily_pnl = statistics.median(daily_vals) if daily_vals else 0.0
    green_days = sum(1 for v in daily_vals if v > 0)
    green_days_pct = (green_days / num_trading_days * 100.0) if num_trading_days else 0.0

    best_day_date = max(daily_pnl_map, key=lambda k: daily_pnl_map[k]) if daily_pnl_map else None
    worst_day_date = min(daily_pnl_map, key=lambda k: daily_pnl_map[k]) if daily_pnl_map else None
    best_day_pnl = daily_pnl_map[best_day_date] if best_day_date else 0.0
    worst_day_pnl = daily_pnl_map[worst_day_date] if worst_day_date else 0.0

    # Monthly aggregation
    monthly_map = defaultdict(float)
    for d, v in daily_pnl_map.items():
        monthly_map[d[:7]] += v
    best_month = max(monthly_map, key=lambda k: monthly_map[k]) if monthly_map else None
    worst_month = min(monthly_map, key=lambda k: monthly_map[k]) if monthly_map else None
    best_month_pnl = monthly_map[best_month] if best_month else 0.0
    worst_month_pnl = monthly_map[worst_month] if worst_month else 0.0
    pos_months = sum(1 for v in monthly_map.values() if v > 0)
    pos_months_pct = (pos_months / len(monthly_map) * 100.0) if monthly_map else 0.0

    # True daily-return Sharpe, Sortino, Volatility, CAGR, Calmar, Recovery Factor
    # Use daily P&L divided by capital_base (total capital funded = initial + deposits + transfer_in)
    if len(daily_vals) > 1 and capital_base > 0:
        daily_rets = [v / capital_base for v in daily_vals]
        mean_r = sum(daily_rets) / len(daily_rets)
        var_r = sum((r - mean_r) ** 2 for r in daily_rets) / (len(daily_rets) - 1)
        std_r = math.sqrt(var_r)
        ann_vol = std_r * math.sqrt(252) * 100.0
        sharpe_daily = (mean_r / std_r * math.sqrt(252)) if std_r > 0 else 0.0
        neg_rets = [r for r in daily_rets if r < 0]
        if len(neg_rets) > 1:
            ds_std = math.sqrt(sum(r * r for r in neg_rets) / len(neg_rets))
            sortino_daily = (mean_r / ds_std * math.sqrt(252)) if ds_std > 0 else 0.0
        else:
            sortino_daily = 0.0
    else:
        ann_vol = sharpe_daily = sortino_daily = 0.0

    roi_deposited = (net_pnl / capital_base * 100.0) if (capital_base > 0 and total_trades > 0) else 0.0
    years = cal_days / 365.25 if cal_days > 0 else 0.0
    if years >= 0.08 and capital_base > 0 and total_trades > 0 and (1.0 + net_pnl / capital_base) > 0:
        cagr = ((1.0 + net_pnl / capital_base) ** (1.0 / years) - 1.0) * 100.0
    else:
        cagr = 0.0

    recovery_factor = (net_pnl / max_dd_trading) if max_dd_trading > 0 else 0.0
    calmar = (cagr / max_dd_trading_pct) if max_dd_trading_pct > 0 else 0.0
    ending_balance = initial_balance + net_pnl + net_flows

    return {
        "stats": {
            "initial_balance": round(initial_balance, 2),
            "ending_balance": round(ending_balance, 2),
            "capital_base": round(capital_base, 2),
            "net_pnl": round(net_pnl, 2),
            "gross_pnl": round(gross_pnl, 2),
            "total_fees": round(total_fees, 2),
            "roi_deposited": round(roi_deposited, 2),
            "cagr": round(cagr, 2),
            "avg_daily_pnl_active": round(avg_daily_pnl_active, 2),
            "avg_daily_pnl_cal": round(avg_daily_pnl_cal, 2),
            "median_daily_pnl": round(median_daily_pnl, 2),
            "trading_days": num_trading_days,
            "calendar_days": cal_days,
            "green_days": green_days,
            "green_days_pct": round(green_days_pct, 1),
            "total_trades": total_trades,
            "win_count": win_count,
            "loss_count": loss_count,
            "win_rate": round(win_rate, 2),
            "avg_trade": round(avg_trade, 2),
            "avg_win": round(avg_win, 2),
            "avg_loss": round(avg_loss, 2),
            "expectancy": round(expectancy, 2),
            "profit_factor": round(profit_factor, 2),
            "payoff_ratio": round(payoff_ratio, 2),
            "best_trade": round(best_trade, 2),
            "worst_trade": round(worst_trade, 2),
            "max_consec_wins": max_cw,
            "max_consec_losses": max_cl,
            "sharpe_daily": round(sharpe_daily, 2),
            "sortino_daily": round(sortino_daily, 2),
            "calmar": round(calmar, 2),
            "recovery_factor": round(recovery_factor, 2),
            "ann_vol": round(ann_vol, 2),
            "max_dd_trading": round(max_dd_trading, 2),
            "max_dd_trading_pct": round(max_dd_trading_pct, 2),
            "max_dd_trading_date": max_dd_trading_date,
            "max_dd_flows": round(max_dd_flows, 2),
            "max_dd_flows_pct": round(max_dd_flows_pct, 2),
            "max_dd_flows_date": max_dd_flows_date,
            "best_day_pnl": round(best_day_pnl, 2),
            "best_day_date": best_day_date,
            "worst_day_pnl": round(worst_day_pnl, 2),
            "worst_day_date": worst_day_date,
            "best_month_pnl": round(best_month_pnl, 2),
            "best_month": best_month,
            "worst_month_pnl": round(worst_month_pnl, 2),
            "worst_month": worst_month,
            "pos_months": pos_months,
            "total_months": len(monthly_map),
            "pos_months_pct": round(pos_months_pct, 1),
            "total_deposits": round(total_deposits, 2),
            "total_withdrawals": round(total_withdrawals, 2),
            "total_transfers": round(total_transfers, 2),
            "net_flows": round(net_flows, 2),
            "net_external_flows": round(net_external_flows, 2),
        },
        "curve": curve,
        "monthly": {k: round(v, 2) for k, v in sorted(monthly_map.items())},
    }


def main():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    p_row = cur.execute("SELECT id, name, description FROM portfolios WHERE id = 1").fetchone()
    portfolio_name = p_row[1] if p_row else "Trading Portfolio"

    acc_rows = cur.execute(
        "SELECT id, name, exchange, initial_balance, current_balance FROM accounts WHERE portfolio_id = 1 ORDER BY id"
    ).fetchall()

    palette = {
        1: "#38bdf8",  # Bitget - sky
        2: "#a78bfa",  # Phemex - violet
        3: "#fbbf24",  # Kraken - amber
        4: "#34d399",  # PU Prime - emerald
        5: "#fb7185",  # Margin - rose
    }

    all_trades = []
    all_txs = []
    entities = {}
    account_meta = []

    for aid, name, exchange, init_b, curr_b in acc_rows:
        bot_ids = [r[0] for r in cur.execute("SELECT id FROM bots WHERE account_id = ?", (aid,)).fetchall()]
        trades = []
        if bot_ids:
            ph = ",".join("?" * len(bot_ids))
            for t_pnl, t_fee, t_entry, t_exit in cur.execute(
                f"SELECT pnl, fee, entry_time, exit_time FROM trades WHERE bot_id IN ({ph})", bot_ids
            ).fetchall():
                ts = t_exit or t_entry
                trades.append({"pnl": float(t_pnl), "fee": float(t_fee or 0.0), "ts": ts, "date": ts[:10]})
        txs = []
        for tx_id, tx_type, tx_amt, tx_note, tx_date in cur.execute(
            "SELECT id, type, amount, note, date FROM transactions WHERE account_id = ? ORDER BY date DESC, id DESC",
            (aid,),
        ).fetchall():
            tx_obj = {
                "id": tx_id,
                "account_id": aid,
                "account_name": name,
                "type": tx_type,
                "amount": round(float(tx_amt), 2),
                "note": tx_note or "",
                "date": tx_date[:10],
            }
            txs.append(tx_obj)

        all_trades.extend(trades)
        all_txs.extend(txs)
        m = compute_entity_metrics(trades, txs, float(init_b or 0.0), None)
        key = f"acc_{aid}"
        entities[key] = {
            "key": key,
            "id": aid,
            "name": name,
            "exchange": exchange.replace("_", " ").upper(),
            "color": palette.get(aid, "#94a3b8"),
            "bot_count": len(bot_ids),
            **m,
        }
        account_meta.append({
            "key": key,
            "id": aid,
            "name": name,
            "exchange": exchange.replace("_", " ").upper(),
            "color": palette.get(aid, "#94a3b8"),
            "bot_count": len(bot_ids),
        })

    # Portfolio combined
    tot_init = sum(float(r[3] or 0.0) for r in acc_rows)
    port_m = compute_entity_metrics(all_trades, all_txs, tot_init, None, is_portfolio=True)
    entities["portfolio"] = {
        "key": "portfolio",
        "id": 0,
        "name": "All Portfolio (Combined)",
        "exchange": "5 ACCOUNTS",
        "color": "#3b82f6",
        "bot_count": sum(a["bot_count"] for a in account_meta),
        **port_m,
    }

    # Fetch real Yahoo Finance benchmarks (May 1, 2024 -> Dec 31, 2026)
    benchmarks = fetch_benchmarks(1714521600, 1798675200)

    # Sort all transactions descending
    all_txs.sort(key=lambda x: (x["date"], x["id"]), reverse=True)

    payload = {
        "generated_at": datetime.datetime.now().strftime("%b %d, %Y %I:%M %p"),
        "portfolio_name": portfolio_name,
        "period_label": "May 2024 — Dec 29, 2026",
        "accounts": account_meta,
        "entities": entities,
        "benchmarks": benchmarks,
        "transactions": all_txs,
    }

    data_json = json.dumps(payload, separators=(",", ":"))
    html = HTML_TEMPLATE.replace("__REPORT_DATA__", data_json)
    OUT_PATH.write_text(html, encoding="utf-8")
    print(f"Wrote {OUT_PATH} ({OUT_PATH.stat().st_size:,} bytes)")


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Trading Portfolio — Interactive Performance Tearsheet</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap" rel="stylesheet">
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.3/dist/chart.umd.min.js"></script>
<style>
  :root {
    --bg: #070b14;
    --surface: #0e1525;
    --surface-2: #141e33;
    --surface-3: #1b2842;
    --border: rgba(148, 163, 184, 0.14);
    --border-strong: rgba(148, 163, 184, 0.28);
    --text: #f1f5f9;
    --text-muted: #94a3b8;
    --text-dim: #64748b;
    --green: #34d399;
    --green-soft: rgba(52, 211, 153, 0.14);
    --red: #f87171;
    --red-soft: rgba(248, 113, 113, 0.14);
    --blue: #60a5fa;
    --blue-soft: rgba(96, 165, 250, 0.15);
    --amber: #fbbf24;
    --amber-soft: rgba(251, 191, 36, 0.14);
    --violet: #a78bfa;
    --radius: 14px;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    background: radial-gradient(1200px 600px at 15% -10%, rgba(59,130,246,0.12), transparent 60%),
                radial-gradient(900px 500px at 85% 0%, rgba(16,185,129,0.08), transparent 55%),
                var(--bg);
    color: var(--text);
    line-height: 1.5;
    min-height: 100vh;
    padding: 28px 20px 64px;
  }
  .mono { font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, monospace; }
  .container { max-width: 1320px; margin: 0 auto; }

  /* Header */
  .topbar {
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-end; gap: 16px;
    padding-bottom: 20px; margin-bottom: 24px; border-bottom: 1px solid var(--border);
  }
  .brand-row { display: flex; align-items: center; gap: 10px; margin-bottom: 6px; }
  .pill {
    display: inline-flex; align-items: center; gap: 6px; font-size: 11px; font-weight: 600;
    letter-spacing: 0.06em; text-transform: uppercase; padding: 4px 10px; border-radius: 999px;
    background: var(--blue-soft); color: var(--blue); border: 1px solid rgba(96,165,250,0.28);
  }
  .pill.live { background: var(--green-soft); color: var(--green); border-color: rgba(52,211,153,0.3); }
  .dot { width: 7px; height: 7px; border-radius: 50%; background: currentColor; }
  h1 { font-size: 1.9rem; font-weight: 700; letter-spacing: -0.02em; }
  .subtitle { color: var(--text-muted); font-size: 0.92rem; margin-top: 3px; }
  .meta-right { text-align: right; font-size: 0.8rem; color: var(--text-dim); }

  /* Hero split: Pure P&L vs Cash Flows */
  .hero-grid {
    display: grid; grid-template-columns: 1.35fr 1fr; gap: 16px; margin-bottom: 24px;
  }
  @media (max-width: 900px) { .hero-grid { grid-template-columns: 1fr; } }
  .hero-card {
    background: linear-gradient(180deg, rgba(20,30,51,0.92), rgba(14,21,37,0.95));
    border: 1px solid var(--border); border-radius: var(--radius); padding: 20px 22px;
    position: relative; overflow: hidden;
  }
  .hero-card::before {
    content: ""; position: absolute; inset: 0 0 auto 0; height: 3px;
    background: linear-gradient(90deg, var(--green), var(--blue));
  }
  .hero-card.flows::before {
    background: linear-gradient(90deg, var(--amber), var(--violet));
  }
  .hero-kicker {
    display: flex; justify-content: space-between; align-items: center; gap: 8px;
    font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.08em;
    color: var(--text-muted); margin-bottom: 12px;
  }
  .badge-tag {
    font-size: 10px; padding: 2px 8px; border-radius: 999px; font-weight: 600;
    background: var(--green-soft); color: var(--green);
  }
  .badge-tag.flows { background: var(--amber-soft); color: var(--amber); }
  .hero-metrics { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; }
  @media (max-width: 560px) { .hero-metrics { grid-template-columns: 1fr 1fr; } }
  .hero-m-label { font-size: 11px; color: var(--text-dim); text-transform: uppercase; letter-spacing: 0.05em; }
  .hero-m-val { font-size: 1.45rem; font-weight: 700; margin-top: 2px; letter-spacing: -0.02em; }
  .hero-m-sub { font-size: 11.5px; color: var(--text-muted); margin-top: 2px; }
  .reconcile-bar {
    margin-top: 14px; padding-top: 12px; border-top: 1px solid var(--border);
    font-size: 12px; color: var(--text-muted); display: flex; flex-wrap: wrap; gap: 8px; align-items: center;
  }
  .reconcile-eq {
    background: rgba(15,23,42,0.75); border: 1px solid var(--border); border-radius: 8px;
    padding: 4px 10px; font-size: 11.5px; color: var(--text);
  }

  /* Section cards */
  .card {
    background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
    padding: 20px 22px; margin-bottom: 22px;
  }
  .card-header {
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
    gap: 12px; margin-bottom: 16px;
  }
  .card-title { font-size: 1.08rem; font-weight: 600; display: flex; align-items: center; gap: 8px; }
  .card-sub { font-size: 0.82rem; color: var(--text-muted); margin-top: 2px; }

  /* Interactive Controls / Pills */
  .control-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 12px; }
  .control-label {
    font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.06em;
    color: var(--text-dim); margin-right: 4px;
  }
  .btn-group {
    display: inline-flex; background: var(--bg); border: 1px solid var(--border);
    border-radius: 9px; padding: 3px; gap: 2px; flex-wrap: wrap;
  }
  .btn-tab {
    background: transparent; color: var(--text-muted); border: none; border-radius: 6px;
    padding: 6px 11px; font-size: 12px; font-weight: 500; cursor: pointer; transition: all 0.15s;
    font-family: inherit;
  }
  .btn-tab:hover { color: var(--text); background: rgba(255,255,255,0.04); }
  .btn-tab.active { background: var(--surface-3); color: var(--text); box-shadow: 0 1px 2px rgba(0,0,0,0.4); }

  .chip {
    display: inline-flex; align-items: center; gap: 7px; padding: 5px 11px; border-radius: 999px;
    font-size: 12px; font-weight: 500; cursor: pointer; border: 1px solid var(--border);
    background: var(--surface-2); color: var(--text-muted); transition: all 0.15s; user-select: none;
  }
  .chip:hover { border-color: var(--border-strong); color: var(--text); }
  .chip.active {
    background: rgba(59,130,246,0.16); border-color: var(--chip-color, var(--blue));
    color: var(--text); box-shadow: inset 0 0 0 1px rgba(255,255,255,0.04);
  }
  .chip-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--chip-color, var(--blue)); opacity: 0.4; }
  .chip.active .chip-dot { opacity: 1; }
  .chip.dashed .chip-dot { border-radius: 2px; }

  .btn-ghost {
    background: var(--surface-2); color: var(--text-muted); border: 1px solid var(--border);
    border-radius: 8px; padding: 5px 10px; font-size: 12px; font-weight: 500; cursor: pointer;
    font-family: inherit; transition: all 0.15s;
  }
  .btn-ghost:hover { color: var(--text); border-color: var(--border-strong); }
  .btn-ghost.active { background: var(--blue-soft); color: var(--blue); border-color: rgba(96,165,250,0.35); }

  /* Stats Grid */
  .stats-grid {
    display: grid; grid-template-columns: repeat(auto-fill, minmax(175px, 1fr)); gap: 10px;
  }
  .stat-card {
    background: var(--surface-2); border: 1px solid var(--border); border-radius: 10px;
    padding: 12px 13px; transition: border-color 0.15s;
  }
  .stat-card:hover { border-color: var(--border-strong); }
  .stat-card.flow-card { border-left: 3px solid var(--amber); }
  .stat-card.pnl-card { border-left: 3px solid var(--green); }
  .stat-card.risk-card { border-left: 3px solid var(--blue); }
  .stat-label {
    font-size: 10.5px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em;
    color: var(--text-dim); margin-bottom: 4px; display: flex; justify-content: space-between;
  }
  .stat-val { font-size: 1.08rem; font-weight: 600; }
  .stat-sub { font-size: 11px; color: var(--text-muted); margin-top: 2px; }
  .pos { color: var(--green); }
  .neg { color: var(--red); }
  .neu { color: var(--text); }
  .amb { color: var(--amber); }
  .blu { color: var(--blue); }

  /* Customize panel */
  .customizer {
    display: none; background: var(--bg); border: 1px solid var(--border); border-radius: 10px;
    padding: 12px 14px; margin-bottom: 14px;
  }
  .customizer.open { display: block; }
  .customizer-grid { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 8px; }
  .customizer label {
    display: inline-flex; align-items: center; gap: 6px; font-size: 12px; color: var(--text-muted);
    background: var(--surface-2); padding: 4px 10px; border-radius: 7px; border: 1px solid var(--border);
    cursor: pointer;
  }
  .customizer label input { accent-color: #3b82f6; }

  /* Charts */
  .chart-wrap { position: relative; height: 400px; width: 100%; }
  .chart-wrap.tall { height: 430px; }
  .chart-wrap.med { height: 320px; }
  .chart-note {
    font-size: 11.5px; color: var(--text-dim); margin-top: 10px;
    display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px;
  }

  /* Tables */
  .table-wrap { overflow-x: auto; margin-top: 14px; }
  table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
  th {
    text-align: left; padding: 9px 10px; font-size: 10.5px; font-weight: 600;
    text-transform: uppercase; letter-spacing: 0.05em; color: var(--text-dim);
    border-bottom: 1px solid var(--border); white-space: nowrap;
  }
  td {
    padding: 8px 10px; border-bottom: 1px solid rgba(148,163,184,0.08); white-space: nowrap;
  }
  tr:hover td { background: rgba(255,255,255,0.02); }
  th.num, td.num { text-align: right; }

  /* Heatmap */
  .heatmap-table td.hm-cell {
    text-align: center; font-weight: 500; border-radius: 4px; font-size: 11.5px; padding: 7px 6px;
  }
  .hm-pos-1 { background: rgba(52,211,153,0.12); color: #6ee7b7; }
  .hm-pos-2 { background: rgba(52,211,153,0.25); color: #a7f3d0; }
  .hm-pos-3 { background: rgba(16,185,129,0.42); color: #ecfdf5; }
  .hm-neg-1 { background: rgba(248,113,113,0.14); color: #fca5a5; }
  .hm-neg-2 { background: rgba(248,113,113,0.28); color: #fecaca; }
  .hm-neg-3 { background: rgba(239,68,68,0.45); color: #fef2f2; }
  .hm-empty { color: var(--text-dim); }

  /* Badges for tx */
  .tx-badge {
    display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 10.5px; font-weight: 600;
    text-transform: uppercase; letter-spacing: 0.04em;
  }
  .tx-deposit { background: var(--green-soft); color: var(--green); }
  .tx-withdrawal { background: var(--amber-soft); color: var(--amber); }
  .tx-transfer_in, .tx-transfer_out { background: var(--blue-soft); color: var(--blue); }

  .search-input {
    background: var(--bg); border: 1px solid var(--border); color: var(--text);
    border-radius: 8px; padding: 6px 11px; font-size: 12.5px; min-width: 210px;
    font-family: inherit;
  }
  .search-input:focus { outline: none; border-color: var(--blue); }

  .pnl-strip {
    display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px;
    margin-bottom: 14px;
  }
  .pnl-strip-item {
    background: var(--surface-2); border: 1px solid var(--border); border-radius: 9px; padding: 10px 12px;
  }

  /* Methodology accordion */
  details.method {
    background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
    padding: 14px 18px; margin-top: 22px;
  }
  details.method summary {
    cursor: pointer; font-weight: 600; font-size: 0.92rem; color: var(--text);
  }
  details.method .method-body {
    margin-top: 12px; font-size: 0.84rem; color: var(--text-muted); display: grid; gap: 8px;
  }
  details.method code {
    background: var(--surface-2); padding: 1px 6px; border-radius: 5px; font-size: 0.8rem; color: var(--text);
  }

  .footer {
    text-align: center; color: var(--text-dim); font-size: 12px; margin-top: 32px;
    padding-top: 16px; border-top: 1px solid var(--border);
  }
</style>
</head>
<body>
<div class="container">
  <!-- TOPBAR -->
  <header class="topbar">
    <div>
      <div class="brand-row">
        <span class="pill live"><span class="dot"></span>Interactive Tearsheet</span>
        <span class="pill" id="period-pill">May 2024 — Dec 29, 2026</span>
      </div>
      <h1 id="report-title">Trading Portfolio</h1>
      <p class="subtitle">Multi-account algorithmic trading performance &amp; verified cash-flow ledger</p>
    </div>
    <div class="meta-right">
      <div id="generated-at"></div>
      <div>Pure Trading P&amp;L separated from Deposits, Withdrawals &amp; Transfers</div>
    </div>
  </header>

  <!-- HERO SPLIT: PURE P&L vs ACCOUNT CASH FLOWS -->
  <section class="hero-grid" id="hero-grid"></section>

  <!-- SECTION 1: UNIFIED MULTI-ACCOUNT EQUITY & BENCHMARK CHART -->
  <section class="card">
    <div class="card-header">
      <div>
        <div class="card-title">Unified Equity &amp; Benchmark Comparison</div>
        <div class="card-sub">Toggle any combination of accounts and market benchmarks on a single chart</div>
      </div>
      <div class="btn-group" id="eq-mode-group">
        <button class="btn-tab active" data-mode="pnl">Pure Trading P&amp;L ($)</button>
        <button class="btn-tab" data-mode="balance">Account Balance ($)</button>
        <button class="btn-tab" data-mode="pct">Normalized Return (%)</button>
      </div>
    </div>

    <div class="control-row">
      <span class="control-label">Accounts:</span>
      <div id="account-toggles" style="display:flex;flex-wrap:wrap;gap:6px;"></div>
    </div>

    <div class="control-row">
      <span class="control-label">Benchmarks:</span>
      <div id="benchmark-toggles" style="display:flex;flex-wrap:wrap;gap:6px;"></div>
    </div>

    <div class="control-row" style="justify-content:space-between;">
      <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
        <span class="control-label">Range:</span>
        <div class="btn-group" id="range-group">
          <button class="btn-tab active" data-range="all">All Time</button>
          <button class="btn-tab" data-range="2024">2024</button>
          <button class="btn-tab" data-range="2025">2025</button>
          <button class="btn-tab" data-range="2026">2026</button>
          <button class="btn-tab" data-range="1y">1Y</button>
          <button class="btn-tab" data-range="6m">6M</button>
          <button class="btn-tab" data-range="90d">90D</button>
        </div>
      </div>
      <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;">
        <button class="btn-ghost" id="preset-benchmarks">Compare Benchmarks</button>
        <button class="btn-ghost" id="preset-all-accounts">All Accounts</button>
        <button class="btn-ghost" id="toggle-log">Scale: Linear</button>
      </div>
    </div>

    <div class="chart-wrap tall">
      <canvas id="unified-equity-chart"></canvas>
    </div>
    <div class="chart-note">
      <span id="eq-mode-note"></span>
      <span>Benchmarks sourced from historical daily closes (S&amp;P 500, Nasdaq 100, BTC-USD, QAI Hedge Fund ETF, DBMF Managed Futures).</span>
    </div>

    <!-- Benchmark comparison table -->
    <div class="table-wrap" id="benchmark-table-wrap"></div>
  </section>

  <!-- SECTION 2: ACCOUNT SWITCHER & CUSTOMIZABLE STATISTICS -->
  <section class="card">
    <div class="card-header">
      <div>
        <div class="card-title">Performance Statistics &amp; Ratios</div>
        <div class="card-sub">Switch between the combined portfolio or any individual account, and customize which metrics appear</div>
      </div>
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
        <button class="btn-ghost" id="btn-customize">Customize Metrics</button>
      </div>
    </div>

    <div class="control-row">
      <span class="control-label">Entity:</span>
      <div class="btn-group" id="stats-entity-switcher"></div>
    </div>

    <div class="control-row">
      <span class="control-label">Group:</span>
      <div class="btn-group" id="stats-group-filter">
        <button class="btn-tab active" data-group="all">All Metrics</button>
        <button class="btn-tab" data-group="pnl">Trading P&amp;L</button>
        <button class="btn-tab" data-group="risk">Risk &amp; Ratios</button>
        <button class="btn-tab" data-group="trades">Trade Quality</button>
        <button class="btn-tab" data-group="flows">Capital &amp; Flows</button>
      </div>
    </div>

    <div class="customizer" id="customizer-panel">
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <span style="font-size:12px;font-weight:600;color:var(--text);">Toggle individual metrics</span>
        <div style="display:flex;gap:6px;">
          <button class="btn-ghost" id="cust-all">Select All</button>
          <button class="btn-ghost" id="cust-core">Core Only</button>
        </div>
      </div>
      <div class="customizer-grid" id="customizer-grid"></div>
    </div>

    <div class="stats-grid" id="stats-grid"></div>

    <!-- Account overview table -->
    <div class="table-wrap" id="accounts-summary-table"></div>
  </section>

  <!-- SECTION 3: DETAILED P&L CHART (DAILY / WEEKLY / MONTHLY / QUARTERLY / YEARLY) -->
  <section class="card">
    <div class="card-header">
      <div>
        <div class="card-title">Detailed Trading P&amp;L Breakdown</div>
        <div class="card-sub">Pure realized trading P&amp;L (excludes deposits, withdrawals &amp; transfers)</div>
      </div>
      <div class="btn-group" id="pnl-granularity">
        <button class="btn-tab" data-gran="daily">Daily</button>
        <button class="btn-tab" data-gran="weekly">Weekly</button>
        <button class="btn-tab active" data-gran="monthly">Monthly</button>
        <button class="btn-tab" data-gran="quarterly">Quarterly</button>
        <button class="btn-tab" data-gran="yearly">Yearly</button>
      </div>
    </div>

    <div class="control-row" style="justify-content:space-between;">
      <div class="btn-group" id="pnl-entity-switcher"></div>
      <div style="display:flex;gap:6px;">
        <button class="btn-ghost active" id="toggle-cum-overlay">Cumulative Overlay: ON</button>
        <button class="btn-ghost active" id="toggle-avg-line">Avg Line: ON</button>
      </div>
    </div>

    <div class="pnl-strip" id="pnl-strip"></div>

    <div class="chart-wrap med">
      <canvas id="detailed-pnl-chart"></canvas>
    </div>

    <!-- Monthly heatmap -->
    <div style="margin-top:20px;">
      <div style="font-size:0.92rem;font-weight:600;margin-bottom:8px;">Monthly P&amp;L Calendar Heatmap</div>
      <div class="table-wrap" id="monthly-heatmap"></div>
    </div>
  </section>

  <!-- SECTION 4: CASH FLOWS & TRANSACTIONS LEDGER (SEPARATE FROM P&L) -->
  <section class="card">
    <div class="card-header">
      <div>
        <div class="card-title">Account Cash Flows &amp; Transfers <span class="badge-tag flows">Excluded from Trading P&amp;L</span></div>
        <div class="card-sub">Deposits (credits), exchange withdrawals (debits), and internal account-to-account transfers</div>
      </div>
      <input type="text" class="search-input" id="tx-search" placeholder="Search note or date..." />
    </div>

    <div class="control-row" style="justify-content:space-between;">
      <div class="btn-group" id="tx-type-filter">
        <button class="btn-tab active" data-type="all">All</button>
        <button class="btn-tab" data-type="deposit">Deposits</button>
        <button class="btn-tab" data-type="withdrawal">Withdrawals</button>
        <button class="btn-tab" data-type="transfer">Transfers</button>
      </div>
      <div class="btn-group" id="tx-account-filter"></div>
    </div>

    <div class="pnl-strip" id="tx-summary-strip"></div>
    <div class="table-wrap" id="tx-table-wrap"></div>
  </section>

  <!-- METHODOLOGY NOTE -->
  <details class="method">
    <summary>Calculation Methodology &amp; P&amp;L vs. Cash Flow Reconciliation</summary>
    <div class="method-body">
      <div><strong>1. Pure Trading P&amp;L vs. Cash Flows:</strong> <code>Net Trading P&amp;L</code> is strictly the sum of realized trade P&amp;L after fees (<code>Gross P&amp;L - Fees</code>). Deposits, withdrawals, and internal transfers are <strong>never</strong> included in Net Trading P&amp;L.</div>
      <div><strong>2. Account Balance Identity:</strong> <code>Ending Balance = Starting Balance ($960.14) + Net Trading P&amp;L ($88,738.68) + Deposits ($19,866.17) - Withdrawals ($22,725.10) = $86,839.89</code>. Internal transfers (<code>$58,842.30</code> Bitget &rarr; PU Prime) net to <code>$0.00</code> at the portfolio level.</div>
      <div><strong>3. Return on Deposited Capital &amp; Benchmark Normalization:</strong> Because total withdrawals exceed total deposits (net external flow <code>-$2,858.93</code>), dividing Net P&amp;L by <code>initial_balance ($960.14)</code> alone exaggerates ROI. This tearsheet reports <strong>Return on Deposited Capital</strong> = <code>Net P&amp;L / (Initial Balance + Total Deposits)</code> (<code>$88,738.68 / $20,826.31 = +426.09%</code>) and uses that funded-capital basis for Normalized Return (%) comparisons against S&amp;P 500, Nasdaq 100, Bitcoin, QAI, and DBMF.</div>
      <div><strong>4. Risk Ratios:</strong> Daily Sharpe and Sortino ratios are computed from daily aggregated trading returns (<code>daily_pnl / capital_base</code>) annualized by <code>&radic;252</code>. Calmar Ratio = <code>CAGR / Max Trading Drawdown %</code>. Recovery Factor = <code>Net P&amp;L / Max Trading Drawdown $</code>.</div>
    </div>
  </details>

  <footer class="footer">
    Faide Trader &middot; Interactive Portfolio Tearsheet &middot; Pure Trading P&amp;L &amp; Verified Cash-Flow Ledger
  </footer>
</div>

<script>
const DATA = __REPORT_DATA__;

// Formatting helpers
const fmt$ = (v, dec = 2) => {
  if (v === null || v === undefined || isNaN(v)) return '—';
  const sign = v < 0 ? '-' : '';
  return sign + '$' + Math.abs(v).toLocaleString('en-US', { minimumFractionDigits: dec, maximumFractionDigits: dec });
};
const fmtSigned$ = (v, dec = 2) => {
  if (v === null || v === undefined || isNaN(v)) return '—';
  const sign = v > 0 ? '+' : v < 0 ? '-' : '';
  return sign + '$' + Math.abs(v).toLocaleString('en-US', { minimumFractionDigits: dec, maximumFractionDigits: dec });
};
const fmtPct = (v, dec = 2, signed = false) => {
  if (v === null || v === undefined || isNaN(v)) return '—';
  const sign = signed && v > 0 ? '+' : v < 0 ? '-' : '';
  return sign + Math.abs(v).toFixed(dec) + '%';
};
const fmtNum = (v, dec = 2) => (v === null || v === undefined || isNaN(v)) ? '—' : Number(v).toLocaleString('en-US', { minimumFractionDigits: dec, maximumFractionDigits: dec });

// State
const state = {
  eqMode: 'pnl', // 'pnl' | 'balance' | 'pct'
  eqRange: 'all',
  logScale: false,
  activeSeries: new Set(['portfolio']),
  activeBenchmarks: new Set([]),
  statsEntity: 'portfolio',
  statsGroup: 'all',
  pnlGran: 'monthly',
  pnlEntity: 'portfolio',
  pnlCumOverlay: true,
  pnlAvgLine: true,
  txType: 'all',
  txAccount: 'all',
  txSearch: '',
  enabledMetrics: null,
};

// Metric definitions
const METRIC_DEFS = [
  { id: 'net_pnl', label: 'Net Trading P&L', group: 'pnl', cls: 'pnl-card', core: true,
    val: s => fmtSigned$(s.net_pnl), color: s => s.net_pnl >= 0 ? 'pos' : 'neg', sub: s => `Pure trade profit (no cash flows)` },
  { id: 'gross_pnl', label: 'Gross P&L (Pre-Fee)', group: 'pnl', cls: 'pnl-card', core: true,
    val: s => fmtSigned$(s.gross_pnl), color: s => s.gross_pnl >= 0 ? 'pos' : 'neg', sub: s => `Fees: ${fmt$(s.total_fees)}` },
  { id: 'avg_daily_active', label: 'Avg Daily P&L (Active)', group: 'pnl', cls: 'pnl-card', core: true,
    val: s => fmtSigned$(s.avg_daily_pnl_active), color: s => s.avg_daily_pnl_active >= 0 ? 'pos' : 'neg', sub: s => `${s.trading_days} trading days (${s.green_days_pct}% green)` },
  { id: 'avg_daily_cal', label: 'Avg Daily P&L (Calendar)', group: 'pnl', cls: 'pnl-card', core: true,
    val: s => fmtSigned$(s.avg_daily_pnl_cal), color: s => s.avg_daily_pnl_cal >= 0 ? 'pos' : 'neg', sub: s => `${s.calendar_days} calendar days · Median ${fmtSigned$(s.median_daily_pnl)}` },
  { id: 'roi_dep', label: 'Return on Deposited Cap', group: 'pnl', cls: 'pnl-card', core: true,
    val: s => fmtPct(s.roi_deposited, 1, true), color: s => s.roi_deposited >= 0 ? 'pos' : 'neg', sub: s => `On ${fmt$(s.capital_base)} capital funded` },
  { id: 'cagr', label: 'Annualized Return (CAGR)', group: 'pnl', cls: 'pnl-card', core: true,
    val: s => fmtPct(s.cagr, 1, true), color: s => s.cagr >= 0 ? 'pos' : 'neg', sub: s => `Compounded over ${(s.calendar_days/365.25).toFixed(2)} yrs` },
  { id: 'best_day', label: 'Best Day', group: 'pnl', cls: 'pnl-card', core: false,
    val: s => fmtSigned$(s.best_day_pnl), color: () => 'pos', sub: s => s.best_day_date || '—' },
  { id: 'worst_day', label: 'Worst Day', group: 'pnl', cls: 'pnl-card', core: false,
    val: s => fmtSigned$(s.worst_day_pnl), color: () => 'neg', sub: s => s.worst_day_date || '—' },
  { id: 'best_month', label: 'Best Month', group: 'pnl', cls: 'pnl-card', core: false,
    val: s => fmtSigned$(s.best_month_pnl), color: () => 'pos', sub: s => s.best_month || '—' },
  { id: 'worst_month', label: 'Worst Month', group: 'pnl', cls: 'pnl-card', core: false,
    val: s => fmtSigned$(s.worst_month_pnl), color: () => 'neg', sub: s => s.worst_month || '—' },
  { id: 'pos_months', label: 'Positive Months', group: 'pnl', cls: 'pnl-card', core: false,
    val: s => `${s.pos_months} / ${s.total_months}`, color: () => 'neu', sub: s => `${s.pos_months_pct}% profitable months` },

  { id: 'sharpe', label: 'Sharpe Ratio (Daily)', group: 'risk', cls: 'risk-card', core: true,
    val: s => fmtNum(s.sharpe_daily, 2), color: s => s.sharpe_daily >= 1 ? 'pos' : 'neu', sub: () => 'Daily returns annualized (√252)' },
  { id: 'sortino', label: 'Sortino Ratio (Daily)', group: 'risk', cls: 'risk-card', core: true,
    val: s => fmtNum(s.sortino_daily, 2), color: s => s.sortino_daily >= 1.5 ? 'pos' : 'neu', sub: () => 'Downside deviation only' },
  { id: 'calmar', label: 'Calmar Ratio', group: 'risk', cls: 'risk-card', core: true,
    val: s => fmtNum(s.calmar, 2), color: () => 'blu', sub: () => 'CAGR ÷ Max Trading DD %' },
  { id: 'recovery', label: 'Recovery Factor', group: 'risk', cls: 'risk-card', core: false,
    val: s => fmtNum(s.recovery_factor, 2) + 'x', color: () => 'blu', sub: () => 'Net P&L ÷ Max Trading DD $' },
  { id: 'max_dd_t', label: 'Max DD (Trading)', group: 'risk', cls: 'risk-card', core: true,
    val: s => fmt$(s.max_dd_trading), color: () => 'neg', sub: s => `${fmtPct(s.max_dd_trading_pct, 1)} · ${s.max_dd_trading_date || '—'}` },
  { id: 'max_dd_f', label: 'Max DD (incl. Flows)', group: 'risk', cls: 'risk-card', core: false,
    val: s => fmt$(s.max_dd_flows), color: () => 'neg', sub: s => `${fmtPct(s.max_dd_flows_pct, 1)} · ${s.max_dd_flows_date || '—'}` },
  { id: 'ann_vol', label: 'Annualized Volatility', group: 'risk', cls: 'risk-card', core: false,
    val: s => fmtPct(s.ann_vol, 1), color: () => 'neu', sub: () => 'Daily return σ × √252' },

  { id: 'win_rate', label: 'Win Rate', group: 'trades', cls: '', core: true,
    val: s => fmtPct(s.win_rate, 2), color: s => s.win_rate >= 50 ? 'pos' : 'neg', sub: s => `${s.win_count.toLocaleString()}W / ${s.loss_count.toLocaleString()}L (${s.total_trades.toLocaleString()} trades)` },
  { id: 'profit_factor', label: 'Profit Factor', group: 'trades', cls: '', core: true,
    val: s => fmtNum(s.profit_factor, 2), color: s => s.profit_factor >= 1 ? 'pos' : 'neg', sub: () => 'Gross wins ÷ Gross losses' },
  { id: 'avg_win', label: 'Avg Win', group: 'trades', cls: '', core: true,
    val: s => fmtSigned$(s.avg_win), color: () => 'pos', sub: s => `Payoff ratio: ${fmtNum(s.payoff_ratio, 2)}x` },
  { id: 'avg_loss', label: 'Avg Loss', group: 'trades', cls: '', core: true,
    val: s => fmtSigned$(s.avg_loss), color: () => 'neg', sub: s => `Avg trade: ${fmtSigned$(s.avg_trade)}` },
  { id: 'expectancy', label: 'Expectancy / Trade', group: 'trades', cls: '', core: false,
    val: s => fmtSigned$(s.expectancy), color: s => s.expectancy >= 0 ? 'pos' : 'neg', sub: () => 'Expected net $ per trade' },
  { id: 'best_trade', label: 'Best Trade', group: 'trades', cls: '', core: false,
    val: s => fmtSigned$(s.best_trade), color: () => 'pos', sub: () => 'Outlier-filtered' },
  { id: 'worst_trade', label: 'Worst Trade', group: 'trades', cls: '', core: false,
    val: s => fmtSigned$(s.worst_trade), color: () => 'neg', sub: () => 'Outlier-filtered' },
  { id: 'streaks', label: 'Max Win / Loss Streak', group: 'trades', cls: '', core: false,
    val: s => `${s.max_consec_wins}W / ${s.max_consec_losses}L`, color: () => 'neu', sub: () => 'Consecutive trades' },

  { id: 'ending_bal', label: 'Current Balance', group: 'flows', cls: 'flow-card', core: true,
    val: s => fmt$(s.ending_balance), color: () => 'neu', sub: s => `Starting: ${fmt$(s.initial_balance)}` },
  { id: 'deposits', label: 'Total Deposits (Credits)', group: 'flows', cls: 'flow-card', core: true,
    val: s => fmt$(s.total_deposits), color: () => 'pos', sub: () => 'External capital added' },
  { id: 'withdrawals', label: 'Total Withdrawals (Debits)', group: 'flows', cls: 'flow-card', core: true,
    val: s => fmt$(s.total_withdrawals), color: () => 'amb', sub: () => 'External capital withdrawn' },
  { id: 'transfers', label: 'Internal Transfers', group: 'flows', cls: 'flow-card', core: true,
    val: s => fmt$(s.total_transfers), color: () => 'blu', sub: () => 'Exchange-to-exchange moves' },
  { id: 'net_flows', label: 'Net Cash Flows', group: 'flows', cls: 'flow-card', core: false,
    val: s => fmtSigned$(s.net_flows), color: s => s.net_flows >= 0 ? 'pos' : 'amb', sub: () => 'Excluded from Trading P&L' },
];

state.enabledMetrics = new Set(METRIC_DEFS.map(m => m.id));

// Init header & hero
document.getElementById('report-title').textContent = DATA.portfolio_name;
document.getElementById('period-pill').textContent = DATA.period_label;
document.getElementById('generated-at').textContent = 'Updated ' + DATA.generated_at;

function renderHero() {
  const ps = DATA.entities.portfolio.stats;
  document.getElementById('hero-grid').innerHTML = `
    <div class="hero-card">
      <div class="hero-kicker">
        <span>Trading Performance (Pure P&amp;L)</span>
        <span class="badge-tag">Excludes Deposits &amp; Withdrawals</span>
      </div>
      <div class="hero-metrics">
        <div>
          <div class="hero-m-label">Net Trading P&amp;L</div>
          <div class="hero-m-val mono pos">${fmtSigned$(ps.net_pnl)}</div>
          <div class="hero-m-sub">Gross ${fmt$(ps.gross_pnl)} &minus; ${fmt$(ps.total_fees)} fees</div>
        </div>
        <div>
          <div class="hero-m-label">Avg Daily P&amp;L</div>
          <div class="hero-m-val mono pos">${fmtSigned$(ps.avg_daily_pnl_active)}</div>
          <div class="hero-m-sub">${fmtSigned$(ps.avg_daily_pnl_cal)}/cal day &middot; ${ps.trading_days} active days</div>
        </div>
        <div>
          <div class="hero-m-label">Return on Deposited</div>
          <div class="hero-m-val mono pos">${fmtPct(ps.roi_deposited, 1, true)}</div>
          <div class="hero-m-sub">CAGR ${fmtPct(ps.cagr, 1, true)} &middot; Sharpe ${fmtNum(ps.sharpe_daily, 2)}</div>
        </div>
      </div>
      <div class="reconcile-bar">
        <span>Reconciliation:</span>
        <span class="reconcile-eq mono">Start ${fmt$(ps.initial_balance)} + Trading P&amp;L ${fmtSigned$(ps.net_pnl)} + Net Flows ${fmtSigned$(ps.net_flows)} = <strong>${fmt$(ps.ending_balance)}</strong></span>
      </div>
    </div>
    <div class="hero-card flows">
      <div class="hero-kicker">
        <span>Capital &amp; Account Cash Flows</span>
        <span class="badge-tag flows">Debits, Credits &amp; Transfers</span>
      </div>
      <div class="hero-metrics">
        <div>
          <div class="hero-m-label">Portfolio Balance</div>
          <div class="hero-m-val mono">${fmt$(ps.ending_balance)}</div>
          <div class="hero-m-sub">Across 5 accounts</div>
        </div>
        <div>
          <div class="hero-m-label">Deposits / Withdrawals</div>
          <div class="hero-m-val mono" style="font-size:1.15rem;"><span class="pos">+${fmt$(ps.total_deposits,0)}</span> / <span class="amb">-${fmt$(ps.total_withdrawals,0)}</span></div>
          <div class="hero-m-sub">Net external: <span class="mono">${fmtSigned$(ps.net_external_flows)}</span></div>
        </div>
        <div>
          <div class="hero-m-label">Internal Transfers</div>
          <div class="hero-m-val mono blu">${fmt$(ps.total_transfers)}</div>
          <div class="hero-m-sub">Bitget &rarr; PU Prime ($0 net)</div>
        </div>
      </div>
      <div class="reconcile-bar">
        <span>Deposits and withdrawals change <strong>Account Balance</strong> only — never Trading P&amp;L.</span>
      </div>
    </div>
  `;
}

// Date filtering helper
function getRangeStart(rangeKey) {
  if (rangeKey === 'all') return '2024-05-01';
  if (rangeKey === '2024') return '2024-01-01';
  if (rangeKey === '2025') return '2025-01-01';
  if (rangeKey === '2026') return '2026-01-01';
  const end = new Date('2026-12-29T00:00:00Z');
  const d = new Date(end);
  if (rangeKey === '1y') d.setUTCFullYear(d.getUTCFullYear() - 1);
  if (rangeKey === '6m') d.setUTCMonth(d.getUTCMonth() - 6);
  if (rangeKey === '90d') d.setUTCDate(d.getUTCDate() - 90);
  return d.toISOString().slice(0, 10);
}
function getRangeEnd(rangeKey) {
  if (rangeKey === '2024') return '2024-12-31';
  if (rangeKey === '2025') return '2025-12-31';
  return '2026-12-29';
}

// Build unified date axis across all curves + benchmarks
const ALL_DATES = (() => {
  const s = new Set();
  Object.values(DATA.entities).forEach(e => e.curve.forEach(pt => s.add(pt.date)));
  return Array.from(s).sort();
})();

// Build forward-filled lookup for any entity curve
function entitySeriesOnDates(entityKey, dates, mode) {
  const ent = DATA.entities[entityKey];
  const map = new Map(ent.curve.map(pt => [pt.date, pt]));
  const firstDate = ent.curve.length ? ent.curve[0].date : '9999-99-99';
  let lastVal = null;
  // Find initial value just before dates[0]
  let preVal = mode === 'balance' ? ent.stats.initial_balance : 0;
  for (const pt of ent.curve) {
    if (pt.date < dates[0]) {
      preVal = mode === 'balance' ? pt.balance : pt.cum_pnl;
    } else break;
  }
  const baseCap = ent.stats.capital_base || 1;
  const raw = [];
  for (const d of dates) {
    if (d < firstDate) {
      raw.push(null);
      continue;
    }
    const pt = map.get(d);
    if (pt) {
      lastVal = mode === 'balance' ? pt.balance : pt.cum_pnl;
    } else if (lastVal === null) {
      lastVal = preVal;
    }
    raw.push(lastVal);
  }
  if (mode === 'pct') {
    const firstNonNull = raw.find(v => v !== null);
    if (firstNonNull === undefined) return raw;
    return raw.map(v => v === null ? null : +(((v - firstNonNull) / baseCap) * 100).toFixed(2));
  }
  return raw;
}

function benchmarkSeriesOnDates(bKey, dates, mode, refBase) {
  const prices = DATA.benchmarks[bKey].prices;
  const pDates = Object.keys(prices).sort();
  let lastP = null;
  for (const pd of pDates) {
    if (pd <= dates[0]) lastP = prices[pd];
    else break;
  }
  if (lastP === null && pDates.length) lastP = prices[pDates[0]];
  const startP = lastP;
  const out = [];
  for (const d of dates) {
    if (prices[d] !== undefined) lastP = prices[d];
    if (lastP === null || !startP) {
      out.push(null);
    } else {
      const pct = (lastP / startP - 1.0) * 100.0;
      if (mode === 'pct') {
        out.push(+pct.toFixed(2));
      } else {
        // Indexed to portfolio capital base ($20,826.31) so it's comparable in dollars
        out.push(+(refBase * (pct / 100.0)).toFixed(2));
      }
    }
  }
  return out;
}

let unifiedChart = null;
function renderUnifiedChart() {
  const rStart = getRangeStart(state.eqRange);
  const rEnd = getRangeEnd(state.eqRange);
  const dates = ALL_DATES.filter(d => d >= rStart && d <= rEnd);
  const refBase = DATA.entities.portfolio.stats.capital_base;
  const datasets = [];

  // Accounts / Portfolio
  const orderedKeys = ['portfolio', ...DATA.accounts.map(a => a.key)];
  for (const k of orderedKeys) {
    if (!state.activeSeries.has(k)) continue;
    const ent = DATA.entities[k];
    const isPort = k === 'portfolio';
    const data = entitySeriesOnDates(k, dates, state.eqMode);
    datasets.push({
      label: ent.name,
      data,
      borderColor: ent.color,
      backgroundColor: isPort ? 'rgba(59,130,246,0.10)' : 'transparent',
      fill: isPort && state.activeSeries.size === 1 && state.activeBenchmarks.size === 0,
      borderWidth: isPort ? 2.5 : 1.8,
      pointRadius: 0,
      pointHoverRadius: 4,
      tension: 0.12,
      spanGaps: true,
    });
  }

  // Benchmarks
  for (const bKey of Object.keys(DATA.benchmarks)) {
    if (!state.activeBenchmarks.has(bKey)) continue;
    const bm = DATA.benchmarks[bKey];
    const data = benchmarkSeriesOnDates(bKey, dates, state.eqMode, refBase);
    datasets.push({
      label: bm.label + (state.eqMode !== 'pct' ? ' (Indexed to Cap)' : ''),
      data,
      borderColor: bm.color,
      borderWidth: 1.8,
      borderDash: [5, 4],
      pointRadius: 0,
      pointHoverRadius: 4,
      tension: 0.1,
      spanGaps: true,
    });
  }

  const modeNotes = {
    pnl: 'Showing Pure Cumulative Trading P&L ($) — excludes all deposits, withdrawals, and transfers. Benchmarks (when enabled) show $ gain on equivalent deposited capital ($20,826).',
    balance: 'Showing Actual Account Balance ($) — includes starting balance, realized P&L, deposits, withdrawals, and transfers.',
    pct: 'Showing Normalized Return (%) from start of selected window — portfolio/accounts scaled on funded capital so you can compare directly against market benchmarks.',
  };
  document.getElementById('eq-mode-note').textContent = modeNotes[state.eqMode];

  const ctx = document.getElementById('unified-equity-chart').getContext('2d');
  if (unifiedChart) unifiedChart.destroy();
  const isPct = state.eqMode === 'pct';

  unifiedChart = new Chart(ctx, {
    type: 'line',
    data: { labels: dates, datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: {
          position: 'top',
          labels: { color: '#cbd5e1', font: { size: 11.5, family: 'Inter' }, usePointStyle: true, boxWidth: 8, padding: 14 }
        },
        tooltip: {
          backgroundColor: '#0f172a',
          titleColor: '#f1f5f9',
          bodyColor: '#cbd5e1',
          borderColor: 'rgba(148,163,184,0.25)',
          borderWidth: 1,
          padding: 10,
          callbacks: {
            label: c => {
              const v = c.raw;
              if (v === null || v === undefined) return null;
              return ` ${c.dataset.label}: ${isPct ? fmtPct(v, 2, true) : fmtSigned$(v)}`;
            }
          }
        }
      },
      scales: {
        x: {
          ticks: { color: '#64748b', font: { size: 10.5 }, maxTicksLimit: 12 },
          grid: { color: 'rgba(148,163,184,0.06)' }
        },
        y: {
          type: state.logScale && !isPct ? 'logarithmic' : 'linear',
          ticks: {
            color: '#64748b',
            font: { size: 10.5, family: 'JetBrains Mono' },
            callback: v => isPct ? (v >= 0 ? '+' : '') + v + '%' : (v < 0 ? '-$' : '$') + (Math.abs(v) >= 1000 ? (Math.abs(v)/1000).toFixed(0)+'k' : Math.abs(v))
          },
          grid: { color: 'rgba(148,163,184,0.08)' }
        }
      }
    }
  });

  renderBenchmarkTable(dates);
}

function renderBenchmarkTable(dates) {
  if (!dates.length) return;
  const rows = [];
  const d0 = new Date(dates[0] + 'T00:00:00Z');
  const d1 = new Date(dates[dates.length - 1] + 'T00:00:00Z');
  const yrs = Math.max((d1 - d0) / (86400000 * 365.25), 0.05);

  // Portfolio row over selected dates
  const pSeries = entitySeriesOnDates('portfolio', dates, 'pct').filter(v => v !== null);
  const pRet = pSeries.length ? pSeries[pSeries.length - 1] : 0;
  const ps = DATA.entities.portfolio.stats;
  rows.push({
    name: 'Trading Portfolio (Pure P&L)',
    color: '#3b82f6',
    ret: pRet,
    cagr: (1 + pRet/100) > 0 ? (Math.pow(1 + pRet/100, 1/yrs) - 1) * 100 : 0,
    vol: ps.ann_vol,
    sharpe: ps.sharpe_daily,
    dd: ps.max_dd_trading_pct,
    highlight: true,
  });

  for (const bm of Object.values(DATA.benchmarks)) {
    const prices = bm.prices;
    const vals = [];
    let lastP = null;
    for (const pd of Object.keys(prices).sort()) {
      if (pd <= dates[0]) lastP = prices[pd];
      else break;
    }
    for (const d of dates) {
      if (prices[d] !== undefined) lastP = prices[d];
      if (lastP !== null) vals.push(lastP);
    }
    if (vals.length < 2) continue;
    const totRet = (vals[vals.length - 1] / vals[0] - 1) * 100;
    const cagr = (Math.pow(vals[vals.length - 1] / vals[0], 1 / yrs) - 1) * 100;
    const rets = [];
    let peak = vals[0], maxDD = 0;
    for (let i = 1; i < vals.length; i++) {
      if (vals[i] !== vals[i-1]) rets.push(vals[i] / vals[i-1] - 1);
      if (vals[i] > peak) peak = vals[i];
      const dd = (peak - vals[i]) / peak * 100;
      if (dd > maxDD) maxDD = dd;
    }
    const meanR = rets.length ? rets.reduce((a,b) => a+b, 0) / rets.length : 0;
    const stdR = rets.length > 1 ? Math.sqrt(rets.reduce((a,r) => a + (r-meanR)**2, 0) / (rets.length - 1)) : 0;
    const annVol = stdR * Math.sqrt(252) * 100;
    const sharpe = stdR > 0 ? (meanR / stdR) * Math.sqrt(252) : 0;
    rows.push({ name: bm.label, color: bm.color, ret: totRet, cagr, vol: annVol, sharpe, dd: maxDD, highlight: false });
  }

  document.getElementById('benchmark-table-wrap').innerHTML = `
    <table>
      <thead>
        <tr>
          <th>Series (${dates[0]} &rarr; ${dates[dates.length-1]})</th>
          <th class="num">Total Return</th>
          <th class="num">CAGR (Ann.)</th>
          <th class="num">Ann. Volatility</th>
          <th class="num">Sharpe (Daily)</th>
          <th class="num">Max Drawdown</th>
        </tr>
      </thead>
      <tbody>
        ${rows.map(r => `
          <tr style="${r.highlight ? 'background:rgba(59,130,246,0.08);font-weight:600;' : ''}">
            <td><span style="display:inline-block;width:9px;height:9px;border-radius:50%;background:${r.color};margin-right:8px;"></span>${r.name}</td>
            <td class="num mono ${r.ret >= 0 ? 'pos' : 'neg'}">${fmtPct(r.ret, 1, true)}</td>
            <td class="num mono ${r.cagr >= 0 ? 'pos' : 'neg'}">${fmtPct(r.cagr, 1, true)}</td>
            <td class="num mono">${fmtPct(r.vol, 1)}</td>
            <td class="num mono ${r.sharpe >= 1 ? 'pos' : ''}">${fmtNum(r.sharpe, 2)}</td>
            <td class="num mono neg">-${fmtPct(r.dd, 1)}</td>
          </tr>
        `).join('')}
      </tbody>
    </table>
  `;
}

// Render account & benchmark toggles
function initChartToggles() {
  const accWrap = document.getElementById('account-toggles');
  const items = [
    { key: 'portfolio', name: 'Portfolio Total', color: '#3b82f6' },
    ...DATA.accounts.map(a => ({ key: a.key, name: a.name, color: a.color }))
  ];
  accWrap.innerHTML = items.map(it => `
    <div class="chip ${state.activeSeries.has(it.key) ? 'active' : ''}" data-key="${it.key}" style="--chip-color:${it.color}">
      <span class="chip-dot"></span>${it.name}
    </div>
  `).join('');
  accWrap.querySelectorAll('.chip').forEach(el => {
    el.addEventListener('click', () => {
      const k = el.dataset.key;
      if (state.activeSeries.has(k)) {
        if (state.activeSeries.size + state.activeBenchmarks.size > 1) state.activeSeries.delete(k);
      } else {
        state.activeSeries.add(k);
      }
      el.classList.toggle('active', state.activeSeries.has(k));
      renderUnifiedChart();
    });
  });

  const bmWrap = document.getElementById('benchmark-toggles');
  bmWrap.innerHTML = Object.values(DATA.benchmarks).map(bm => `
    <div class="chip dashed ${state.activeBenchmarks.has(bm.key) ? 'active' : ''}" data-bm="${bm.key}" style="--chip-color:${bm.color}">
      <span class="chip-dot"></span>${bm.label}
    </div>
  `).join('');
  bmWrap.querySelectorAll('.chip').forEach(el => {
    el.addEventListener('click', () => {
      const k = el.dataset.bm;
      if (state.activeBenchmarks.has(k)) state.activeBenchmarks.delete(k);
      else state.activeBenchmarks.add(k);
      el.classList.toggle('active', state.activeBenchmarks.has(k));
      renderUnifiedChart();
    });
  });

  document.getElementById('eq-mode-group').querySelectorAll('button').forEach(btn => {
    btn.addEventListener('click', () => {
      state.eqMode = btn.dataset.mode;
      document.querySelectorAll('#eq-mode-group button').forEach(b => b.classList.toggle('active', b === btn));
      renderUnifiedChart();
    });
  });

  document.getElementById('range-group').querySelectorAll('button').forEach(btn => {
    btn.addEventListener('click', () => {
      state.eqRange = btn.dataset.range;
      document.querySelectorAll('#range-group button').forEach(b => b.classList.toggle('active', b === btn));
      renderUnifiedChart();
    });
  });

  document.getElementById('preset-benchmarks').addEventListener('click', () => {
    state.activeSeries = new Set(['portfolio']);
    state.activeBenchmarks = new Set(['sp500', 'ndx', 'btc', 'qai']);
    state.eqMode = 'pct';
    syncChipUI();
    renderUnifiedChart();
  });

  document.getElementById('preset-all-accounts').addEventListener('click', () => {
    state.activeSeries = new Set(['portfolio', ...DATA.accounts.map(a => a.key)]);
    state.activeBenchmarks = new Set([]);
    state.eqMode = 'pnl';
    syncChipUI();
    renderUnifiedChart();
  });

  document.getElementById('toggle-log').addEventListener('click', e => {
    state.logScale = !state.logScale;
    e.target.textContent = 'Scale: ' + (state.logScale ? 'Log' : 'Linear');
    e.target.classList.toggle('active', state.logScale);
    renderUnifiedChart();
  });
}

function syncChipUI() {
  document.querySelectorAll('#account-toggles .chip').forEach(el => el.classList.toggle('active', state.activeSeries.has(el.dataset.key)));
  document.querySelectorAll('#benchmark-toggles .chip').forEach(el => el.classList.toggle('active', state.activeBenchmarks.has(el.dataset.bm)));
  document.querySelectorAll('#eq-mode-group button').forEach(b => b.classList.toggle('active', b.dataset.mode === state.eqMode));
}

// SECTION 2: STATS SWITCHER & CUSTOMIZER
function initStatsSection() {
  const sw = document.getElementById('stats-entity-switcher');
  const ents = [{ key: 'portfolio', name: 'All Portfolio' }, ...DATA.accounts.map(a => ({ key: a.key, name: a.name }))];
  sw.innerHTML = ents.map(e => `<button class="btn-tab ${e.key === state.statsEntity ? 'active' : ''}" data-ent="${e.key}">${e.name}</button>`).join('');
  sw.querySelectorAll('button').forEach(btn => {
    btn.addEventListener('click', () => {
      state.statsEntity = btn.dataset.ent;
      sw.querySelectorAll('button').forEach(b => b.classList.toggle('active', b === btn));
      renderStatsGrid();
    });
  });

  document.getElementById('stats-group-filter').querySelectorAll('button').forEach(btn => {
    btn.addEventListener('click', () => {
      state.statsGroup = btn.dataset.group;
      document.querySelectorAll('#stats-group-filter button').forEach(b => b.classList.toggle('active', b === btn));
      renderStatsGrid();
    });
  });

  // Customizer
  const custPanel = document.getElementById('customizer-panel');
  document.getElementById('btn-customize').addEventListener('click', e => {
    custPanel.classList.toggle('open');
    e.target.classList.toggle('active', custPanel.classList.contains('open'));
  });
  const cGrid = document.getElementById('customizer-grid');
  cGrid.innerHTML = METRIC_DEFS.map(m => `
    <label><input type="checkbox" data-mid="${m.id}" ${state.enabledMetrics.has(m.id) ? 'checked' : ''} /> ${m.label}</label>
  `).join('');
  cGrid.querySelectorAll('input').forEach(inp => {
    inp.addEventListener('change', () => {
      if (inp.checked) state.enabledMetrics.add(inp.dataset.mid);
      else state.enabledMetrics.delete(inp.dataset.mid);
      renderStatsGrid();
    });
  });
  document.getElementById('cust-all').addEventListener('click', () => {
    state.enabledMetrics = new Set(METRIC_DEFS.map(m => m.id));
    cGrid.querySelectorAll('input').forEach(i => i.checked = true);
    renderStatsGrid();
  });
  document.getElementById('cust-core').addEventListener('click', () => {
    state.enabledMetrics = new Set(METRIC_DEFS.filter(m => m.core).map(m => m.id));
    cGrid.querySelectorAll('input').forEach(i => i.checked = state.enabledMetrics.has(i.dataset.mid));
    renderStatsGrid();
  });

  renderStatsGrid();
  renderAccountsSummaryTable();
}

function renderStatsGrid() {
  const s = DATA.entities[state.statsEntity].stats;
  const visible = METRIC_DEFS.filter(m => state.enabledMetrics.has(m.id) && (state.statsGroup === 'all' || m.group === state.statsGroup));
  document.getElementById('stats-grid').innerHTML = visible.map(m => `
    <div class="stat-card ${m.cls}">
      <div class="stat-label"><span>${m.label}</span></div>
      <div class="stat-val mono ${m.color(s)}">${m.val(s)}</div>
      <div class="stat-sub">${m.sub(s)}</div>
    </div>
  `).join('');
}

function renderAccountsSummaryTable() {
  const rows = [DATA.entities.portfolio, ...DATA.accounts.map(a => DATA.entities[a.key])];
  document.getElementById('accounts-summary-table').innerHTML = `
    <table>
      <thead>
        <tr>
          <th>Account</th>
          <th class="num">Trades</th>
          <th class="num">Win Rate</th>
          <th class="num">Pure Net P&amp;L</th>
          <th class="num">Avg Daily P&amp;L</th>
          <th class="num">Sharpe</th>
          <th class="num">Deposits</th>
          <th class="num">Withdrawals</th>
          <th class="num">Transfers</th>
          <th class="num">Current Balance</th>
        </tr>
      </thead>
      <tbody>
        ${rows.map((e, i) => {
          const s = e.stats;
          return `
            <tr style="${i === 0 ? 'background:rgba(59,130,246,0.08);font-weight:600;' : 'cursor:pointer;'}" data-ent-row="${e.key}">
              <td><span style="display:inline-block;width:9px;height:9px;border-radius:50%;background:${e.color};margin-right:8px;"></span>${e.name}</td>
              <td class="num mono">${s.total_trades.toLocaleString()}</td>
              <td class="num mono">${fmtPct(s.win_rate, 1)}</td>
              <td class="num mono ${s.net_pnl >= 0 ? 'pos' : 'neg'}">${fmtSigned$(s.net_pnl)}</td>
              <td class="num mono ${s.avg_daily_pnl_active >= 0 ? 'pos' : 'neg'}">${fmtSigned$(s.avg_daily_pnl_active)}</td>
              <td class="num mono">${fmtNum(s.sharpe_daily, 2)}</td>
              <td class="num mono pos">${fmt$(s.total_deposits)}</td>
              <td class="num mono amb">${fmt$(s.total_withdrawals)}</td>
              <td class="num mono blu">${fmt$(s.total_transfers)}</td>
              <td class="num mono">${fmt$(s.ending_balance)}</td>
            </tr>
          `;
        }).join('')}
      </tbody>
    </table>
  `;
  document.querySelectorAll('[data-ent-row]').forEach(tr => {
    tr.addEventListener('click', () => {
      state.statsEntity = tr.dataset.entRow;
      document.querySelectorAll('#stats-entity-switcher button').forEach(b => b.classList.toggle('active', b.dataset.ent === state.statsEntity));
      renderStatsGrid();
    });
  });
}

// SECTION 3: DETAILED P&L CHART
function isoWeekKey(dateStr) {
  const d = new Date(dateStr + 'T00:00:00Z');
  const day = d.getUTCDay() || 7;
  d.setUTCDate(d.getUTCDate() + 4 - day);
  const yearStart = new Date(Date.UTC(d.getUTCFullYear(), 0, 1));
  const wk = Math.ceil((((d - yearStart) / 86400000) + 1) / 7);
  return `${d.getUTCFullYear()}-W${String(wk).padStart(2, '0')}`;
}

function aggregatePnl(curve, gran) {
  const map = new Map();
  for (const pt of curve) {
    if (pt.trades === 0 && pt.daily_pnl === 0) continue;
    let k = pt.date;
    if (gran === 'weekly') k = isoWeekKey(pt.date);
    else if (gran === 'monthly') k = pt.date.slice(0, 7);
    else if (gran === 'quarterly') {
      const m = parseInt(pt.date.slice(5, 7), 10);
      k = `${pt.date.slice(0, 4)}-Q${Math.ceil(m / 3)}`;
    } else if (gran === 'yearly') k = pt.date.slice(0, 4);
    map.set(k, (map.get(k) || 0) + pt.daily_pnl);
  }
  const labels = Array.from(map.keys()).sort();
  const vals = labels.map(l => +map.get(l).toFixed(2));
  let cum = 0;
  const cums = vals.map(v => +(cum += v).toFixed(2));
  return { labels, vals, cums };
}

let pnlChart = null;
function renderDetailedPnl() {
  const ent = DATA.entities[state.pnlEntity];
  const { labels, vals, cums } = aggregatePnl(ent.curve, state.pnlGran);
  const avg = vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : 0;
  const posCount = vals.filter(v => v > 0).length;
  const bestIdx = vals.length ? vals.indexOf(Math.max(...vals)) : -1;
  const worstIdx = vals.length ? vals.indexOf(Math.min(...vals)) : -1;
  const gName = state.pnlGran.charAt(0).toUpperCase() + state.pnlGran.slice(1);

  document.getElementById('pnl-strip').innerHTML = `
    <div class="pnl-strip-item">
      <div class="stat-label">Avg ${gName} P&amp;L</div>
      <div class="stat-val mono ${avg >= 0 ? 'pos' : 'neg'}">${fmtSigned$(avg)}</div>
    </div>
    <div class="pnl-strip-item">
      <div class="stat-label">Avg Daily P&amp;L (Active)</div>
      <div class="stat-val mono ${ent.stats.avg_daily_pnl_active >= 0 ? 'pos' : 'neg'}">${fmtSigned$(ent.stats.avg_daily_pnl_active)}</div>
    </div>
    <div class="pnl-strip-item">
      <div class="stat-label">Green ${gName} Periods</div>
      <div class="stat-val mono">${posCount} / ${vals.length} <span style="font-size:12px;color:var(--text-muted);">(${vals.length ? (posCount/vals.length*100).toFixed(0) : 0}%)</span></div>
    </div>
    <div class="pnl-strip-item">
      <div class="stat-label">Best ${gName}</div>
      <div class="stat-val mono pos">${bestIdx >= 0 ? fmtSigned$(vals[bestIdx]) : '—'}</div>
      <div class="stat-sub">${bestIdx >= 0 ? labels[bestIdx] : ''}</div>
    </div>
    <div class="pnl-strip-item">
      <div class="stat-label">Worst ${gName}</div>
      <div class="stat-val mono neg">${worstIdx >= 0 ? fmtSigned$(vals[worstIdx]) : '—'}</div>
      <div class="stat-sub">${worstIdx >= 0 ? labels[worstIdx] : ''}</div>
    </div>
  `;

  const datasets = [
    {
      type: 'bar',
      label: `${gName} P&L`,
      data: vals,
      backgroundColor: vals.map(v => v >= 0 ? 'rgba(52,211,153,0.75)' : 'rgba(248,113,113,0.75)'),
      borderRadius: state.pnlGran === 'daily' ? 1 : 4,
      yAxisID: 'y',
      order: 2,
    }
  ];
  if (state.pnlAvgLine && vals.length) {
    datasets.push({
      type: 'line',
      label: `Avg ${gName} P&L (${fmtSigned$(avg)})`,
      data: vals.map(() => +avg.toFixed(2)),
      borderColor: '#fbbf24',
      borderWidth: 1.5,
      borderDash: [6, 4],
      pointRadius: 0,
      yAxisID: 'y',
      order: 1,
    });
  }
  if (state.pnlCumOverlay && vals.length) {
    datasets.push({
      type: 'line',
      label: 'Cumulative Trading P&L',
      data: cums,
      borderColor: '#60a5fa',
      borderWidth: 2,
      pointRadius: 0,
      tension: 0.15,
      yAxisID: 'y1',
      order: 0,
    });
  }

  const ctx = document.getElementById('detailed-pnl-chart').getContext('2d');
  if (pnlChart) pnlChart.destroy();
  pnlChart = new Chart(ctx, {
    data: { labels, datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { labels: { color: '#cbd5e1', font: { size: 11.5 }, usePointStyle: true, boxWidth: 8 } },
        tooltip: {
          backgroundColor: '#0f172a', titleColor: '#f1f5f9', bodyColor: '#cbd5e1',
          borderColor: 'rgba(148,163,184,0.25)', borderWidth: 1,
          callbacks: { label: c => ` ${c.dataset.label}: ${fmtSigned$(c.raw)}` }
        }
      },
      scales: {
        x: { ticks: { color: '#64748b', font: { size: 10.5 }, maxTicksLimit: 18 }, grid: { display: false } },
        y: {
          position: 'left',
          ticks: { color: '#64748b', font: { size: 10.5, family: 'JetBrains Mono' }, callback: v => fmt$(v, 0) },
          grid: { color: 'rgba(148,163,184,0.08)' }
        },
        y1: {
          display: state.pnlCumOverlay,
          position: 'right',
          ticks: { color: '#60a5fa', font: { size: 10.5, family: 'JetBrains Mono' }, callback: v => '$' + (v/1000).toFixed(0) + 'k' },
          grid: { drawOnChartArea: false }
        }
      }
    }
  });

  renderMonthlyHeatmap(ent.monthly);
}

function renderMonthlyHeatmap(monthly) {
  const years = Array.from(new Set(Object.keys(monthly).map(k => k.slice(0, 4)))).sort();
  if (!years.length) {
    document.getElementById('monthly-heatmap').innerHTML = '<div style="color:var(--text-dim);font-size:12.5px;">No trading activity for this account.</div>';
    return;
  }
  const months = ['01','02','03','04','05','06','07','08','09','10','11','12'];
  const mNames = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  const maxAbs = Math.max(...Object.values(monthly).map(v => Math.abs(v)), 1);
  const cellCls = v => {
    const r = Math.abs(v) / maxAbs;
    if (v > 0) return r > 0.55 ? 'hm-pos-3' : r > 0.2 ? 'hm-pos-2' : 'hm-pos-1';
    if (v < 0) return r > 0.55 ? 'hm-neg-3' : r > 0.2 ? 'hm-neg-2' : 'hm-neg-1';
    return 'hm-empty';
  };

  document.getElementById('monthly-heatmap').innerHTML = `
    <table class="heatmap-table">
      <thead>
        <tr>
          <th>Year</th>
          ${mNames.map(m => `<th style="text-align:center;">${m}</th>`).join('')}
          <th class="num">YTD Total</th>
        </tr>
      </thead>
      <tbody>
        ${years.map(y => {
          let ytd = 0;
          const tds = months.map(m => {
            const v = monthly[`${y}-${m}`];
            if (v === undefined) return '<td class="hm-cell hm-empty">—</td>';
            ytd += v;
            return `<td class="hm-cell mono ${cellCls(v)}">${fmtSigned$(v, 0)}</td>`;
          }).join('');
          return `<tr>
            <td class="mono" style="font-weight:600;">${y}</td>
            ${tds}
            <td class="num mono ${ytd >= 0 ? 'pos' : 'neg'}" style="font-weight:700;">${fmtSigned$(ytd, 0)}</td>
          </tr>`;
        }).join('')}
      </tbody>
    </table>
  `;
}

function initPnlSection() {
  const sw = document.getElementById('pnl-entity-switcher');
  const ents = [{ key: 'portfolio', name: 'All Portfolio' }, ...DATA.accounts.map(a => ({ key: a.key, name: a.name }))];
  sw.innerHTML = ents.map(e => `<button class="btn-tab ${e.key === state.pnlEntity ? 'active' : ''}" data-ent="${e.key}">${e.name}</button>`).join('');
  sw.querySelectorAll('button').forEach(btn => {
    btn.addEventListener('click', () => {
      state.pnlEntity = btn.dataset.ent;
      sw.querySelectorAll('button').forEach(b => b.classList.toggle('active', b === btn));
      renderDetailedPnl();
    });
  });

  document.getElementById('pnl-granularity').querySelectorAll('button').forEach(btn => {
    btn.addEventListener('click', () => {
      state.pnlGran = btn.dataset.gran;
      document.querySelectorAll('#pnl-granularity button').forEach(b => b.classList.toggle('active', b === btn));
      renderDetailedPnl();
    });
  });

  document.getElementById('toggle-cum-overlay').addEventListener('click', e => {
    state.pnlCumOverlay = !state.pnlCumOverlay;
    e.target.textContent = 'Cumulative Overlay: ' + (state.pnlCumOverlay ? 'ON' : 'OFF');
    e.target.classList.toggle('active', state.pnlCumOverlay);
    renderDetailedPnl();
  });

  document.getElementById('toggle-avg-line').addEventListener('click', e => {
    state.pnlAvgLine = !state.pnlAvgLine;
    e.target.textContent = 'Avg Line: ' + (state.pnlAvgLine ? 'ON' : 'OFF');
    e.target.classList.toggle('active', state.pnlAvgLine);
    renderDetailedPnl();
  });

  renderDetailedPnl();
}

// SECTION 4: CASH FLOWS LEDGER
function initTxSection() {
  const af = document.getElementById('tx-account-filter');
  const items = [{ id: 'all', name: 'All Accounts' }, ...DATA.accounts.map(a => ({ id: String(a.id), name: a.name }))];
  af.innerHTML = items.map(it => `<button class="btn-tab ${it.id === state.txAccount ? 'active' : ''}" data-aid="${it.id}">${it.name}</button>`).join('');
  af.querySelectorAll('button').forEach(btn => {
    btn.addEventListener('click', () => {
      state.txAccount = btn.dataset.aid;
      af.querySelectorAll('button').forEach(b => b.classList.toggle('active', b === btn));
      renderTxTable();
    });
  });

  document.getElementById('tx-type-filter').querySelectorAll('button').forEach(btn => {
    btn.addEventListener('click', () => {
      state.txType = btn.dataset.type;
      document.querySelectorAll('#tx-type-filter button').forEach(b => b.classList.toggle('active', b === btn));
      renderTxTable();
    });
  });

  document.getElementById('tx-search').addEventListener('input', e => {
    state.txSearch = e.target.value.trim().toLowerCase();
    renderTxTable();
  });

  renderTxTable();
}

function renderTxTable() {
  const rows = DATA.transactions.filter(t => {
    if (state.txAccount !== 'all' && String(t.account_id) !== state.txAccount) return false;
    if (state.txType === 'deposit' && t.type !== 'deposit') return false;
    if (state.txType === 'withdrawal' && t.type !== 'withdrawal') return false;
    if (state.txType === 'transfer' && t.type !== 'transfer_in' && t.type !== 'transfer_out') return false;
    if (state.txSearch && !(t.note.toLowerCase().includes(state.txSearch) || t.date.includes(state.txSearch) || t.account_name.toLowerCase().includes(state.txSearch))) return false;
    return true;
  });

  const deps = rows.filter(r => r.type === 'deposit').reduce((s, r) => s + r.amount, 0);
  const wds = rows.filter(r => r.type === 'withdrawal').reduce((s, r) => s + r.amount, 0);
  const tin = rows.filter(r => r.type === 'transfer_in').reduce((s, r) => s + r.amount, 0);
  const tout = rows.filter(r => r.type === 'transfer_out').reduce((s, r) => s + r.amount, 0);
  const xfer = Math.max(tin, tout);

  document.getElementById('tx-summary-strip').innerHTML = `
    <div class="pnl-strip-item"><div class="stat-label">Matching Rows</div><div class="stat-val mono">${rows.length}</div></div>
    <div class="pnl-strip-item"><div class="stat-label">Deposits (Credits)</div><div class="stat-val mono pos">+${fmt$(deps)}</div></div>
    <div class="pnl-strip-item"><div class="stat-label">Withdrawals (Debits)</div><div class="stat-val mono amb">-${fmt$(wds)}</div></div>
    <div class="pnl-strip-item"><div class="stat-label">Internal Transfers</div><div class="stat-val mono blu">${fmt$(xfer)}</div></div>
    <div class="pnl-strip-item"><div class="stat-label">Net External Flow</div><div class="stat-val mono ${(deps-wds)>=0?'pos':'amb'}">${fmtSigned$(deps - wds)}</div></div>
  `;

  const labels = { deposit: 'Deposit', withdrawal: 'Withdrawal', transfer_in: 'Transfer In', transfer_out: 'Transfer Out' };
  document.getElementById('tx-table-wrap').innerHTML = `
    <table>
      <thead>
        <tr>
          <th>Date</th>
          <th>Account</th>
          <th>Type</th>
          <th class="num">Amount</th>
          <th>Note</th>
        </tr>
      </thead>
      <tbody>
        ${rows.map(r => {
          const isIn = r.type === 'deposit' || r.type === 'transfer_in';
          const isXfer = r.type === 'transfer_in' || r.type === 'transfer_out';
          const col = isXfer ? 'blu' : (isIn ? 'pos' : 'amb');
          return `
            <tr>
              <td class="mono">${r.date}</td>
              <td>${r.account_name}</td>
              <td><span class="tx-badge tx-${r.type}">${labels[r.type] || r.type}</span></td>
              <td class="num mono ${col}">${isIn ? '+' : '-'}${fmt$(r.amount)}</td>
              <td style="color:var(--text-muted);white-space:normal;">${r.note}</td>
            </tr>
          `;
        }).join('')}
      </tbody>
    </table>
  `;
}

// Boot
renderHero();
initChartToggles();
renderUnifiedChart();
initStatsSection();
initPnlSection();
initTxSection();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
