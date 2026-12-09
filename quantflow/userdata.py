"""Small JSON files holding one user's portfolios and alerts."""

import hashlib
import json
import os
import secrets
import tempfile

DATA_DIR = os.environ.get('QUANTFLOW_DATA', 'portfolios')


def user_dir(user):
    # A hash keeps different users apart whatever characters their email contains.
    return os.path.join(DATA_DIR, hashlib.sha256(user.encode()).hexdigest()[:32])


def new_id():
    return secrets.token_hex(8)


class JsonFile:
    def __init__(self, user, name, default):
        self.path = os.path.join(user_dir(user), name)
        try:
            with open(self.path) as f:
                self.data = json.load(f)
        except FileNotFoundError:
            self.data = default

    def save(self):
        folder = os.path.dirname(self.path)
        os.makedirs(folder, exist_ok=True)
        # Write to a temporary file first, so a crash cannot leave a half-written one.
        with tempfile.NamedTemporaryFile('w', dir=folder, delete=False) as f:
            json.dump(self.data, f)
        os.replace(f.name, self.path)
