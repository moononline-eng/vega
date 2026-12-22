# Vega

A personal trading research project. Milestone 1 is a backtester that compares
one simple strategy honestly with buy-and-hold. It cannot place orders.

**Status:** milestone 1 is built. The 200-day strategy failed the success criterion on
the development data, so it is not traded and the locked test is not run. See
`docs/experiments.md` and `docs/weaknesses.md`.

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
.\.venv\Scripts\python run_backtest.py    # all runs, development data only
```

Settings are in `config.toml`. Design decisions and reasons are in
`docs/architecture.md`.
