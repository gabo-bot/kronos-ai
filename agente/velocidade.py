"""Modos de velocidade. Mudam o ritmo do motor e o esforço do modelo, nunca as permissões nem as confirmações."""
from __future__ import annotations

from dataclasses import dataclass

PRECISO, EQUILIBRADO, TURBO = "preciso", "equilibrado", "turbo"
VELOCIDADES = {PRECISO: "Preciso", EQUILIBRADO: "Equilibrado", TURBO: "Turbo"}


@dataclass(frozen=True)
class Ritmo:
    """Tempos em segundos. As esperas terminam assim que a tela assenta; estes são os limites."""
    quieto: float   # sem mudanças por este tempo, a tela assentou
    reacao: float   # quanto esperar pelo primeiro sinal de mudança
    maximo: float   # teto, se a tela não parar de mudar
    passo: float    # respiro depois de cada clique
    lote: int       # letras enviadas de cada vez; entre os lotes, a janela e a parada são conferidas
    texto: float    # quanto esperar por um texto ou elemento com a tela parada
    ausente: float  # idem, se a última ação já teve efeito e nada indica carregamento: deve estar fora da área visível


RITMOS = {PRECISO: Ritmo(0.5, 2.0, 10, 0.15, 1, 15, 2.5),
          EQUILIBRADO: Ritmo(0.3, 1.5, 8, 0.05, 12, 10, 1.5),
          TURBO: Ritmo(0.2, 1.2, 8, 0.02, 40, 6, 0.9)}
CUIDADO = 2  # ações no ritmo Preciso depois de uma falha ou tela inesperada


def esforco(velocidade: str, configurado: str) -> str:
    return "low" if velocidade == TURBO else configurado
