# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import sys
from PyInstaller.utils.hooks import collect_submodules, collect_data_files

root = Path(SPEC).parent.resolve()
vendor = root.parent / "arkshop_web" / "vendor"
sys.path.insert(0, str(vendor))
a = Analysis([str(root / "owner_indexer.py")],
             pathex=[str(root / "tools"), str(vendor)],
             binaries=[], datas=collect_data_files("arkparser") + [(str(vendor / "arkparser.LICENSE"), "licenses"), (str(vendor / "arkparser.SOURCE"), "licenses")],
             hiddenimports=collect_submodules("arkparser"),
             hookspath=[], hooksconfig={}, runtime_hooks=[], excludes=[],
             noarchive=False, optimize=1)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="ARKLAND-OwnerIndexer",
          debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
          console=True, disable_windowed_traceback=False)
