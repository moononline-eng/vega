# Known weaknesses of milestone 1

## Data
- Prices come from one unofficial source and were not compared with a second one.
- Some opening prices are doubtful: 1997-10-28, 2001-09-17, and several in 2016 and
  2017 that may be copied from the previous close. One trade was made on a day
  where the open equals the previous close.
- Yahoo may have adjusted low and high, so that check is weaker than it looks.
- The Riksbank rate is a reference rate, not a price anyone could trade at. The
  time of day it was set was not checked.

## Costs and trading
- The fees and the spread are placeholders, not quotes from a real broker, and are
  the same for all years. Real costs in the 1990s were probably higher.
- Every trade gets exactly the open plus half the spread, for any size. Delays,
  bad fills and stressed markets are not modelled.
- Fractional shares are assumed. Live trading may require whole shares.
- Money from a sale can be used at once. Settlement time is ignored.

## Returns
- All taxes are ignored, including tax on dividends and on gains.
- Dividends are reinvested at no cost on the day the share price drops for them,
  although they are paid out later.
- Cash earns 0%, which probably understates the strategy, since it was in cash on
  22.6% of the days.
- SPY is research only. A UCITS fund has other fees, taxes, currency and trading
  hours, so its result would differ.

## Risk
- **The planned 40% stop is not included in the backtest.**
- Drawdown uses closing values, so falls during a day are not seen.
- The 40% limit is judged in USD. In SEK the strategy's drawdown was 40.69%,
  because the exchange rate also moves.
- Exchange-rate risk is not hedged.

## Statistics
- It is one instrument, in one country, over one period in which US stocks rose
  strongly.
- The period has only a few large falls, so the drawdown result depends on few
  events.
- The 200-day rule is widely known, and was chosen knowing roughly how US markets
  had behaved. The development data is therefore not a fully independent test.
- The Sharpe difference (0.651 against 0.629) is small. Whether it is more than
  chance was not tested.
- Results depend on the start date and the end date. Other periods were not tested.

## Software
- The tests show that the code does what was designed, not that the design matches a
  real broker.
- There is no way to approve a move above 15%. If one appears, the run stops.
- `run_backtest.py` has no option for the locked test, and starting a test period
  in 2022 has not been connected. The loader's flag exists and is tested.
