import pytest

from quantflow.data import DataError, UploadStore, parse_csv, simulated_prices, today


def csv(rows, header='Date,Close'):
    return '\n'.join([header, *rows]).encode()


def days(n):
    return [f'2024-{1 + i // 28:02d}-{1 + i % 28:02d}' for i in range(n)]


def test_simulated_prices_are_stable_and_stop_today():
    df = simulated_prices('NABIL')
    assert df.equals(simulated_prices('NABIL')) and df.index[-1] <= today()
    assert (df['High'] >= df[['Open', 'Close']].max(axis=1)).all()
    assert (df['Low'] <= df[['Open', 'Close']].min(axis=1)).all()


def test_csv_is_sorted_cleaned_and_filled():
    rows = [f'{d},"1,{i:03d}.5"' for i, d in enumerate(days(70))]
    df = parse_csv(csv([*reversed(rows), 'not a date,5', '2025-01-01,-4']))
    assert len(df) == 70 and df.index.is_monotonic_increasing
    assert df['Close'].iloc[3] == 1003.5 and df['Open'].iloc[3] == 1002.5


@pytest.mark.parametrize('raw', [b'', b'\xff\xfe\x00', b'a,b\n1,2', csv(['2024-01-01,5'])])
def test_bad_files_get_a_clear_error(raw):
    with pytest.raises(DataError):
        parse_csv(raw)


def test_upload_names_cannot_escape_the_folder(tmp_path):
    store = UploadStore(str(tmp_path))
    for name in ('../x', 'a/b', '', 'x' * 13):
        with pytest.raises(DataError):
            store.save(name, b'')
