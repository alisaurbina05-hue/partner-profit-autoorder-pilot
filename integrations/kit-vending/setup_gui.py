from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from kit_vending import AccessData, save_access_data


class SetupWindow(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Подключение KiT Vending")
        self.resizable(False, False)
        self.geometry("520x330")

        self.company_id = tk.StringVar()
        self.user_login = tk.StringVar()
        self.access_phrase = tk.StringVar()

        frame = ttk.Frame(self, padding=24)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="Подключение KiT Vending", font=("Segoe UI", 16, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8)
        )
        ttk.Label(
            frame,
            text="Введите данные созданного API-пользователя. Они останутся только на этом компьютере.",
            wraplength=455,
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 20))

        ttk.Label(frame, text="CompanyId").grid(row=2, column=0, sticky="w", pady=6)
        ttk.Entry(frame, textvariable=self.company_id, width=35).grid(row=2, column=1, sticky="ew", pady=6)

        ttk.Label(frame, text="Логин API-пользователя").grid(row=3, column=0, sticky="w", pady=6)
        ttk.Entry(frame, textvariable=self.user_login, width=35).grid(row=3, column=1, sticky="ew", pady=6)

        ttk.Label(frame, text="Пароль API-пользователя").grid(row=4, column=0, sticky="w", pady=6)
        ttk.Entry(frame, textvariable=self.access_phrase, show="●", width=35).grid(
            row=4, column=1, sticky="ew", pady=6
        )

        ttk.Button(frame, text="Сохранить безопасно", command=self.save).grid(
            row=5, column=0, columnspan=2, sticky="ew", pady=(22, 8)
        )
        ttk.Label(
            frame,
            text="После сохранения вернитесь в Codex и напишите: готово.",
            foreground="#555555",
        ).grid(row=6, column=0, columnspan=2, sticky="w")

        frame.columnconfigure(1, weight=1)
        self.bind("<Return>", lambda _event: self.save())

    def save(self) -> None:
        try:
            company_id = int(self.company_id.get().strip())
            value = AccessData(
                company_id=company_id,
                user_login=self.user_login.get().strip(),
                access_phrase=self.access_phrase.get(),
            )
            save_access_data(value)
        except ValueError as exc:
            messagebox.showerror("Проверьте данные", str(exc), parent=self)
            return
        except Exception:
            messagebox.showerror(
                "Не удалось сохранить",
                "Windows не смог защитить локальные данные. Сообщите об этом в Codex.",
                parent=self,
            )
            return

        self.access_phrase.set("")
        messagebox.showinfo(
            "Готово",
            "Данные KiT сохранены и защищены Windows. Теперь напишите в Codex: готово.",
            parent=self,
        )
        self.destroy()


if __name__ == "__main__":
    SetupWindow().mainloop()
