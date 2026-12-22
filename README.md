# Vega

A personal trading research project. Milestone 1 is a backtester that compares
one simple strategy honestly with buy-and-hold. It cannot place orders.

**Status:** step 3 of 7 (strategy signal). There is no backtest yet, and
the signal has not been run on real data.

## Setup (Windows PowerShell, Python 3.13)

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-lock.txt
.\.venv\Scripts\python -m pytest
```

## Data

```powershell
.\.venv\Scripts\python download_data.py   # new snapshot, through 2021 only
.\.venv\Scripts\python check_data.py      # validation report
```

Settings are in `config.toml`. Design decisions and reasons are in
`docs/architecture.md`.
