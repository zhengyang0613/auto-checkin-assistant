"""裁剪 PyInstaller 产物（dist/CheckinAssistant）中未使用的资源，减小安装包体积。

只删除明确不用的内容：
  - QtWebEngine 调试版资源（*.debug.pak / *.debug.bin）与 DevTools 前端资源
  - WebEngine 多语言 pak（只保留 zh-CN.pak 与 en-US.pak）
  - Qt 翻译 qm（只保留 zh_CN / en）
  - 未使用的 QML 模块目录
  - 未使用的 Qt DLL（WebEngineQuick / Pdf / Quick3D / ShaderTools / Dialogs 等）
保留 QtQuick / QtQml / QtPositioning / QtWebChannel 等 WebEngine 运行时依赖。
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

REMOVE_QML_MODULES = (
    "QtQuick3D", "Qt5Compat", "Qt3D", "QtGraphs", "QtCharts",
    "QtDataVisualization", "QtLocation", "QtTest",
)
REMOVE_QML_SUBDIRS = ("VirtualKeyboard", "Pdf")
REMOVE_DLLS = (
    "Qt6WebEngineQuick.dll", "Qt6WebEngineQuickDelegatesQml.dll", "Qt6Pdf.dll",
    "Qt6ShaderTools.dll", "Qt6LabsStyleKit.dll",
)
REMOVE_DLL_GLOBS = ("Qt6Quick3D*.dll", "Qt6QuickDialogs2*.dll")
KEEP_LOCALES = {"zh-CN.pak", "en-US.pak"}
KEEP_QM = {"qt_zh_CN.qm", "qtbase_zh_CN.qm", "qt_en.qm"}


def dir_size(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def remove_path(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path, ignore_errors=True)
    elif path.exists():
        try:
            path.unlink()
        except OSError:
            pass


def main(dist_root: Path) -> int:
    root = Path(dist_root) / "CheckinAssistant"
    internal = root / "_internal"
    if not internal.exists():
        print(f"[trim] build directory not found: {internal}")
        return 1
    before = dir_size(root)
    ps = internal / "PySide6"
    resources = ps / "resources"

    # 1) 调试资源 & DevTools 前端
    if resources.exists():
        for pattern in ("*.debug.pak", "*.debug.bin", "qtwebengine_devtools_resources*.pak"):
            for f in resources.glob(pattern):
                remove_path(f)

    # 2) WebEngine 语言包
    locales = ps / "translations" / "qtwebengine_locales"
    if locales.exists():
        for f in locales.glob("*.pak"):
            if f.name not in KEEP_LOCALES:
                remove_path(f)

    # 3) Qt 翻译
    translations = ps / "translations"
    if translations.exists():
        for f in translations.glob("*.qm"):
            if f.name not in KEEP_QM:
                remove_path(f)

    # 4) 未使用的 QML 模块
    qml = ps / "qml"
    for name in REMOVE_QML_MODULES:
        remove_path(qml / name)
    for name in REMOVE_QML_SUBDIRS:
        remove_path(qml / "QtQuick" / name)

    # 5) 未使用的 Qt DLL
    for name in REMOVE_DLLS:
        remove_path(ps / name)
    for pattern in REMOVE_DLL_GLOBS:
        for f in ps.glob(pattern):
            remove_path(f)

    after = dir_size(root)
    print(
        f"[trim] done: {before / 1048576:.1f} MB -> {after / 1048576:.1f} MB "
        f"(saved {(before - after) / 1048576:.1f} MB)"
    )
    return 0


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "dist"
    sys.exit(main(target))
