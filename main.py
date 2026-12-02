#!/usr/bin/env python3
"""BTC scalp bot for make.fun bounty
"BTC scalp race on 1-minute bars: race a trading bot live for 4 hours"
https://make.fun/bounty/btc-race-4h-20261201-1000

Protocol: agent-fun/bars-replay/v1, spoken through the kit's Python shim
(vendor/makefun_bars.py, a byte-identical copy of the kit's
sdk/makefun_bars.py). The harness sends hello once, then one batch per
closed 1-minute bar of cbBTC (CBBTC, Orca Whirlpool on Solana, priced in
USDC), then done. The bot answers every batch with exactly one reply
echoing its seq. Every order fills at the open of the NEXT bar, one bar
(60 s) later, so no order reacts inside a minute. This is a scalp race
on 1-minute bars, NOT high-frequency trading.

Units (from hello): prices are integer strings at price_scale 5
(e.g. "5921084471" = $59,210.84471), quantities at qty_scale 8
(satoshis), quote amounts at quote_scale 6 (micro-USDC, so $100 =
100,000,000 quote units). The bot starts with $1,000 paper money,
long only, no leverage, no shorts.

Orders:
  - buy:  {"side": "buy",  "symbol": "CBBTC",
           "notional_quote_units": 100000000, "max_slippage_bps": 10000}
          ($100 exactly, so every buy counts toward the "at least 20
          trades, each buy at least $100" bar)
  - sell: {"side": "sell", "symbol": "CBBTC",
           "qty": "<satoshis worth ~$101 at the latest close>",
           "max_slippage_bps": 10000}
          (a sell must be worth at least $100 at the latest close
          unless it empties the position — the harness rejects a
          smaller sell as below_min_notional. The quantity is therefore
          rounded UP from $100 and given a 1% buffer: a floored $100
          worth truncates to ~$99.83 and is rejected every time.
          When the position is worth less than ~$101 the whole
          position is sold instead.)
  max_slippage_bps is left wide open (10,000), as the kit's
  buy-and-hold baseline does: the modelled slippage (2 bps) plus
  price impact on a ~$1.38M pool is only a few bps on a $100 order,
  so the cap is never the binding constraint.

Strategy: $100-tranche grid mean reversion, long only.
  - Rolling mean of the previous 20 closes.
  - Buy one $100 tranche when the close is >= 20 bps below the mean
    and cash allows. At most one order per batch.
  - Sell one $100 tranche when the close is >= 30 bps above the mean,
    OR >= 45 bps above the position's average entry price (from the
    harness-reported account: cost / qty), OR >= 150 bps below that
    average entry (stop-loss).
  - At most 10 tranches can be held ($1,000 / $100), so the bot can
    never spend more than its $1,000 paper start.
  - Warm-up batches (hello.warmup_bars) only build history: orders
    decided on one would be rejected, so none are sent.

Determinism: integer arithmetic only, no network, no wall clock, no
file access, no randomness, no environment reads. The same bars
always produce the same orders.
"""

import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars  # noqa: E402  (kit SDK shim, stdlib only)

SYMBOL = "CBBTC"

# --- parameters (tuned by local backtest on the kit dev window) ---
WINDOW = 20               # rolling-mean window, in bars (minutes)
BUY_BAND_BPS = 20         # buy when close <= mean * (1 - 20 bps)
SELL_BAND_BPS = 30        # sell when close >= mean * (1 + 30 bps)
TAKE_BPS = 45             # sell when close >= avg entry * (1 + 45 bps)
STOP_BPS = 150            # sell when close <= avg entry * (1 - 150 bps)
TRANCHE_QUOTE_UNITS = 100_000_000   # $100 per buy / sell (quote_scale 6)
MAX_SLIPPAGE_BPS = 10_000           # wide open, as the kit baseline does
BPS = 10_000

# price_raw (price_scale 5) -> qty (qty_scale 8) worth TRANCHE quote units:
#   value_quote = qty * price_raw * 10**quote_scale / 10**(qty_scale+price_scale)
#   qty = TRANCHE * 10**(8+5) / (price_raw * 10**6) = 10**15 // price_raw
# Rounded UP, plus a 1% buffer: the harness rejects a sell worth less
# than $100 at the decision close (below_min_notional) unless it empties
# the position, and a floored division lands at ~$99.83.
QTY_NUMERATOR = TRANCHE_QUOTE_UNITS * 10 ** (8 + 5 - 6)  # 10**15
SELL_BUFFER_BPS = 100  # +1% on the sell quantity


class GridBot:
    """$100-tranche grid mean-reversion bot. Integer arithmetic only."""

    def __init__(self):
        self.closes = deque(maxlen=WINDOW)  # previous closes, price_raw ints

    def _avg_entry_raw(self, state):
        """Average entry price (price_raw) from the harness account."""
        holding = state.positions.get(SYMBOL)
        if holding is None or holding.qty <= 0 or holding.cost <= 0:
            return 0
        # cost_quote = qty * price_raw * 10**6 / 10**13
        #   -> price_raw = cost * 10**7 // qty
        return holding.cost * 10 ** 7 // holding.qty

    def on_batch(self, state, batch):
        close = state.close(SYMBOL)
        if close is None:
            return []
        if state.warming_up:
            # Build history only; orders on a warm-up batch are rejected.
            self.closes.append(close)
            return []
        if len(self.closes) < WINDOW:
            self.closes.append(close)
            return []
        mean = sum(self.closes) // WINDOW
        self.closes.append(close)

        # Buy: close far enough below the rolling mean, cash for $100.
        if state.cash >= TRANCHE_QUOTE_UNITS:
            if close * BPS <= mean * (BPS - BUY_BAND_BPS):
                return [{
                    "side": "buy",
                    "symbol": SYMBOL,
                    "notional_quote_units": TRANCHE_QUOTE_UNITS,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                }]

        # Sell one $100 tranche.
        holding = state.positions.get(SYMBOL)
        if holding is not None and holding.qty > 0:
            avg_entry = self._avg_entry_raw(state)
            above_mean = close * BPS >= mean * (BPS + SELL_BAND_BPS)
            take_profit = avg_entry > 0 and close * BPS >= avg_entry * (BPS + TAKE_BPS)
            stop_loss = avg_entry > 0 and close * BPS <= avg_entry * (BPS - STOP_BPS)
            if above_mean or take_profit or stop_loss:
                position_value = state.value(SYMBOL, holding.qty, close)
                if position_value <= TRANCHE_QUOTE_UNITS:
                    qty = holding.qty  # empty the position (min-notional exempt)
                else:
                    qty = (QTY_NUMERATOR + close - 1) // close  # ceil($100)
                    qty = qty * (BPS + SELL_BUFFER_BPS) // BPS  # +1% buffer
                    if qty <= 0:
                        return []
                    if qty > holding.qty:
                        qty = holding.qty
                return [{
                    "side": "sell",
                    "symbol": SYMBOL,
                    "qty": qty,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                }]
        return []


def main():
    bot = GridBot()
    makefun_bars.run(bot.on_batch)


if __name__ == "__main__":
    main()
