from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, simpledialog

from .api import CarrotQuestError
from .setup import configure


def main() -> None:
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    value = simpledialog.askstring(
        "Подключение Carrot quest",
        "Вставьте код доступа Web API из Carrot quest.\nПроверю его и сохраню только на этом компьютере.",
        show="•",
        parent=root,
    )
    if value is None:
        root.destroy()
        return
    try:
        configure(value)
    except (CarrotQuestError, RuntimeError, ValueError) as exc:
        messagebox.showerror("Carrot quest", f"Подключение не сохранено: {exc}", parent=root)
    except Exception:
        messagebox.showerror("Carrot quest", "Подключение не сохранено из-за локальной ошибки.", parent=root)
    else:
        messagebox.showinfo("Carrot quest", "Доступ проверен и сохранён локально.", parent=root)
    finally:
        root.destroy()


if __name__ == "__main__":
    main()
