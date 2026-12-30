from __future__ import annotations

from ..config import Config
from .base import Cerebro, ResultadoTarefa

__all__ = ["Cerebro", "ResultadoTarefa", "criar_cerebro"]


def criar_cerebro(config: Config) -> Cerebro:
    """Para outro fornecedor: crie uma classe Cerebro e acrescente-a aqui."""
    if config.cerebro == "claude":
        from .claude_sdk import CerebroClaude

        return CerebroClaude(config)
    raise ValueError(f"Cérebro desconhecido: {config.cerebro}")
