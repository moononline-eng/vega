# Data snapshots

The data files are not in git. Their SHA-256 hashes are recorded here, so a
result can be traced to exact data. `data/<name>/manifest.json` holds the same
hashes, and the loader refuses files that do not match it.

Keep a private backup of `data/`. Downloading again gives different adjusted
prices after each new dividend, so a lost snapshot cannot be recreated exactly.

## development-2026-12-22

Downloaded 2026-12-22 19:16 UTC. Covers 1993-01-29 to 2021-12-31.

| File | Rows | SHA-256 |
|---|---|---|
| `spy.csv` | 7285 | `2345229701685a39f17db7c92d274ef14389d3d014d8f9d2e7ebdc87c9cf14c1` |
| `spy_dividends.csv` | 117 | `0606d72c40bcfc730e720bf42db223ee41f464ebf24bf35d1f5375aca35b51f1` |
| `usdsek.csv` | 7265 | `db2780b2f261bc4fb77dd163993f6ed4b56088f4364252989278e594cd76adf5` |

**Validation:** no problems found. No move above 15%. 25 SPY entries above 7%,
on 19 different days, were reviewed by the user (see below). No USD/SEK move is
above 7%.

**The user's review of the 19 large-move days, 2026-12-22,** before any strategy
result was seen:
- **Doubted:** the opening prices on 1997-10-28 and 2001-09-17. They look too low
  compared with the index that day.
- **Accepted:** all other days.

All prices are kept unchanged. If a trade happens on a doubted day, an extra run
is reported where that trade uses the day's close instead. That run is a
robustness check and does not decide the outcome.

**Opening prices:**
- 1993 and 1994: the open equals the previous close on 14.2% and 9.5% of days.
  Prices then moved in coarse steps of a fraction of a dollar. In 1993 a
  difference of one step up or down was about as common as no difference, so
  this looks like coarse prices rather than copied values.
- 2016 and 2017: the open equals the previous close on 10 and 13 days, while
  each difference of 1 to 3 cents occurred on at most 4 days. Some of these
  opens are probably copied from the previous close.
- 2006 has 8 such days, slightly more than its neighbours. This is unclear.

**Not verified:** prices were not compared with a second source. Open and close
always lie between low and high, but Yahoo may have adjusted low and high to
make that true.
