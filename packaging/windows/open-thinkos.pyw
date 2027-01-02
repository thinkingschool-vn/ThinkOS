"""What the ThinkOS icons of Setup run: pythonw.exe open-thinkos.pyw <the ThinkOS folder>

Setup leaves a ThinkOS folder that exists as it is, and a folder can also go back to an older version. So this looks at each
click: server/open_app.py when the folder has it, otherwise ThinkOS.bat, which every version has.
"""
import os
import runpy
import sys
from pathlib import Path


def main(arguments) -> None:
    folder = Path(arguments[0])
    launcher, older = folder / "server" / "open_app.py", folder / "ThinkOS.bat"
    if launcher.is_file():
        sys.path.insert(0, str(launcher.parent))
        runpy.run_path(str(launcher), run_name="__main__")
    elif older.is_file():
        os.startfile(older)
    else:
        tell(f"Không thấy ThinkOS trong thư mục này. Chạy lại ThinkOS-Setup.exe.\n"
             f"ThinkOS is not in this folder. Run ThinkOS-Setup.exe again.\n\n{folder}")


def tell(text: str) -> None:
    import ctypes
    information, in_front = 0x40, 0x10000
    ctypes.windll.user32.MessageBoxW(None, text, "ThinkOS", information | in_front)


if __name__ == "__main__":
    main(sys.argv[1:])
