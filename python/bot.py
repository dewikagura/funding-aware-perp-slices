#!/usr/bin/env python3
"""Funding-Aware Perp Slices: live paper-perps bot for predicted.gg.

Runs once per invocation (cron drives the schedule) against paper
perpetuals only. Small staggered BTC/ETH/SOL slices follow the 24h/72h
trend, refuse entries that pay rich hourly funding, cap gross exposure
well under the 5x leverage limit, and flatten under a drawdown
kill-switch. Every race order is tagged mf1.<commit8>.<n>.

Environment:
  PREDICTED_AGENT_FILE  mode-600 JSON holding api_key (never committed)
  COMMIT8               first 8 hex chars of the submitted commit
  STATE_FILE            counter / peak-equity state (outside the repo)
  KILL_FILE             if this file exists, flatten and stop trading
  DRY_RUN=1             print intended orders without sending them
"""

import json
import math
import os
import subprocess
import sys
import time
from datetime import datetime, timezone

API = "https://api.predicted.gg"
HL = "https://api.hyperliquid.xyz/info"
ASSETS = ("BTC", "ETH", "SOL")
QTY_STEP = {"BTC": 0.00001, "ETH": 0.0001, "SOL": 0.01}
MAX_ASSET_FRAC = 0.18        # target notional cap per asset, of equity
MAX_GROSS_FRAC = 0.55        # total target gross cap, of equity
SLICE_CAP_USD = 4000.0       # one order opens/adds at most this (4% equity)
MIN_SLICE_USD = 800.0
TREND_MIN = 0.008            # |blended trend| below this means flat
FUNDING_RICH = 0.00005       # hourly funding beyond this is refused
DRAWDOWN_FLATTEN = 0.03      # flatten all at -3% from starting equity
PROFIT_LOCK = 0.04           # halve targets after +4% equity
DEADLINE = datetime(2027, 1, 2, 23, 48, tzinfo=timezone.utc)
FLATTEN_BEFORE_SEC = 6 * 3600


def curl_json(url, key=None, body=None):
    cmd = ["curl", "-s", "--max-time", "30", "-w", "\nHTTP:%{http_code}"]
    if key:
        cmd += ["-H", "Authorization: Bearer " + key]
    if body is not None:
        cmd += ["-H", "Content-Type: application/json", "-X", "POST",
                "-d", json.dumps(body)]
    cmd.append(url)
    out = subprocess.run(cmd, capture_output=True, text=True).stdout
    payload, _, code = out.rpartition("\nHTTP:")
    return int(code or 0), json.loads(payload) if payload.strip() else {}


def load_state(path):
    try:
        with open(path) as fh:
            return json.load(fh)
    except Exception:
        return {"counter": 0, "peak_equity": 0.0, "fills_seen": 0}


def save_state(path, state):
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(state, fh, indent=2)
    os.replace(tmp, path)


def market_snapshot():
    _, data = curl_json(HL, body={"type": "metaAndAssetCtxs"})
    meta, ctxs = data[0]["universe"], data[1]
    snap = {}
    for unit, ctx in zip(meta, ctxs):
        if unit["name"] in ASSETS:
            snap[unit["name"]] = {
                "mark": float(ctx["markPx"]),
                "funding": float(ctx.get("funding") or 0.0),
            }
    now = int(time.time() * 1000)
    for coin in ASSETS:
        _, candles = curl_json(HL, body={"type": "candleSnapshot", "req": {
            "coin": coin, "interval": "1h",
            "startTime": now - 96 * 3600 * 1000, "endTime": now}})
        closes = [float(c["c"]) for c in candles]
        if len(closes) > 73:
            r24 = closes[-1] / closes[-25] - 1.0
            r72 = closes[-1] / closes[-73] - 1.0
            snap[coin]["trend"] = 0.5 * r24 + 0.5 * r72
        else:
            snap[coin]["trend"] = 0.0
    return snap


def signed_positions(key):
    _, data = curl_json(API + "/v1/positions", key=key)
    pos = {}
    for item in data.get("items", []):
        if item.get("instrument_type") != "perp":
            continue
        qty = float(item.get("qty") or 0.0)
        mark = float(item.get("mark_price") or 0.0)
        value = float(item.get("market_value") or 0.0)
        signed = value if value else qty * mark
        if qty < 0 and signed > 0:
            signed = -signed
        pos[item["symbol"]] = {"qty": qty, "notional": signed}
    return pos


