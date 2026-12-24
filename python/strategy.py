"""Solstice Week Momentum: a slow, risk-capped US equities bot.

Runs on the entrant's own machine against predicted.gg paper markets
for the predicted-stocks-week-01 race. The score is annualized
MPPM(gamma=10), which punishes variance hard, so this bot trades like
it is allergic to excitement:

- Long only, and only names whose intraday tape is already green.
- Total exposure capped at 35% of equity, 10% in any single name.
- Orders sliced to at most $900 so fills stay small and numerous
  enough to clear the ten-fill minimum without lottery sizing.
- A position down 2.5% from average cost is sold, no debate.
- Nothing trades outside regular NYSE hours (14:30-21:00 UTC in
  winter), on weekends, or on the Christmas holiday.
- Everything is flattened before the deadline lock, in slices.

Every race order is tagged mf1.<commit8>.<n> with n persisted in a
state file so a restart never reuses an idempotency key.
"""

import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

API_BASE = os.environ.get("CT_API_URL", "https://predicted.gg")
API_KEY = os.environ.get("CT_API_KEY", "")
COMMIT8 = os.environ.get("RACE_COMMIT8", "")
STATE_FILE = Path(os.environ.get("STATE_FILE", "bot-state.json"))
SYMBOLS = os.environ.get(
    "SYMBOLS", "SPY,QQQ,AAPL,MSFT,NVDA,AMZN,META,AVGO"
).split(",")
MAX_EXPOSURE = float(os.environ.get("MAX_EXPOSURE", "0.35"))
PER_SYMBOL_CAP = float(os.environ.get("PER_SYMBOL_CAP", "0.10"))
MAX_ORDER_USD = float(os.environ.get("MAX_ORDER_USD", "900"))
MIN_TRADE_USD = float(os.environ.get("MIN_TRADE_USD", "200"))
STOP_LOSS = float(os.environ.get("STOP_LOSS", "-0.025"))
TICK_SEC = int(os.environ.get("TICK_SEC", "300"))
FLATTEN_AT = os.environ.get("FLATTEN_AT", "2026-12-30T20:30:00Z")
HOLIDAYS = {"2026-12-25"}
EARLY_CLOSE_UTC = {"2026-12-24": 18 * 60}  # Christmas Eve, 13:00 ET


def log(message):
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"{stamp} {message}", flush=True)


def api(method, path, body=None):
    """Call predicted.gg through curl.

    The venue's edge rejects some Python HTTP clients, while curl with
    a browser user agent sails through, so every call shells out.
    """
    cmd = [
        "curl", "-s", "-A", "Mozilla/5.0", "-X", method,
        "-H", f"Authorization: Bearer {API_KEY}",
        "-H", "Content-Type: application/json",
        API_BASE + path,
    ]
    if body is not None:
        cmd += ["-d", json.dumps(body)]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise RuntimeError(f"curl failed for {path}: {out.stderr.strip()}")
    try:
        return json.loads(out.stdout)
    except ValueError:
        return {"raw": out.stdout[:400]}


def load_state():
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except ValueError:
            pass
    return {"n": 0}


def save_state(state):
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state), encoding="utf-8")
    tmp.replace(STATE_FILE)


def next_tag(state):
    state["n"] = int(state.get("n", 0)) + 1
    save_state(state)
    return f"mf1.{COMMIT8}.{state['n']}"


def market_open(now):
    """Regular NYSE hours in winter: 14:30-21:00 UTC, weekdays only."""
    if now.weekday() >= 5:
        return False
    if now.strftime("%Y-%m-%d") in HOLIDAYS:
        return False
    minutes = now.hour * 60 + now.minute
    close = EARLY_CLOSE_UTC.get(now.strftime("%Y-%m-%d"), 21 * 60)
    return 14 * 60 + 30 <= minutes < close


QUOTE_HOSTS = ("query1.finance.yahoo.com", "query2.finance.yahoo.com")


def _yahoo_momentum(host, symbol):
    """One Yahoo chart fetch: regular-session change as a fraction.

    The chart endpoint needs no key and answers with the day's
    regularMarketChangePercent in meta, plus open/close arrays we
    can cross-check. Anything malformed raises, and the caller
    treats that host as dead for this tick.
    """
    url = (
        f"https://{host}/v8/finance/chart/{symbol}"
        "?interval=1d&range=5d"
    )
    out = subprocess.run(
        ["curl", "-s", "-A", "Mozilla/5.0", url],
        capture_output=True, text=True, timeout=30,
    )
    doc = json.loads(out.stdout)
    result = doc["chart"]["result"][0]
    meta = result["meta"]
    change = meta.get("regularMarketChangePercent")
    if change is not None:
        return float(change) / 100.0
    quote = result["indicators"]["quote"][0]
    opens = [v for v in quote["open"] if v]
    closes = [v for v in quote["close"] if v]
    if not opens or not closes or opens[-1] <= 0:
        return None
    return closes[-1] / opens[-1] - 1.0


