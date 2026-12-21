"""Second-wave flow rider for the Dec 21 pump.fun 6h paper sprint.

Idea, in one breath: most fresh curves die and the round-trip fee load is
about 2.5% plus impact, so this bot only pays that toll when a coin has
already proved real demand -- several distinct buyers pushing net SOL in,
price rising but not vertical, enough real reserve that a small stake is
not the market -- and it leaves fast when the flow or the price turns.
Stakes stay tiny against the 10 SOL bankroll: survival first, because the
final window is fresh data nobody has seen and a blow-up cannot be undone,
while twenty small round trips still clear the guardrail bar.
"""

import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# Entry gates (slots are roughly 0.4 seconds on Solana).
MIN_AGE_SLOTS = 45          # skip the bundled-launch first seconds
MAX_AGE_SLOTS = 9000        # stale curves rarely restart inside 6h
LOOKBACK_SLOTS = 150        # about a minute of flow
MIN_REAL_SOL = 15.0         # real reserve needed before we touch a coin
MIN_NET_IN_SOL = 1.8        # net buy flow inside the lookback
MIN_BUYERS = 6              # distinct wallets buying in the lookback
MIN_RISE = 0.06             # price up at least 6% across the lookback
MAX_RISE = 0.60             # but not already vertical: that top is sold
MAX_SINGLE_SHARE = 0.55     # one wallet may not be most of the buying
STAKE_SOL = 0.03

# Exit gates, measured against the curve price when our buy was decided.
TAKE_PROFIT = 0.15
STOP_LOSS = -0.06
TRAIL_ARM = 0.06            # once up 6%, protect most of it
TRAIL_GIVEBACK = 0.035
MAX_HOLD_SLOTS = 200        # flow trades decay fast; free the slot
FADE_NET_SOL = -0.45        # heavy net selling while we hold: leave

SLIPPAGE_BPS = 900
MAX_BUYS = 36               # hard cap on entries: fees punish overtrading
MIN_BUY_GAP_SLOTS = 1200    # pacing between entries, in slots


class Coin:
    __slots__ = ("born", "trades", "peak_price", "entry_price", "entry_slot", "sold")

    def __init__(self, born):
        self.born = born
        self.trades = deque()        # (slot, signed_sol, buyer_or_none, price)
        self.peak_price = 0.0
        self.entry_price = None
        self.entry_slot = None
        self.sold = False


coins = {}
buys_sent = 0
first_slot = None
last_buy_slot = -10**9


def curve_price(curve):
    if curve.virtual_token_reserves <= 0:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def note_events(state, batch):
    for e in batch["events"]:
        mint = e["mint"]
        coin = coins.get(mint)
        if coin is None:
            coin = coins[mint] = Coin(batch["slot"])
        if e["event"] != "TradeEvent":
            continue
        curve = state.curves.get(mint)
        price = curve_price(curve) if curve else 0.0
        amount = int(e.get("quote_amount") or e.get("sol_amount") or 0) / SOL
        if e.get("is_buy"):
            coin.trades.append((batch["slot"], amount, e.get("user"), price))
        else:
            coin.trades.append((batch["slot"], -amount, None, price))
        while coin.trades and batch["slot"] - coin.trades[0][0] > LOOKBACK_SLOTS:
            coin.trades.popleft()


def flow_stats(coin):
    net = 0.0
    buyers = {}
    first_price = 0.0
    for _slot, signed, user, price in coin.trades:
        net += signed
        if signed > 0 and user:
            buyers[user] = buyers.get(user, 0.0) + signed
        if price > 0 and first_price == 0.0:
            first_price = price
    bought = sum(buyers.values())
    biggest = max(buyers.values()) if buyers else 0.0
    share = biggest / bought if bought > 0 else 1.0
    return net, len(buyers), share, first_price


def entry_gates(state):
    """Strict gates, relaxed late if the round-trip guardrail is at risk.

    The final window is six hours; strict flow signals alone might not
    reach twenty round trips in a quiet window, and missing the bar
    ranks below every entry that meets it. So when the slot clock says
    most of the window is gone and entries are behind pace, the gates
    step down -- still demanding real reserve and real net buying, just
    less of each.
    """
    elapsed = state.slot - (first_slot or state.slot)
    if elapsed > 85000 and buys_sent < 22:
        return 3.0, 0.4, 3
    if elapsed > 60000 and buys_sent < 24:
        return 6.0, 0.7, 4
    return MIN_REAL_SOL, MIN_NET_IN_SOL, MIN_BUYERS