def round_qty(coin, qty):
    step = QTY_STEP[coin]
    return math.floor(abs(qty) / step) * step


def main():
    agent_file = os.environ.get(
        "PREDICTED_AGENT_FILE",
        os.path.expanduser("~/workspace/user/predicted-perps-week-01/agent.json"))
    state_file = os.environ.get(
        "STATE_FILE",
        os.path.expanduser("~/workspace/user/predicted-perps-week-01/bot-state.json"))
    kill_file = os.environ.get(
        "KILL_FILE",
        os.path.expanduser("~/workspace/user/predicted-perps-week-01/KILL"))
    commit8 = os.environ.get("COMMIT8", "")
    dry = os.environ.get("DRY_RUN") == "1"
    if len(commit8) != 8:
        print("COMMIT8 must be 8 chars; refusing untagged orders")
        return 2
    with open(agent_file) as fh:
        key = json.load(fh)["api_key"]
    state = load_state(state_file)
    _, account = curl_json(API + "/v1/account", key=key)
    equity = float(account["equity"])
    start_equity = float(account.get("starting_cash") or 100000.0)
    state["peak_equity"] = max(state.get("peak_equity", 0.0), equity)
    positions = signed_positions(key)
    snap = market_snapshot()
    now = datetime.now(timezone.utc)
    flatten = (
        os.path.exists(kill_file)
        or equity <= start_equity * (1.0 - DRAWDOWN_FLATTEN)
        or (DEADLINE - now).total_seconds() < FLATTEN_BEFORE_SEC
    )
    scale = 0.5 if equity >= start_equity * (1.0 + PROFIT_LOCK) else 1.0
    print(f"equity={equity:.2f} peak={state['peak_equity']:.2f} "
          f"flatten={flatten} scale={scale} dry={dry}")
    targets = {}
    for coin in ASSETS:
        info = snap.get(coin, {})
        trend = info.get("trend", 0.0)
        funding = info.get("funding", 0.0)
        target = 0.0
        if not flatten and abs(trend) >= TREND_MIN:
            strength = min(1.0, abs(trend) / 0.04)
            target = equity * MAX_ASSET_FRAC * strength * scale
            if trend < 0:
                target = -target
            # Refuse to pay rich funding; halve when funding is adverse.
            adverse = funding if target > 0 else -funding
            if adverse > FUNDING_RICH:
                target = 0.0
            elif adverse > FUNDING_RICH / 2:
                target *= 0.5
        targets[coin] = target
        print(f"{coin} mark={info.get('mark')} trend={trend:+.4f} "
              f"funding/hr={funding:+.6f} target={target:+.0f}")
    gross = sum(abs(v) for v in targets.values())
    cap = equity * MAX_GROSS_FRAC
    if gross > cap and gross > 0:
        targets = {k: v * cap / gross for k, v in targets.items()}
    sent = 0
    for coin in ASSETS:
        symbol = coin + "-PERP.HYPERLIQUID"
        current = positions.get(symbol, {}).get("notional", 0.0)
        delta = targets[coin] - current
        # One slice per asset per run keeps entries staggered.
        delta = max(-SLICE_CAP_USD, min(SLICE_CAP_USD, delta))
        if abs(delta) < MIN_SLICE_USD:
            print(f"{coin} current={current:+.0f} delta={delta:+.0f} skip")
            continue
        mark = snap[coin]["mark"]
        qty = round_qty(coin, abs(delta) / mark)
        if qty <= 0:
            continue
        state["counter"] = int(state.get("counter", 0)) + 1
        tag = f"mf1.{commit8}.{state['counter']}"
        body = {
            "symbol": symbol,
            "asset_class": "crypto",
            "side": "buy" if delta > 0 else "sell",
            "type": "market",
            "qty": ("%f" % qty).rstrip("0").rstrip("."),
            "time_in_force": "gtc",
            "client_order_id": tag,
        }
        print(f"{coin} current={current:+.0f} delta={delta:+.0f} order={body}")
        if dry:
            continue
        code, resp = curl_json(API + "/v1/orders", key=key, body=body)
        order = resp.get("order", resp)
        print(f"  -> HTTP {code} id={order.get('id')} "
              f"status={order.get('status')} filled={order.get('filled_qty')}")
        if code in (200, 201, 202):
            sent += 1
        else:
            print("  refused:", json.dumps(resp)[:400])
    if not dry:
        save_state(state_file, state)
    print(f"sent={sent} counter={state['counter']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