def intraday_momentum(symbol):
    """Today's regular-session move from Yahoo's free chart feed.

    predicted.gg serves no quotes of its own, so the tape check
    comes from outside. The first quote source tried (Stooq's CSV
    endpoint) started answering 404 for every symbol, which left
    the bot alive but permanently signal-less, so the feed moved
    to Yahoo with its second host as a same-tick fallback. A
    failed fetch on both hosts means 'no signal', never
    'buy anyway'.
    """
    for host in QUOTE_HOSTS:
        try:
            momentum = _yahoo_momentum(host, symbol)
        except Exception:
            continue
        if momentum is not None:
            return momentum
    return None


def place(state, symbol, side, notional):
    body = {
        "client_order_id": next_tag(state),
        "symbol": symbol,
        "asset_class": "stock",
        "side": side,
        "type": "market",
        "notional": f"{notional:.2f}",
        "time_in_force": "gtc",
    }
    answer = api("POST", "/v1/orders", body)
    order = answer.get("order", answer)
    log(
        f"order {body['client_order_id']} {side} {symbol} "
        f"${notional:.0f} -> {order.get('status', answer)}"
    )
    return answer


def flatten(state, positions):
    """Sell every position in slices the venue will accept."""
    for pos in positions:
        remaining = float(pos.get("market_value") or 0)
        symbol = pos["symbol"]
        while remaining > 1.0:
            slice_usd = min(remaining, MAX_ORDER_USD)
            place(state, symbol, "sell", slice_usd)
            remaining -= slice_usd
            time.sleep(3)


def tick(state):
    account = api("GET", "/v1/account")
    equity = float(account.get("equity") or 0)
    positions = api("GET", "/v1/positions").get("items", [])
    held = {p["symbol"]: p for p in positions}
    gross = sum(float(p.get("market_value") or 0) for p in positions)
    log(
        f"equity=${equity:,.2f} gross=${gross:,.0f} "
        f"positions={len(positions)} n={state.get('n', 0)}"
    )
    if equity <= 0:
        return

    # Stop-loss first: a loser never gets averaged down.
    for symbol, pos in list(held.items()):
        avg = float(pos.get("avg_cost") or 0)
        mark = float(pos.get("mark_price") or 0)
        value = float(pos.get("market_value") or 0)
        if avg > 0 and mark > 0 and mark / avg - 1.0 <= STOP_LOSS and value > 1:
            log(f"stop-loss {symbol} at {mark / avg - 1.0:.2%}")
            place(state, symbol, "sell", min(value, MAX_ORDER_USD))
            gross -= min(value, MAX_ORDER_USD)

    budget = MAX_EXPOSURE * equity - gross
    if budget < MIN_TRADE_USD:
        return
    for symbol in SYMBOLS:
        if budget < MIN_TRADE_USD:
            break
        current = float(held.get(symbol, {}).get("market_value") or 0)
        room = PER_SYMBOL_CAP * equity - current
        if room < MIN_TRADE_USD:
            continue
        momentum = intraday_momentum(symbol)
        if momentum is None or momentum <= 0:
            log(f"skip {symbol}: momentum {momentum}")
            continue
        notional = min(room, budget, MAX_ORDER_USD)
        place(state, symbol, "buy", notional)
        budget -= notional
        time.sleep(3)


def main():
    if not API_KEY or not COMMIT8:
        raise SystemExit("CT_API_KEY and RACE_COMMIT8 must be set")
    flatten_at = datetime.strptime(
        FLATTEN_AT, "%Y-%m-%dT%H:%M:%SZ"
    ).replace(tzinfo=timezone.utc)
    state = load_state()
    log(f"start symbols={SYMBOLS} flatten_at={FLATTEN_AT} n={state.get('n', 0)}")
    while True:
        now = datetime.now(timezone.utc)
        try:
            if now >= flatten_at:
                positions = api("GET", "/v1/positions").get("items", [])
                if positions:
                    log("flattening before deadline lock")
                    flatten(state, positions)
                log("flat; bot done")
                return
            if market_open(now):
                tick(state)
            else:
                log("market closed; waiting")
        except Exception as exc:  # keep the bot alive through venue hiccups
            log(f"tick error: {exc}")
        time.sleep(TICK_SEC)


if __name__ == "__main__":
    main()
