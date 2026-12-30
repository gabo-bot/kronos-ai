"""Parada de emergência no Windows: atalho global, canto da tela e painel flutuante."""
from __future__ import annotations

import ctypes
import gc
import queue
import threading
from ctypes import wintypes
from typing import Callable

from ...parada import Parada


class Vigia:
    """Escuta o atalho e o canto da tela e mostra o painel com andamento, PAUSAR e PARAR."""

    CANTO = 3  # pixels

    def __init__(self, parada: Parada, prazo: Callable[[], float], andamento: Callable[[], str]):
        """prazo: segundos de trabalho em que a execução é cortada mesmo sem resposta."""
        self.parada, self.prazo, self.andamento = parada, prazo, andamento
        self._fim = threading.Event()
        self._pronto = threading.Event()
        self._desviar = threading.Event()
        self._atalho_ok = False
        self._textos: queue.SimpleQueue[str] = queue.SimpleQueue()
        self._threads = [
            threading.Thread(target=self._vigiar, daemon=True),
            threading.Thread(target=self._painel, daemon=True),
        ]

    def iniciar(self) -> None:
        for t in self._threads:
            t.start()
        self._pronto.wait(5)
        if not self._atalho_ok:
            self.encerrar()
            raise RuntimeError(
                "Não foi possível registrar Ctrl+Alt+P (outro programa ou outra execução "
                "usa o atalho?). Por segurança, o agente não inicia sem ele."
            )

    def encerrar(self) -> None:
        self._fim.set()
        for t in self._threads:
            t.join(2)

    def desviar(self) -> None:
        """Leva o painel para o outro lado da tela, se estiver sobre o alvo do agente."""
        self._desviar.set()

    def mostrar(self, texto: str) -> None:
        self._textos.put(texto)

    def _vigiar(self) -> None:
        u = ctypes.WinDLL("user32", use_last_error=True)
        MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x1, 0x2, 0x4000
        WM_HOTKEY, PM_REMOVE = 0x0312, 1
        self._atalho_ok = bool(
            u.RegisterHotKey(None, 1, MOD_ALT | MOD_CONTROL | MOD_NOREPEAT, ord("P")))
        self._pronto.set()
        if not self._atalho_ok:
            return
        msg, ponto = wintypes.MSG(), wintypes.POINT()
        saiu_do_canto = False
        try:
            while not self._fim.wait(0.03):
                while u.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE):
                    if msg.message == WM_HOTKEY:
                        self.parada.acionar("atalho Ctrl+Alt+P")
                if u.GetCursorPos(ctypes.byref(ponto)):
                    no_canto = 0 <= ponto.x <= self.CANTO and 0 <= ponto.y <= self.CANTO
                    if not no_canto:
                        saiu_do_canto = True
                    elif saiu_do_canto:
                        self.parada.acionar("mouse no canto superior esquerdo")
                if self.parada.decorrido() > self.prazo():
                    self.parada.acionar("limite de tempo atingido")
        finally:
            u.UnregisterHotKey(None, 1)

    def _painel(self) -> None:
        # O Tk exige que seus objetos sejam liberados na thread que os criou: a coleta automática
        # fica suspensa do fechamento (ver atualizar) até a coleta feita aqui.
        try:
            self._mostrar_painel()
        finally:
            gc.collect()
            gc.enable()

    def _mostrar_painel(self) -> None:
        import tkinter as tk

        raiz = tk.Tk()
        raiz.title("Agente")
        raiz.overrideredirect(True)
        raiz.attributes("-topmost", True)
        raiz.configure(bg="#222")
        fonte = ("Segoe UI", 10, "bold")
        andamento = tk.Label(raiz, bg="#222", fg="white", font=("Segoe UI", 9), width=46, anchor="w")
        andamento.pack(fill="x", padx=8, pady=(6, 2))
        botoes = tk.Frame(raiz, bg="#222")
        botoes.pack(fill="x", padx=6)

        def alternar() -> None:
            (self.parada.continuar if self.parada.pausada else self.parada.pausar)()

        pausa = tk.Button(botoes, text="PAUSAR", bg="#555", fg="white", activebackground="#333",
                          activeforeground="white", font=fonte, relief="flat", width=12, command=alternar)
        pausa.pack(side="left", padx=2, pady=2)
        tk.Button(botoes, text="PARAR  (Ctrl+Alt+P)", bg="#c62828", fg="white",
                  activebackground="#8e0000", activeforeground="white", font=fonte, relief="flat",
                  command=lambda: self.parada.acionar("botão PARAR"),
                  ).pack(side="left", fill="x", expand=True, padx=2, pady=2)
        rotulo = tk.Label(raiz, text="Agente em execução", bg="#222", fg="#bbb",
                          font=("Segoe UI", 8), anchor="w")
        rotulo.pack(fill="x", padx=8, pady=(0, 5))
        raiz.update_idletasks()
        lados = [raiz.winfo_screenwidth() - raiz.winfo_reqwidth() - 12, 12]
        y = raiz.winfo_screenheight() - raiz.winfo_reqheight() - 90
        raiz.geometry(f"+{lados[0]}+{y}")
        raiz.update()

        # Não rouba o foco (WS_EX_NOACTIVATE) e não aparece nas capturas do agente.
        u = ctypes.WinDLL("user32")
        u.GetAncestor.restype = wintypes.HWND
        u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        u.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
        u.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        u.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
        hwnd = u.GetAncestor(raiz.winfo_id(), 2)
        u.SetWindowLongW(hwnd, -20, u.GetWindowLongW(hwnd, -20) | 0x08000000)
        u.SetWindowDisplayAffinity(hwnd, 0x11)

        def atualizar() -> None:
            if self._fim.is_set():
                gc.disable()
                raiz.destroy()
                return
            if self._desviar.is_set():
                self._desviar.clear()
                lados.reverse()
                raiz.geometry(f"+{lados[0]}+{y}")
            while not self._textos.empty():
                rotulo.config(text=self._textos.get().replace("\n", " ")[:60])
            andamento.config(text=self.andamento()[:60])
            pausa.config(text="CONTINUAR" if self.parada.pausada else "PAUSAR",
                         bg="#2e7d32" if self.parada.pausada else "#555")
            raiz.after(100, atualizar)

        atualizar()
        raiz.mainloop()