def wants_entry(state, mint, coin):
    curve = state.curves.get(mint)
    if curve is None or curve.complete or coin.sold:
        return False
    age = state.slot - coin.born
    if age < MIN_AGE_SLOTS or age > MAX_AGE_SLOTS:
        return False
    min_real, min_net, min_buyers = entry_gates(state)
    if curve.real_quote_reserves < min_real * SOL:
        return False
    net, buyers, share, first_price = flow_stats(coin)
    if net < min_net or buyers < min_buyers or share > MAX_SINGLE_SHARE:
        return False
    price = curve_price(curve)
    if price <= 0 or first_price <= 0:
        return False
    rise = price / first_price - 1.0
    return MIN_RISE <= rise <= MAX_RISE


def wants_exit(state, mint, coin):
    curve = state.curves.get(mint)
    if curve is None or coin.entry_price is None:
        return False
    if curve.complete:
        return False  # the harness closes completed curves itself
    price = curve_price(curve)
    if price <= 0:
        return False
    coin.peak_price = max(coin.peak_price, price)
    gain = price / coin.entry_price - 1.0
    if gain >= TAKE_PROFIT or gain <= STOP_LOSS:
        return True
    if coin.peak_price / coin.entry_price - 1.0 >= TRAIL_ARM:
        if price <= coin.peak_price * (1.0 - TRAIL_GIVEBACK):
            return True
    if state.slot - (coin.entry_slot or state.slot) >= MAX_HOLD_SLOTS:
        return True
    net, _buyers, _share, _first = flow_stats(coin)
    return net <= FADE_NET_SOL and gain < 0.03


def on_batch(state, batch):
    global buys_sent, first_slot, last_buy_slot
    if first_slot is None:
        first_slot = batch["slot"]
    note_events(state, batch)
    caps = state.hello["caps"]
    orders = []

    # Exits first: a freed slot and freed cash can be reused next batch.
    for mint, holding in list(state.positions.items()):
        coin = coins.get(mint)
        if coin is None:
            coin = coins[mint] = Coin(batch["slot"])
            curve = state.curves.get(mint)
            coin.entry_price = curve_price(curve) if curve else None
            coin.entry_slot = batch["slot"]
            coin.peak_price = coin.entry_price or 0.0
        if len(orders) < caps["max_orders_per_batch"] and wants_exit(state, mint, coin):
            orders.append({
                "side": "sell",
                "mint": mint,
                "token_amount": holding.token_amount,
                "max_slippage_bps": SLIPPAGE_BPS,
            })
            coin.sold = True

    slots_free = caps["max_open_positions"] - state.committed_position_count()
    free_cash = state.free_cash_lamports()
    tx = state.tx_fee_lamports()
    # Only coins that traded in this batch can newly pass the flow gates,
    # so scanning those keeps each batch cheap and the order deterministic.
    seen = []
    for e in batch["events"]:
        if e["mint"] not in seen:
            seen.append(e["mint"])
    for mint in seen:
        if slots_free <= 0 or len(orders) >= caps["max_orders_per_batch"]:
            break
        if buys_sent >= MAX_BUYS or batch["slot"] - last_buy_slot < MIN_BUY_GAP_SLOTS:
            break
        if mint in state.positions:
            continue
        coin = coins.get(mint)
        if coin is None or coin.entry_price is not None:
            continue
        if not wants_entry(state, mint, coin):
            continue
        stake = min(int(STAKE_SOL * SOL), state.max_buy_lamports(mint))
        if stake < SOL // 100 or free_cash < stake + tx:
            continue
        orders.append({
            "side": "buy",
            "mint": mint,
            "quote_lamports": stake,
            "max_slippage_bps": SLIPPAGE_BPS,
        })
        curve = state.curves[mint]
        coin.entry_price = curve_price(curve)
        coin.peak_price = coin.entry_price
        coin.entry_slot = batch["slot"]
        free_cash -= stake + tx
        slots_free -= 1
        buys_sent += 1
        last_buy_slot = batch["slot"]
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
