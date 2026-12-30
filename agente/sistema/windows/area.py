"""Área de transferência, só texto."""
from __future__ import annotations

import ctypes
import time

from .api import k32, u32


class Area:
    @staticmethod
    def _abrir_area() -> None:
        for _ in range(10):
            if u32.OpenClipboard(None):
                return
            time.sleep(0.05)
        raise OSError("A área de transferência está em uso por outro programa.")

    def ler_area(self) -> str | None:
        self._abrir_area()
        try:
            h = u32.GetClipboardData(13)  # CF_UNICODETEXT
            p = k32.GlobalLock(h) if h else None
            if not p:
                return None
            try:
                return ctypes.wstring_at(p)
            finally:
                k32.GlobalUnlock(h)
        finally:
            u32.CloseClipboard()

    def escrever_area(self, texto: str) -> None:
        dados = (texto.replace("\r\n", "\n").replace("\n", "\r\n") + "\0").encode("utf-16-le")
        h = k32.GlobalAlloc(0x2, len(dados))
        ctypes.memmove(k32.GlobalLock(h), dados, len(dados))
        k32.GlobalUnlock(h)
        self._abrir_area()
        try:
            u32.EmptyClipboard()
            if not u32.SetClipboardData(13, h):
                raise OSError("O Windows recusou a escrita na área de transferência.")
        finally:
            u32.CloseClipboard()

    def versao_area(self) -> int:
        return u32.GetClipboardSequenceNumber()
