# Vega

A personal trading research project. Milestone 1 is a backtester that compares
one simple strategy honestly with buy-and-hold. It cannot place orders.

**Status:** step 1 of 7 (setup). There is no data or backtest yet.

## Setup (Windows PowerShell, Python 3.13)

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m pytest
```

Settings are in `config.toml`. Design decisions and reasons are in
`docs/architecture.md`.
