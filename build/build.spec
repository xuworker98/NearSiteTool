# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller onefile 打包配置：只保留必需 Qt 模块与运行时 DLL。

第八轮：按 TOC 实测做定向裁剪（opengl32sw / numpy BLAS / QtQuick-Qml-Pdf 全家桶 /
lxml / OpenSSL / Qt 翻译 / 非必需插件），裁剪清单即下方 _DROP，改动须复跑体积与启动验收。
第十一轮甲（用户「确认按甲」）：撤回原生 TAB 二进制支持与 GDAL 运行库，回到压缩单文件；
图层解析全部标准库零依赖（struct/zipfile/xml.etree/json/csv）。
  * 删除 pyogrio / GDAL DLL / gdal_data / proj_data 收集逻辑与 pyogrio*、uuid 隐式导入；
  * 删除第十轮的 onedir COLLECT 分支与 --diagnose-layer 质检钩子依赖；
  * 体积目标回到第九轮基线 38.60 MB 量级；代价＝启动 10~12 s，不再承诺 5 s。
"""
import os

_SPEC_DIR = os.path.dirname(os.path.abspath(SPEC))
_ROOT = os.path.abspath(os.path.join(_SPEC_DIR, ".."))
ICON_PATH = os.path.join(_ROOT, "assets", "通信民工logo.ico")

EXCLUDES = [
    "tkinter", "unittest", "test", "email", "http", "xml.dom", "sqlite3",
    "matplotlib", "scipy", "pandas", "PIL", "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore", "PySide6.Qt3DRender",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtCharts",
    "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtDataVisualization",
    "PySide6.QtNetwork", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtBluetooth",
    "PySide6.QtNfc", "PySide6.QtPositioning", "PySide6.QtSensors", "PySide6.QtSerialPort",
    "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets",
    "PySide6.QtDesigner", "PySide6.QtHelp", "PySide6.QtUiTools", "PySide6.QtSvg",
    "PySide6.QtSvgWidgets", "PySide6.QtVirtualKeyboard", "PySide6.QtWebChannel",
    # numpy.linalg / fft / random 不可排除：numpy 自身启动链（matrixlib.defmatrix 等）顶层依赖。
    "lxml", "ssl", "_ssl",
    # 图层生态全家桶一律排除，确保冻结包不出现 GDAL/pyogrio 系依赖。
    "pyogrio", "osgeo", "pyproj", "shapely", "geopandas", "fiona", "pyarrow",
]

# 只保留 QtWidgets 2D 界面 + 纯算术内核需要的二进制/数据。
# 依据 build/build/PKG-00.toc 实测：opengl32sw 20.64 MB、numpy BLAS 20.40 MB、
# QtQuick/Qml/Pdf/OpenGL 约 20 MB、lxml 约 6 MB、Qt translations 约 8 MB（均为未压缩尺寸）。
_DROP = (
    # libscipy_openblas64_ 不可裁：numpy 2.x 的 _multiarray_umath.pyd 在 PE 导入表里硬依赖它，
    # 删掉会让 numpy 报「should not try to import numpy from its source directory」而无法启动。
    # libcrypto-3-x64.dll 不可裁：_hashlib.pyd 静态依赖它。
    "opengl32sw.dll", "libssl-3-x64.dll",
    "qt6quick", "qt6qml", "qt6pdf", "qt6opengl", "qt6virtualkeyboard", "qt6network",
    "qt6sql", "qt6svg", "qt6designer", "qt6help", "qt6uitools", "qt6multimedia",
    "qt63d", "qt6charts", "qt6datavisualization", "qt6webchannel",
    "plugins/platforms/qdirect2d", "plugins/platforms/qminimal",
    "plugins/platforms/qoffscreen", "translations/",
    "lxml/", "qtquick", "qml/",
    "plugins/imageformats/qjpeg",
    "plugins/imageformats/qtiff", "plugins/imageformats/qwebp", "plugins/imageformats/qgif",
    "plugins/imageformats/qicns", "plugins/imageformats/qjp2", "plugins/imageformats/qsvg",
    "plugins/imageformats/qtga", "plugins/imageformats/qwbmp",
    "plugins/styles/", "plugins/virtualkeyboard/", "plugins/sqldrivers/",
    # 这些可选插件会引用已裁剪的 Qt6Network/Pdf/Svg/VirtualKeyboard，本身也不会被加载
    "plugins/generic/", "plugins/imageformats/qpdf", "plugins/iconengines/",
    "plugins/platforminputcontexts/",
)


def _keep(entry):
    dest = str(entry[0]).replace("\\", "/").lower()
    return not any(tag in dest for tag in _DROP)

a = Analysis(
    [os.path.join(_ROOT, "app", "main.py")],
    pathex=[_ROOT],
    binaries=[],
    datas=[],
    hiddenimports=["numpy", "openpyxl"],
    hookspath=[],
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
)

# 定向裁剪：Analysis 收集完毕后过滤 binaries/datas，再交给 PYZ/EXE。
# 只留 platforms/qwindows 与 imageformats/qico,qpng；translations/styles 全量不入包。
_nb, _nd = len(a.binaries), len(a.datas)
a.binaries = [e for e in a.binaries if _keep(e)]
a.datas = [e for e in a.datas if _keep(e)]
print("[体积裁剪] binaries %d -> %d, datas %d -> %d" %
      (_nb, len(a.binaries), _nd, len(a.datas)))
pyz = PYZ(a.pure, a.zipped_data, cipher=None)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="NearSiteToolV2",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,          # 冲体积时再置 True，须回归稳定性
    upx_exclude=["qwindows.dll", "python3.dll"],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=ICON_PATH,
)
