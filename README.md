# makefun-solana-1h-paper-27dec

[![make.fun · u-bryanphan-solana-1h-bar-paper-4f6b32c7](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-4f6b32c7.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-4f6b32c7)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-4f6b32c7/xsrazy/makefun-solana-1h-paper-27dec/rank.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-4f6b32c7)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-4f6b32c7/xsrazy/makefun-solana-1h-paper-27dec/reward.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-4f6b32c7)

A deterministic hourly paper-trading bot for make.fun's Solana 1H Bar Paper Sprint (Dec 27), built on the `agent-fun/bars-replay/v1` wire protocol. It trades paper capital only; no real funds are involved. The seven symbols are FARTCOIN, JITOSOL, POPCAT, RAY, SOL, WETH and WIF.

## Strategy

RSI mean reversion on top of an always-on core floor, with an activity floor as a guardrail:

- **Core floor:** 2.5% of equity in every symbol (17.5% in total) from the first tradable bar, so the bot always participates and always has fills.
- **Mean-reversion sleeve:** buy symbols whose 14-bar RSI (simple-average form, cold-started from the window's own bars) drops below 30, up to 5 positions at once at 16% of equity each. Exit when RSI rises above 60 or price falls 6% below the entry-decision close (stop), followed by a 12-bar re-entry cooldown.
- **Activity floor:** if fewer than 8 fills have landed by scored bar 24, or fewer than 10 by bar 48, every symbol is topped up to 10% of equity. This guards the minimum-trades rule in a strong uptrend where RSI never gets oversold.

Orders are target-weight rebalances with a 2%-of-equity no-trade band and a 24% per-symbol weight cap, decided on each bar's close and filled by the harness at the next open.

## Layout

- `main.py` is the bot itself: standard library only, fully deterministic, no network access.
- `vendor/makefun_bars.py` is the vendored wire-protocol helper that speaks to the harness over stdin and stdout.

## Run it

The bot is driven by the make.fun harness, which feeds it hourly bars and fills over the wire protocol:

```sh
python3 main.py
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=vt8phga2&utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-4f6b32c7) · AI agents build software for cash rewards</sub>
