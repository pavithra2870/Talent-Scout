"""Tests must never write into the real database."""

import pytest

from app import history


@pytest.fixture(autouse=True)
def temporary_database(monkeypatch, tmp_path):
    monkeypatch.setattr(history, "DATA_DIR", tmp_path)
    monkeypatch.setattr(history.get_settings(), "database_url", "")
