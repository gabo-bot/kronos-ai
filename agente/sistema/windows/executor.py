"""Controle deste PC: junta as partes que cumprem o contrato de executores/base.py."""
from __future__ import annotations

import threading
import time
from typing import Callable

from ...config import Config
from ...executores.base import Executor
from ...permissoes import Permissoes
from .api import u32
from .aplicativos import Aplicativos
from .area import Area
from .elementos import ROTULO, Elementos
from .entrada import enviar, mouse, tecla
from .janelas import Janelas
from .mouse import Mouse
from .ocr import LeitorDeTexto, Trecho
from .teclado import Teclado
from .tela import Captura
from .uia import Arvore


class ExecutorLocal(Captura, Mouse, Teclado, Janelas, Aplicativos, Elementos, Area, Executor):
    def __init__(self, config: Config, permissoes: Permissoes):
        self._permissoes = permissoes
        self._arvore = Arvore()
        self._perfis: dict[tuple[int, int], tuple[str, float]] = {}
        self._rotulos: dict[tuple[int, int], tuple[str, float]] = {}
        self._leitor: LeitorDeTexto | None = LeitorDeTexto()
        self._trechos: dict[int, Trecho] = {}  # rótulos da última leitura da imagem, em pixels da tela
        self._proximo_rotulo = ROTULO
        self._topos: dict[tuple, int] = {}

    def soltar_tudo(self) -> None:
        # Só solta o que estiver de fato pressionado, para não gerar cliques falsos.
        for vk in (0x10, 0x11, 0x12):
            if u32.GetAsyncKeyState(vk) & 0x8000:
                enviar(tecla(vk, True))
        for vk, flag in ((0x01, 0x4), (0x02, 0x10), (0x04, 0x40)):
            if u32.GetAsyncKeyState(vk) & 0x8000:
                enviar(mouse(flag))

    def perguntar(self, texto: str, continuar: Callable[[], None]) -> bool:
        # Sim/Não, alerta, padrão "Não", sempre à frente.
        estilo, titulo = 0x4 | 0x30 | 0x100 | 0x40000 | 0x10000, "Agente pede autorização"
        resposta: list[int] = []
        t = threading.Thread(daemon=True, target=lambda: resposta.append(
            u32.MessageBoxW(None, texto, titulo, estilo)))
        t.start()
        fim = time.monotonic() + 180
        while t.is_alive():
            t.join(0.1)
            try:
                continuar()
                if time.monotonic() > fim:  # ninguém respondeu: equivale a "Não"
                    u32.PostMessageW(u32.FindWindowW("#32770", titulo), 0x111, 7, 0)
            except BaseException:
                # Parada: fecha a caixa respondendo "Não".
                u32.PostMessageW(u32.FindWindowW("#32770", titulo), 0x111, 7, 0)
                raise
        return resposta == [6]
