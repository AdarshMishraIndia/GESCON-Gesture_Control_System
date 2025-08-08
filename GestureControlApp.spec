# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['Gesture_Detection_ZMQ.py'],
    pathex=[],
    binaries=[('GESCON_Backend.exe', '.')],
    datas=[('Gemini_API.py', '.')],
    hiddenimports=['cv2', 'mediapipe', 'pyzmq', 'pyttsx3', 'speechrecognition', 'google.generativeai', 'pyautogui', 'tkinter', 'json', 'threading', 'time', 'os', 'subprocess', 'signal'],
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
    name='GestureControlApp',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
