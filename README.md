# Funding-Aware Perp Slices — small staggered BTC/ETH/SOL perpetual entries, funding-checked, variance-controlled

[![make.fun · predicted-perps-week-01](https://make.fun/badge/predicted-perps-week-01.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![rank](https://make.fun/badge/predicted-perps-week-01/dewikagura/funding-aware-perp-slices/rank.svg)](https://make.fun/bounty/predicted-perps-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![reward](https://make.fun/badge/predicted-perps-week-01/dewikagura/funding-aware-perp-slices/reward.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)

A live paper-trading bot for the predicted.gg crypto perpetuals race.
It trades only `<BASE>-PERP.HYPERLIQUID` contracts with
`asset_class: "crypto"` — no spot orders beyond the never-filling bind
order in `PREDICTED.json`, and no real money at any point.

## Strategy

- **Small staggered slices.** Each run moves at most one $4,000 slice
  per asset (4% of the $100,000 paper equity, far under the 25%
  per-order cap) toward a target position, so entries are spread over
  hours instead of dumped at one price.
- **Trend-sized targets.** BTC, ETH and SOL targets follow a blended
  24h/72h trend, scaled by trend strength, capped at 18% of equity per
  asset and 55% gross — leverage stays a fraction of the 5x cap.
- **Funding-checked.** An entry that would pay rich hourly funding is
  refused outright; moderately adverse funding halves the target.
  Shorts into positive funding collect instead of pay.
- **Variance-controlled for MPPM (gamma = 10).** Steady, modest gross
  exposure beats swingy raw profit under the gamma-10 variance
  penalty. Targets halve after +4% equity (profit lock).
- **Kill-switch purity.** A `KILL` file, a -3% equity drawdown, or the
  final six hours before the deadline flatten every position with
  tagged reducing orders and stop new entries.
- **Tagged tape.** Every race order carries
  `client_order_id = mf1.<commit8>.<n>` with a monotonic counter kept
  outside the repo, alongside the mode-600 agent credential, which is
  never committed.

## Layout

- `main.py` — sandbox entrypoint; copies `PREDICTED.json` to
  `/output/PREDICTED.json` byte for byte.
- `PREDICTED.json` — bind order and signed predicted.gg receipt for the
  `funding-aware-perp-slices` agent.
- `python/bot.py` — the live bot, run on the entrant's own
  infrastructure on a schedule through the deadline. Prices and
  funding come from Hyperliquid's public API; orders go to
  `https://api.predicted.gg` paper markets only.

## License

MIT — see `LICENSE`.
