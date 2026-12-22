"""Tests for downloading, saving and loading, using made-up data only."""

import json
from datetime import date
from pathlib import Path

import pytest

import vega.data as data
from vega.data import DataError, LockedDataError, download_snapshot, load_snapshot

FIRST = date(2021, 12, 30)
LAST = date(2021, 12, 31)

# 14:30 UTC is 09:30 in New York in winter.
DEC_30 = 1640874600
DEC_31 = DEC_30 + 86400
JAN_3 = DEC_30 + 4 * 86400


def yahoo_payload(timestamps: list[int]) -> dict:
    count = len(timestamps)
    return {
        "chart": {
            "result": [
                {
                    "meta": {"symbol": "SPY", "currency": "USD"},
                    "timestamp": timestamps,
                    "events": {
                        "dividends": {"x": {"amount": 1.5, "date": timestamps[0]}}
                    },
                    "indicators": {
                        "quote": [
                            {
                                "open": [100.0] * count,
                                "high": [110.0] * count,
                                "low": [90.0] * count,
                                "close": [105.0] * count,
                                "volume": [1000] * count,
                            }
                        ],
                        "adjclose": [{"adjclose": [52.5] * count}],
                    },
                }
            ]
        }
    }


class FakeInternet:
    """Answers instead of Yahoo and the Riksbank, and counts the calls."""

    def __init__(self, timestamps: list[int], rate_dates: list[str]) -> None:
        self.yahoo = yahoo_payload(timestamps)
        self.riksbank = []
        for rate_date in rate_dates:
            self.riksbank.append({"date": rate_date, "value": 9.1234})
        self.calls = 0

    def fetch(self, url: str, parameters: dict[str, str]) -> dict | list:
        self.calls += 1
        if url.startswith(data.YAHOO_URL):
            return self.yahoo
        return self.riksbank


def use_fake_internet(
    monkeypatch: pytest.MonkeyPatch, timestamps: list[int], rate_dates: list[str]
) -> FakeInternet:
    fake = FakeInternet(timestamps, rate_dates)
    monkeypatch.setattr(data, "fetch_json", fake.fetch)
    return fake


def save_normal_snapshot(monkeypatch: pytest.MonkeyPatch, folder: Path) -> None:
    use_fake_internet(monkeypatch, [DEC_30, DEC_31], ["2021-12-30", "2021-12-31"])
    download_snapshot(folder, FIRST, LAST)


def save_snapshot_with_2022(monkeypatch: pytest.MonkeyPatch, folder: Path) -> None:
    """Made-up 2022 data. The flag is needed to create it at all."""
    use_fake_internet(monkeypatch, [DEC_30, DEC_31, JAN_3], ["2021-12-30"])
    download_snapshot(folder, FIRST, date(2022, 1, 3), allow_locked_test=True)


def test_snapshot_is_saved_and_loaded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save_normal_snapshot(monkeypatch, tmp_path / "s")
    snapshot = load_snapshot(tmp_path / "s")

    assert snapshot.first_date == FIRST
    assert snapshot.last_date == LAST
    assert snapshot.prices["date"].dt.strftime("%Y-%m-%d").tolist() == [
        "2021-12-30",
        "2021-12-31",
    ]
    row = snapshot.prices.iloc[0]
    assert row["open"] == 100.0
    assert row["high"] == 110.0
    assert row["low"] == 90.0
    assert row["close"] == 105.0
    assert row["volume"] == 1000
    assert row["adj_close"] == 52.5
    # By hand: 100 * 52.5 / 105 = 50
    assert row["adj_open"] == 50.0
    assert snapshot.dividends["amount"].tolist() == [1.5]
    assert snapshot.rates["sek_per_usd"].tolist() == [9.1234, 9.1234]


def test_missing_yahoo_value_stays_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = use_fake_internet(monkeypatch, [DEC_30, DEC_31], ["2021-12-30"])
    fake.yahoo["chart"]["result"][0]["indicators"]["quote"][0]["open"][1] = None
    download_snapshot(tmp_path / "s", FIRST, LAST)
    prices = load_snapshot(tmp_path / "s").prices
    assert prices["open"].isna().tolist() == [False, True]


