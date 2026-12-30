"""Teclado."""
from __future__ import annotations

import re
import time
from typing import Callable

from .entrada import enviar, tecla, unicode

TECLAS = {
    "ctrl": 0x11, "alt": 0x12, "shift": 0x10, "enter": 0x0D, "tab": 0x09, "esc": 0x1B,
    "espaco": 0x20, "backspace": 0x08, "delete": 0x2E, "insert": 0x2D, "home": 0x24,
    "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "cima": 0x26, "baixo": 0x28,
    "esquerda": 0x25, "direita": 0x27, "+": 0xBB, "-": 0xBD,
    **{f"f{n}": 0x6F + n for n in range(1, 13)},
    **{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"},
}


class Teclado:
    def digitar(self, texto: str, continuar: Callable[[], None], pausa: float = 0.01, lote: int = 1) -> None:
        # Enter e Tab vão sozinhos: podem trocar o campo ou a janela, e isso é conferido antes de seguir.
        for parte in re.findall(rf"[\n\t]|[^\n\t]{{1,{max(1, lote)}}}", texto.replace("\r\n", "\n")):
            continuar()
            if parte in "\n\t":
                vk = 0x0D if parte == "\n" else 0x09
                enviar(tecla(vk), tecla(vk, True))
            else:
                b = parte.encode("utf-16-le")
                unidades = [int.from_bytes(b[i:i + 2], "little") for i in range(0, len(b), 2)]
                enviar(*[unicode(u, solta) for u in unidades for solta in (False, True)])
            time.sleep(pausa)

    def pressionar(self, teclas: list[str]) -> None:
        vks = [TECLAS[t] for t in teclas]
        enviar(*[tecla(v) for v in vks], *[tecla(v, True) for v in reversed(vks)])
