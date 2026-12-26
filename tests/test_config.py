"""Beállítások .env körbeírása és visszaolvasása."""

from pathlib import Path

from slidestudio.config import ENV_KEYS, Settings


def test_env_mentes_es_visszaolvasas(tmp_path, monkeypatch):
    env_path = tmp_path / ".env"
    env_path.write_text("# saját megjegyzés\nOLLAMA_MODEL=régi\n", encoding="utf-8")

    settings = Settings(
        ollama_url="http://127.0.0.1:11434",
        ollama_model="qwen2.5",
        pexels_api_key="kulcs #1",
        image_max_width=2400,
        image_quality=91,
        image_format="jpeg",
        theme="minimal-ink",
    ).normalized()
    settings.save(env_path)

    text = env_path.read_text(encoding="utf-8")
    assert "# saját megjegyzés" in text
    assert text.count("OLLAMA_MODEL=") == 1
    assert "IMAGE_FORMAT=jpeg" in text

    for key in ENV_KEYS.values():
        monkeypatch.delenv(key, raising=False)
    loaded = Settings.from_env(env_path).normalized()

    assert loaded.ollama_model == "qwen2.5"
    assert loaded.pexels_api_key == "kulcs #1"
    assert loaded.image_max_width == 2400
    assert loaded.image_quality == 91
    assert loaded.image_format == "jpeg"
    assert loaded.theme == "minimal-ink"


def test_normalizalas_hatarok():
    settings = Settings(
        ollama_url="http://localhost:11434/",
        image_max_width=99999,
        image_max_height=10,
        image_quality=100,
        image_format="bmp",
    ).normalized()

    assert settings.ollama_url == "http://localhost:11434"
    assert settings.image_max_width == 3840
    assert settings.image_max_height == 180
    assert settings.image_quality == 95
    assert settings.image_format == "webp"


def test_alap_ertekek_ures_kornyezetben(tmp_path, monkeypatch):
    for key in ENV_KEYS.values():
        monkeypatch.delenv(key, raising=False)
    loaded = Settings.from_env(Path(tmp_path) / "nincs.env")
    assert loaded.ollama_url == "http://127.0.0.1:11434"
    assert loaded.theme == "minimal-light"


def test_megszunt_kepszolgaltatok_beallitasa_nem_akad_be_es_nem_vesz_el(tmp_path):
    """A régi .env Unsplash- és Pixabay-sorai a fájlban maradnak, csak nem használjuk."""
    env_path = tmp_path / ".env"
    old = "UNSPLASH_ACCESS_KEY=teszt\nIMAGE_PROVIDER_ORDER=pexels,unsplash,pixabay\n"
    env_path.write_text(old, encoding="utf-8")
    Settings().save(env_path)
    assert env_path.read_text(encoding="utf-8").startswith(old)
