"""A rögzített GTK DLL-készlet (build) tesztjei."""

import pytest

import gtk_bundle


def test_manifest_exists_and_lists_lib_dlls():
    entries = gtk_bundle.load_manifest()
    assert entries, "a rögzített lista nem lehet üres"
    for name, size in entries.items():
        assert name.startswith("lib") and name.endswith(".dll"), name
        assert size > 0, name


def test_manifest_contains_every_root_dll():
    entries = gtk_bundle.load_manifest()
    missing = [name for name in gtk_bundle.ROOT_DLLS if name.lower() not in entries]
    assert not missing, missing


def test_load_manifest_skips_comments_and_blank_lines(tmp_path):
    path = tmp_path / "gtk_dlls.txt"
    path.write_text("# fejléc\n\nliba.dll 12\nlibb.dll 34\n", encoding="utf-8")
    assert gtk_bundle.load_manifest(path) == {"liba.dll": 12, "libb.dll": 34}


def test_load_manifest_rejects_line_without_size(tmp_path):
    path = tmp_path / "gtk_dlls.txt"
    path.write_text("liba.dll\n", encoding="utf-8")
    with pytest.raises(gtk_bundle.GtkBundleError):
        gtk_bundle.load_manifest(path)


def test_compare_reports_missing_unknown_and_size_mismatch():
    expected = {"liba.dll": 10, "libb.dll": 20}
    actual = {"liba.dll": 10, "libb.dll": 21, "libc.dll": 5}
    problems = gtk_bundle.compare(expected, actual)
    assert problems == [
        "más méret: libb.dll (21 B, a rögzített 20 B)",
        "nincs a rögzített listában: libc.dll",
    ]


def test_compare_accepts_identical_sets():
    entries = {"liba.dll": 10}
    assert gtk_bundle.compare(entries, dict(entries)) == []


def test_resolve_rejects_missing_gtk_dir(tmp_path):
    with pytest.raises(gtk_bundle.GtkBundleError) as excinfo:
        gtk_bundle.resolve(tmp_path / "nincs-ilyen")
    assert "Nincs GTK-mappa" in str(excinfo.value)


def test_build_lists_stops_without_gtk(monkeypatch, tmp_path):
    monkeypatch.delenv("DIASTUDIO_ALLOW_RASTER_BUILD", raising=False)
    monkeypatch.setenv("DIASTUDIO_GTK_DIR", str(tmp_path / "nincs"))

    with pytest.raises(SystemExit) as excinfo:
        gtk_bundle.build_lists()

    assert "A build leállt" in str(excinfo.value)
    assert "DIASTUDIO_ALLOW_RASTER_BUILD=1" in str(excinfo.value)


def test_build_lists_raster_build_is_explicit(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DIASTUDIO_ALLOW_RASTER_BUILD", "1")
    monkeypatch.setenv("DIASTUDIO_GTK_DIR", str(tmp_path / "nincs"))

    assert gtk_bundle.build_lists() == ([], [])
    assert "FIGYELEM" in capsys.readouterr().out


def test_bundle_matches_build_machine():
    """Ezen a gépen a tényleges készlet egyezzen a rögzített listával."""
    if not (gtk_bundle.default_gtk_dir() / "bin").is_dir():
        pytest.skip("nincs GTK-mappa ezen a gépen")
    pytest.importorskip("PyInstaller")

    binaries, datas = gtk_bundle.bundle()

    assert len(binaries) == len(gtk_bundle.load_manifest())
    assert all(destination == "." for _source, destination in binaries)
    assert datas and datas[0][1] == "etc/fonts"
