# -*- mode: python ; coding: utf-8 -*-
import os
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules


a = Analysis(
    ['desktop_main.py'],
    pathex=[],
    binaries=[],
    datas=[('app/geometry/native_entry.py', 'app/geometry'),
           ('app/geometry/freecad-1.0.2-linux-x86_64.json.gz', 'app/geometry'), ('alembic.ini', '.'),
           ('migrations/env.py', 'migrations'), ('app/persistence/baseline_manifest.json', 'app/persistence')]
    + [(str(path), 'migrations/versions') for path in sorted(Path('migrations/versions').glob('*'))
       if path.suffix in {'.py', '.sql', '.json'} and path.is_file()]
    + [(str(path), 'app/data') for path in sorted(Path('app/data').glob('*.json'))] + (
        [(os.environ['PANEL_BUILD_ID_FILE'], '.')] if 'PANEL_BUILD_ID_FILE' in os.environ else []),
    hiddenimports=collect_submodules('psycopg') + ['psycopg_binary', 'sqlalchemy.dialects.postgresql.psycopg'],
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
    name='panel-backend',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
