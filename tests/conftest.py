import os
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture
def make_prices():
    """A price table from lists of opens and closes."""
    def make(opens, closes=None):
        closes = opens if closes is None else closes
        return pd.DataFrame({'Open': opens, 'High': np.maximum(opens, closes), 'Low': np.minimum(opens, closes),
                             'Close': closes, 'Volume': 1000.0}, index=pd.date_range('2024-01-01', periods=len(opens)),
                            ).astype(float)
    return make


@pytest.fixture
def client(tmp_path, monkeypatch):
    from app import app
    from quantflow import userdata
    monkeypatch.setattr(userdata, 'DATA_DIR', str(tmp_path))
    app.config['TESTING'] = False
    guest = app.test_client()
    guest.get('/demo')
    return guest
