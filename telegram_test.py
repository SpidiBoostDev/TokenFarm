"""Manual Telegram checks. Previewing a drop does not alter detection state."""
import tkinter as tk
from tkinter import messagebox, ttk


def choose_event():
    window = tk.Tk()
    window.title("TokenFarm · Проверка Telegram")
    window.resizable(False, False)
    panel = ttk.Frame(window, padding=18)
    panel.pack(fill="both", expand=True)
    ttk.Label(panel, text="Какое сообщение отправить?").pack(anchor="w", pady=(0, 10))
    result = None

    def choose(path):
        nonlocal result
        result = path
        window.destroy()

    for label, path in (("Как при выпадении жетона", "/token"), ("Проверка связи", "/test")):
        ttk.Button(panel, text=label, command=lambda p=path: choose(p)).pack(fill="x", pady=3)
    window.bind("<Escape>", lambda event: window.destroy())
    window.mainloop()
    return result


def run_test(notifier, log_path):
    path = choose_event()
    if path is None:
        return
    try:
        if not notifier.send(path):
            raise ValueError("Нет подтверждения доставки.")
    except Exception as error:
        message = f"Нет подтверждения от сервера.\n\n{error}"
        try:
            log_path.write_text(message, encoding="utf-8")
        except OSError:
            pass
        else:
            message += "\n\nПодробности сохранены в Telegram-diagnostic.txt."
        messagebox.showerror("TokenFarm", message)
        return
    messagebox.showinfo("TokenFarm", "Сообщение доставлено в Telegram.")
