# -*- mode: python ; coding: utf-8 -*-
"""Fagyasztott build.

A vektoros PDF-hez (WeasyPrint) Pango/cairo DLL-ek kellenek. Az exe-be nem a
gép pillanatnyi MSYS2-állapota kerül, hanem a ``gtk_dlls.txt`` rögzített
készlete (lásd ``gtk_bundle.py``). Ha a GTK-mappa hiányzik vagy eltér a
rögzített listától, a build leáll; szándékos, raszteres PDF-fallbackkel
készülő exe-hez: ``DIASTUDIO_ALLOW_RASTER_BUILD=1``.
"""

import sys

sys.path.insert(0, SPECPATH)

import gtk_bundle  # noqa: E402  (a spec mappájából)

gtk_binaries, gtk_datas = gtk_bundle.build_lists()

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=gtk_binaries,
    datas=gtk_datas + [("slidestudio/ui/icons", "slidestudio/ui/icons")],
    hiddenimports=['weasyprint'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='DiaStudio',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
