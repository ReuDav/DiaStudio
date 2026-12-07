"""A csomagolt build export-önellenőrzése (ugyanaz fut az exe-ből)."""

from slidestudio.selftest import REPORT_NAME, run_export_selftest


def test_export_onellenorzes_minden_export_sikerul(tmp_path):
    result = run_export_selftest(tmp_path)

    assert result == 0
    report = (tmp_path / REPORT_NAME).read_text(encoding="utf-8")
    assert report.startswith("OK")
    assert "[HIBA]" not in report
    for name in ("proba.pptx", "proba.pdf", "proba.html", "minta.webp"):
        assert (tmp_path / name).stat().st_size > 0
    assert "4 dia visszaolvasva" in report
