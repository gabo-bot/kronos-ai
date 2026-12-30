"""Parada de emergência e pausa.

Formas de parar: atalho global Ctrl+Alt+P, botão PARAR sempre visível, levar o
mouse ao canto superior esquerdo, Ctrl+C no terminal ou limite de tempo.
A pausa segura o agente antes da próxima ação, até continuar ou parar.
Funciona em threads próprias, sem depender do modelo. A parada é definitiva:
para continuar é preciso iniciar outra execução.

Aqui fica o que é igual em todo lugar; o atalho e o painel são de cada sistema (sistema/<nome>/vigia.py).
"""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from typing import Callable


class ExecucaoParada(Exception):
    """A execução foi interrompida; nenhuma outra ação pode ocorrer."""


class Parada:
    def __init__(self) -> None:
        self._evento = threading.Event()
        self._livre = threading.Event()  # limpo enquanto pausado
        self._livre.set()
        self._trava = threading.RLock()
        self._inicio = time.monotonic()
        self._parado_s = 0.0             # tempo fora do relógio: pausas e perguntas
        self._desde: float | None = None
        self._suspensoes = 0
        self.pausas = 0                  # quantas vezes foi pausada
        self.motivo = ""
        self.ao_parar: Callable[[str], None] | None = None

    @property
    def acionada(self) -> bool:
        return self._evento.is_set()

    def acionar(self, motivo: str) -> None:
        with self._trava:
            if self._evento.is_set():
                return
            self.motivo = motivo
            self._evento.set()
            self._livre.set()
        if self.ao_parar:
            self.ao_parar(motivo)

    # --- pausa e relógio

    @property
    def pausada(self) -> bool:
        return not self._livre.is_set()

    def pausar(self) -> None:
        with self._trava:
            if self._livre.is_set() and not self._evento.is_set():
                self._livre.clear()
                self.pausas += 1
                self._suspender()

    def continuar(self) -> None:
        with self._trava:
            if not self._livre.is_set():
                self._livre.set()
                self._retomar()

    def _suspender(self) -> None:
        with self._trava:
            self._suspensoes += 1
            if self._suspensoes == 1:
                self._desde = time.monotonic()

    def _retomar(self) -> None:
        with self._trava:
            self._suspensoes -= 1
            if self._suspensoes == 0:
                self._parado_s += time.monotonic() - self._desde
                self._desde = None

    @contextmanager
    def fora_do_relogio(self):
        """O tempo que o usuário leva para responder não conta no limite da tarefa."""
        self._suspender()
        try:
            yield
        finally:
            self._retomar()

    def decorrido(self) -> float:
        """Segundos de trabalho, sem pausas nem perguntas."""
        with self._trava:
            agora = self._desde if self._desde is not None else time.monotonic()
            return agora - self._inicio - self._parado_s

    # --- pontos de verificação

    def conferir(self) -> None:
        """Só lança se houve parada; não espera a pausa terminar."""
        if self._evento.is_set():
            raise ExecucaoParada(f"Execução interrompida: {self.motivo}")

    def verificar(self) -> bool:
        """Antes de cada ação: segura enquanto pausado e lança se houve parada. Devolve True se
        ficou pausada: o que foi conferido na tela antes disso já não vale."""
        pausada = self.pausada
        self._livre.wait()
        self.conferir()
        return pausada

    def esperar(self, segundos: float) -> None:
        """Pausa que termina imediatamente se houver parada."""
        self._evento.wait(segundos)
        self.verificar()
