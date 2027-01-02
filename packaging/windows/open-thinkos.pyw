"""What the ThinkOS icons of Setup run: pythonw.exe open-thinkos.pyw <the ThinkOS folder>

Setup leaves a ThinkOS folder that exists as it is, and a folder can also go back to an older version. So this looks at each
click: server/open_app.py when the folder has it, otherwise ThinkOS.bat, which every version has.
"""
import os
import runpy
import sys
from pathlib import Path


def main(arguments) -> int:
    try:
        return open_folder(arguments)
    except Exception as exc:  # noqa: BLE001 - pythonw has no console, so nobody would ever see it
        tell("ThinkOS chưa mở được, có thể vì lần cập nhật trước chưa xong. Mở ThinkOS.bat trong thư mục ThinkOS rồi bấm Cập "
             "nhật lại.\n\nThinkOS could not be opened, perhaps because the last update did not finish. Open ThinkOS.bat in the "
             f"ThinkOS folder and press Update again.\n\n{type(exc).__name__}: {exc}")
        return 1


def open_folder(arguments) -> int:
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
        return 1
    return 0


def tell(text: str) -> None:
    import ctypes
    information, in_front = 0x40, 0x10000
    ctypes.windll.user32.MessageBoxW(None, text, "ThinkOS", information | in_front)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
