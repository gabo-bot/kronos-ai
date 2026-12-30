"""Mouse."""
from __future__ import annotations

import time

from .api import u32
from .entrada import enviar, mouse

_BOTOES = {"esquerdo": (0x2, 0x4), "direito": (0x8, 0x10), "meio": (0x20, 0x40)}


class Mouse:
    def mover(self, x: int, y: int) -> None:
        if not u32.SetCursorPos(x, y):
            raise OSError("O Windows recusou mover o mouse.")

    def clicar(self, x: int, y: int, botao: str, vezes: int) -> None:
        apertar, soltar = _BOTOES[botao]
        self.mover(x, y)
        time.sleep(0.02)
        for i in range(vezes):
            if i:
                time.sleep(0.05)
            enviar(mouse(apertar), mouse(soltar))

    def rolar(self, x: int, y: int, direcao: str, passos: int) -> None:
        self.mover(x, y)
        time.sleep(0.05)
        for _ in range(passos):
            enviar(mouse(0x800, 120 if direcao == "cima" else -120))
            time.sleep(0.03)
