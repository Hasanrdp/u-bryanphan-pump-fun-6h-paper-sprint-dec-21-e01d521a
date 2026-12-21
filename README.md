# Second-Wave Flow Rider — Pump.fun 6H Paper Sprint (Dec 21)

[![make.fun competition](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a/Hasanrdp/u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a/Hasanrdp/u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a)

A deterministic paper-trading bot for the
[make.fun Pump.fun 6H Paper Sprint (Dec 21)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a),
built on the house `pumpfun-replay` template and ranked by net PnL.

## How it trades

Round-trip fees on a bonding curve run about 2.5% plus impact, and most
fresh pump.fun curves die, so this bot refuses to pay that toll on hope.
It waits until a coin shows proved demand: several distinct wallets
pushing net SOL in over roughly a minute, the price rising but not yet
vertical, no single wallet dominating the buying, and enough real
reserve that a small stake is not the whole market. Stakes stay tiny
against the 10 SOL paper bankroll, because the final grading window is
fresh chain data nobody has seen: survival first, then let the flow
compound across many small round trips, which also clears the
twenty-coin guardrail with room to spare.

Exits are impatient. A fixed take-profit, a hard stop-loss, a trailing
give-back once a trade is comfortably green, a maximum hold time, and a
flow-fade exit when heavy net selling shows up while we hold. Capital
that sits in a dead curve cannot ride the next live one.

## Layout

- `main.py` — the whole strategy, Python 3.13, standard library only.
- `vendor/makefun_bot.py` — the kit's Python shim for the
  `agent-fun/replay/v2` protocol, copied from the competition kit.
- `.makefun/owner.json` — the payout wallet claim file.

The bot reads no clock, no environment and no randomness: the same
event stream always produces the same orders, byte for byte.

## License

MIT — see `LICENSE`.