def test_wrong_instrument_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = use_fake_internet(monkeypatch, [DEC_30], ["2021-12-30"])
    fake.yahoo["chart"]["result"][0]["meta"]["symbol"] = "QQQ"
    with pytest.raises(DataError, match="Expected SPY"):
        download_snapshot(tmp_path / "s", FIRST, LAST)


@pytest.mark.parametrize("payload", [{}, {"chart": {"result": None}}])
def test_unexpected_yahoo_format_is_rejected(payload: dict) -> None:
    with pytest.raises(DataError, match="unexpected format"):
        data.parse_yahoo(payload)


def test_unexpected_riksbank_format_is_rejected() -> None:
    with pytest.raises(DataError, match="unexpected format"):
        data.parse_riksbank([{"date": "2021-12-30"}])


def test_snapshot_is_never_overwritten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save_normal_snapshot(monkeypatch, tmp_path / "s")
    with pytest.raises(DataError, match="never overwritten"):
        download_snapshot(tmp_path / "s", FIRST, LAST)


def test_changed_file_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save_normal_snapshot(monkeypatch, tmp_path / "s")
    path = tmp_path / "s" / data.PRICES_FILE
    path.write_text(path.read_text().replace("110.0", "111.0"))
    with pytest.raises(DataError, match="was changed"):
        load_snapshot(tmp_path / "s")


def test_missing_snapshot_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(DataError, match="No complete snapshot"):
        load_snapshot(tmp_path / "nothing")


def test_same_download_gives_identical_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save_normal_snapshot(monkeypatch, tmp_path / "a")
    save_normal_snapshot(monkeypatch, tmp_path / "b")
    for name in data.DATA_FILES:
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()


# --- The 2022 lock ---


def test_lock_date() -> None:
    assert data.LOCKED_FROM == date(2022, 1, 1)


def test_lock_boundary() -> None:
    data.check_lock(date(2021, 12, 31), allow_locked_test=False)
    with pytest.raises(LockedDataError):
        data.check_lock(date(2022, 1, 1), allow_locked_test=False)


def test_locked_download_fails_before_contacting_a_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = use_fake_internet(monkeypatch, [DEC_30], ["2021-12-30"])
    with pytest.raises(LockedDataError):
        download_snapshot(tmp_path / "s", FIRST, date(2022, 1, 3))
    assert fake.calls == 0
    assert not (tmp_path / "s").exists()


def test_locked_price_in_a_normal_download_is_not_saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_fake_internet(monkeypatch, [DEC_30, JAN_3], ["2021-12-30"])
    with pytest.raises(LockedDataError):
        download_snapshot(tmp_path / "s", FIRST, LAST)
    assert not (tmp_path / "s").exists()


def test_locked_rate_in_a_normal_download_is_not_saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_fake_internet(monkeypatch, [DEC_30], ["2021-12-30", "2022-01-03"])
    with pytest.raises(LockedDataError):
        download_snapshot(tmp_path / "s", FIRST, LAST)
    assert not (tmp_path / "s").exists()


def test_loading_locked_data_without_the_flag_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save_snapshot_with_2022(monkeypatch, tmp_path / "s")
    with pytest.raises(LockedDataError):
        load_snapshot(tmp_path / "s")


def test_loading_locked_data_with_the_flag_works(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save_snapshot_with_2022(monkeypatch, tmp_path / "s")
    snapshot = load_snapshot(tmp_path / "s", allow_locked_test=True)
    assert len(snapshot.prices) == 3


def test_wrong_manifest_cannot_hide_locked_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save_snapshot_with_2022(monkeypatch, tmp_path / "s")
    path = tmp_path / "s" / data.MANIFEST_FILE
    manifest = json.loads(path.read_text())
    manifest["last_date"] = "2021-12-31"
    path.write_text(json.dumps(manifest))
    with pytest.raises(LockedDataError):
        load_snapshot(tmp_path / "s")


def test_numbers_are_read_back_exactly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Awkward decimals: thirds and sevenths have no exact short form.
    values = []
    for i in range(1, 2001):
        values.append(i / 7 + i / 3)
    fake = use_fake_internet(monkeypatch, [DEC_30], [])
    for value in values:
        fake.riksbank.append({"date": "2021-12-30", "value": value})
    download_snapshot(tmp_path / "s", FIRST, LAST)
    assert load_snapshot(tmp_path / "s").rates["sek_per_usd"].tolist() == values
