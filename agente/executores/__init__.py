"""Onde as ações acontecem. "auto" é este computador, com o sistema detectado sozinho; uma máquina na nuvem
entra como outra opção aqui, com uma classe que cumpra o contrato de base.py."""
from __future__ import annotations

from ..config import Config
from ..permissoes import Permissoes
from .base import Executor, Janela

__all__ = ["Executor", "Janela", "criar_executor"]


def criar_executor(config: Config, permissoes: Permissoes) -> Executor:
    if config.executor in ("auto", "windows"):  # "windows": como gravado por versões anteriores
        from ..sistema import executor

        return executor.ExecutorLocal(config, permissoes)
    raise ValueError(f"Executor desconhecido: {config.executor}")
