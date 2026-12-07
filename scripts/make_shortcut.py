#!/usr/bin/env python3
"""在桌面创建 LLM Wiki 带图标快捷方式（Windows）。"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DESKTOP = Path(os.environ.get("USERPROFILE", "")) / "Desktop"
PYW = Path(sys.executable).with_name("pythonw.exe")
APP = ROOT / "wiki_app.py"
ICO = ROOT / "wiki.ico"
LNK = DESKTOP / "LLM Wiki.lnk"
BAT = DESKTOP / "LLM Wiki.bat"


def main() -> int:
    import win32com.client
    shell = win32com.client.Dispatch("WScript.Shell")
    shortcut = shell.CreateShortcut(str(LNK))
    shortcut.TargetPath = str(PYW)
    shortcut.Arguments = f'"{APP}"'
    shortcut.WorkingDirectory = str(ROOT)
    shortcut.IconLocation = f"{ICO},0"
    shortcut.Description = "LLM Wiki 本地知识库"
    shortcut.Save()
    if BAT.exists():
        BAT.unlink()
    print(f"已创建：{LNK}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
