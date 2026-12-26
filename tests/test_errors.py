"""Nyers kivétel nem kerülhet a felületre."""

import errno

import pytest
import requests

from slidestudio.errors import friendly_error
from slidestudio.exporters import export_html, export_pdf, export_pptx
from slidestudio.llm import OllamaClient, OllamaError
from slidestudio.models import Deck, Slide
from slidestudio.project import ProjectError, load_project
from slidestudio.templates.themes import get_theme


@pytest.mark.parametrize(
    "exc, expected",
    [
        (PermissionError(13, "Permission denied", "C:/x/ora.pptx"), "ora.pptx"),
        (FileNotFoundError(2, "No such file", "C:/x/ora.pptx"), "nem található"),
        (OSError(errno.ENOSPC, "No space left on device"), "Betelt a lemez"),
        (KeyError("slides"), "Váratlan hiba"),
        (ProjectError("Magyar szöveg."), "Magyar szöveg."),
    ],
)
def test_kivetelbol_magyar_szoveg(exc, expected):
    text = friendly_error(exc)
    assert expected in text
    for raw in ("Permission", "No such", "No space", "Errno", "slides"):
        assert raw not in text


@pytest.mark.parametrize("export, name", [(export_pptx, "a.pptx"), (export_pdf, "a.pdf"), (export_html, "a.html")])
def test_nem_irhato_exportcel_ertheto_hibat_ad(tmp_path, export, name):
    target = tmp_path / name
    target.mkdir()  # mappa van a fájl helyén: a mentés biztosan elbukik
    with pytest.raises(Exception) as info:
        export(Deck(slides=[Slide(title="A")]), target, get_theme("minimal-light"))
    assert "Errno" not in friendly_error(info.value)
    assert "próbáld újra" in friendly_error(info.value).lower()


def test_serult_projekt_uzenete(tmp_path):
    path = tmp_path / "x.diastudio.json"
    path.write_text("{nem json", encoding="utf-8")
    with pytest.raises(ProjectError, match="sérült"):
        load_project(path)


def test_ollama_hiba_nem_mutat_technikai_reszletet(monkeypatch):
    def refuse(*_a, **_k):
        raise requests.ConnectionError("HTTPConnectionPool")

    monkeypatch.setattr("slidestudio.llm.ollama_client.requests.post", refuse)
    with pytest.raises(OllamaError) as info:
        OllamaClient().generate("x")
    text = str(info.value)
    assert "Ollama" in text and "Connection" not in text and "ollama serve" not in text
