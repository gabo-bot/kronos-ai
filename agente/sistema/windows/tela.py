"""Captura da tela e percepção de mudanças."""
from __future__ import annotations

import ctypes

from PIL import Image, ImageGrab

from .api import g32, u32

_MINI = (480, 270)


class Captura:
    def tamanho(self) -> tuple[int, int]:
        return u32.GetSystemMetrics(0), u32.GetSystemMetrics(1)

    def capturar(self) -> Image.Image:
        return ImageGrab.grab()  # somente o monitor principal

    def bloqueado(self) -> bool:
        area = u32.OpenInputDesktop(0, False, 0x0100)
        if not area:  # área segura, da tela de senha
            return True
        u32.CloseDesktop(area)
        j = self.janela_ativa()
        return j is not None and j.processo in ("lockapp.exe", "logonui.exe")

    @staticmethod
    def _copiar(caixa: tuple[int, int, int, int], tamanho: tuple[int, int]) -> Image.Image | None:
        """Região da tela (x, y, largura, altura) já no tamanho pedido."""
        tela = u32.GetDC(None)
        memoria = g32.CreateCompatibleDC(tela)
        mapa = g32.CreateCompatibleBitmap(tela, *tamanho)
        antigo = g32.SelectObject(memoria, mapa)
        try:
            g32.SetStretchBltMode(memoria, 4)  # média dos pontos: um texto que muda não passa despercebido
            if not g32.StretchBlt(memoria, 0, 0, *tamanho, tela, *caixa, 0x00CC0020):
                return None
            cabecalho = (ctypes.c_int32 * 10)(40, tamanho[0], -tamanho[1], 1 | 32 << 16)
            dados = ctypes.create_string_buffer(tamanho[0] * tamanho[1] * 4)
            g32.SelectObject(memoria, antigo)
            if not g32.GetDIBits(memoria, mapa, 0, tamanho[1], dados, cabecalho, 0):
                return None
        finally:
            g32.SelectObject(memoria, antigo)
            g32.DeleteObject(mapa)
            g32.DeleteDC(memoria)
            u32.ReleaseDC(None, tela)
        return Image.frombuffer("RGB", tamanho, dados, "raw", "BGRX", 0, 1)

    def capturar_parte(self, caixa: tuple[int, int, int, int]) -> Image.Image:
        x, y, x2, y2 = caixa
        return self._copiar((x, y, x2 - x, y2 - y), (x2 - x, y2 - y)) or ImageGrab.grab(caixa)

    def miniatura(self) -> Image.Image | None:
        imagem = self._copiar((0, 0, *self.tamanho()), _MINI)
        return imagem and imagem.convert("L")
