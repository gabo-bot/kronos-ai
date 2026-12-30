"""Configuração lida uma única vez, no início (o agente não a altera em execução)."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, fields
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ARQUIVO = RAIZ / "config.json"
PASTA_EXECUCOES = RAIZ / "execucoes"
PERFIL_NAVEGADOR = RAIZ / "perfil_navegador"


@dataclass
class Config:
    cerebro: str
    modelo: str
    esforco: str
    permitir_api_paga: bool
    executor: str
    largura_max_captura: int
    pausa_apos_acao: float
    max_elementos: int
    salvar_capturas: bool
    titulos_bloqueados: list[str]
    autorizacoes_previas: list[str]
    palavras_sensiveis: list[str]
    palavras_criticas: list[str]   # perguntadas todas as vezes


def carregar(caminho: Path = ARQUIVO) -> Config:
    dados = json.loads(caminho.read_text(encoding="utf-8-sig"))
    esperados = {f.name for f in fields(Config)}
    if set(dados) != esperados:
        raise ValueError(
            f"config.json inválido. Faltam: {sorted(esperados - set(dados))}; "
            f"desconhecidos: {sorted(set(dados) - esperados)}"
        )
    return Config(**dados)


def salvar_modelo(modelo: str, caminho: Path = ARQUIVO) -> None:
    """Troca só o valor de "modelo", preservando a formatação do arquivo."""
    texto = caminho.read_text(encoding="utf-8-sig")
    novo, n = re.subn(r'("modelo"\s*:\s*)"[^"]*"', lambda m: m[1] + json.dumps(modelo), texto, count=1)
    if n != 1:
        raise ValueError("Campo modelo não encontrado no config.json.")
    caminho.write_text(novo, encoding="utf-8")
