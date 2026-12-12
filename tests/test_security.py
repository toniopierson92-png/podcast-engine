"""La clé API n'apparaît jamais dans les logs ni dans les messages d'erreur."""

import logging

from podcast_engine.config import Settings, install_secret_filter, redact


def test_secret_filter_masks_key(caplog):
    secret = "AIzaTEST-not-a-real-key-123"
    install_secret_filter(secret)
    logging.getLogger().addHandler(caplog.handler)
    caplog.handler.addFilter(next(f for f in logging.getLogger().filters))
    with caplog.at_level(logging.WARNING):
        logging.getLogger("x").warning("échec avec clé %s", secret)
    assert secret not in caplog.text and "***" in caplog.text


def test_settings_repr_hides_key():
    s = Settings(api_key="AIzaSECRET")
    assert "AIzaSECRET" not in repr(s)
    assert redact("erreur AIzaSECRET", s) == "erreur ***"
