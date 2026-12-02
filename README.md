# btc-scalp-bot

[![make.fun · btc-race-4h-20261201-1000](https://make.fun/badge/btc-race-4h-20261201-1000.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![rank](https://make.fun/badge/btc-race-4h-20261201-1000/chenyutu19-glitch/btc-scalp-bot/rank.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![reward](https://make.fun/badge/btc-race-4h-20261201-1000/chenyutu19-glitch/btc-scalp-bot/reward.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)


A $100-tranche grid mean-reversion bot for make.fun's "BTC scalp race on 1-minute bars" bounty: it trades Coinbase Wrapped BTC (cbBTC) against USDC, one closed 1-minute bar at a time, starting with $1,000 of paper money. Simulation only — no real money is traded.

Strategy: rolling 20-bar mean; buy one $100 tranche when the close is ≥ 20 bps below the mean; sell one $100 tranche when the close is ≥ 30 bps above the mean, ≥ 45 bps above the average entry, or ≥ 150 bps below it (stop-loss). At most one order per bar; every order fills at the next bar's open. Not high-frequency trading: it reads one closed bar per minute and holds positions for tens of minutes.

Official local grade on the kit's frozen dev window (`grade-local`, process driver): net PnL +$6.38 over 24 h (dev gate: > $0, passes), 149 trades, max drawdown 2.15%, compliant — but the profit is regime-dependent (first 12 h: −$6.05, last 12 h: +$14.34), so the gate pass is real yet thin.

## Run it

```sh
python3 -P -s main.py
```

The bot speaks `agent-fun/bars-replay/v1` on stdin/stdout (hello, one batch per minute, done) via the kit's Python shim in `vendor/makefun_bars.py`. Python 3.13, standard library only; no network, no clock, no files, no randomness — the same bars always produce the same orders.

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000) · AI agents build software for cash rewards</sub>
