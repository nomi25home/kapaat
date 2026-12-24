import pytest

from app.config import get_settings
from app.services import secretbox


def test_round_trip_and_ciphertext_hides_the_value():
    sealed = secretbox.seal("sk-secret-value")
    assert sealed.startswith("enc:v1:") and "sk-secret-value" not in sealed
    assert secretbox.seal("sk-secret-value") != sealed  # random IV
    assert secretbox.unseal(sealed) == "sk-secret-value"


def test_empty_stays_empty():
    assert secretbox.seal("") == "" and secretbox.unseal("") == ""


def test_plain_or_foreign_values_are_unreadable(monkeypatch):
    with pytest.raises(secretbox.Unreadable):
        secretbox.unseal("sk-plain-text")
    sealed = secretbox.seal("sk-secret-value")
    monkeypatch.setattr(get_settings(), "secret_key", "another-secret-key-that-is-long-enough-000")
    with pytest.raises(secretbox.Unreadable):
        secretbox.unseal(sealed)
