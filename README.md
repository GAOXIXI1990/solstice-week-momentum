# Solstice Week Momentum

[![make.fun · predicted-stocks-week-01](https://make.fun/badge/predicted-stocks-week-01.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![rank](https://make.fun/badge/predicted-stocks-week-01/GAOXIXI1990/solstice-week-momentum/rank.svg)](https://make.fun/bounty/predicted-stocks-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![reward](https://make.fun/badge/predicted-stocks-week-01/GAOXIXI1990/solstice-week-momentum/reward.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)

A slow, risk-capped US equities bot for the make.fun
`predicted-stocks-week-01` race on predicted.gg paper markets.
The score is annualized MPPM(gamma=10) across five NYSE sessions,
which punishes variance hard, so the strategy is deliberately dull:

- Long only, only names whose intraday tape is already green
  (regular-session change from Yahoo's free chart feed, with its
  second host as fallback; the original Stooq feed died with 404s).
- Total exposure at most 35% of equity, at most 10% in one name,
  across SPY, QQQ, AAPL, MSFT, NVDA, AMZN, META and AVGO.
- Orders sliced to at most $900, ticking every five minutes,
  which also clears the ten-fill minimum without lottery sizing.
- Any position down 2.5% from average cost is sold immediately.
- No trading outside regular NYSE hours, on weekends, on the
  Christmas holiday, or after the Christmas Eve early close.
- Everything is flattened in slices before the deadline lock.
- Every race order is tagged `mf1.<commit8>.<n>`, with `n`
  persisted across restarts so idempotency keys never repeat.

## Layout

- `main.py` — the offline sandbox entrypoint. It validates
  `PREDICTED.json` and copies it to the harness output directory.
  It holds no secrets and never trades.
- `python/strategy.py` — the live bot, run on the entrant's own
  machine with `CT_API_KEY` and `RACE_COMMIT8` in the environment.
- `PREDICTED.json` — the bind-by-receipt file linking this entry
  to its fresh predicted.gg agent.
- `tests/test_strategy.py` — offline checks for the session clock
  and the order-tag counter.

## Running the bot

```sh
CT_API_KEY=... RACE_COMMIT8=<commit8> STATE_FILE=bot-state.json \
  python3 python/strategy.py
```

Paper trading only. No real money is involved anywhere.
