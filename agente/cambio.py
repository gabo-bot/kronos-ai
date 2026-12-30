"""Conversão entre real e dólar, com cotação oficial consultada por HTTP, sem navegador, chave ou custo.

Banco Central do Brasil (PTAX, venda) e, se ele não responder, Banco Central Europeu. Nunca usa uma cotação de memória:
sem resposta, vale a última consultada, com aviso, por até um dia; depois disso, é erro.
"""
from __future__ import annotations

import json
import threading
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Callable, Iterable

from .config import RAIZ

ARQUIVO = RAIZ / "cambio.json"
VALIDADE = timedelta(minutes=30)     # depois disso, consulta de novo
SEM_RESPOSTA = timedelta(hours=24)   # até quando a última serve se as fontes não responderem
ANTIGA = timedelta(days=7)           # fim de semana e feriados não têm cotação nova; mais que isso é defeito da fonte
SIMBOLOS = {"BRL": "R$", "USD": "US$"}
_PTAX = "https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/CotacaoDolarPeriodo(dataInicial=@i,dataFinalCotacao=@f)"
_BCE = "https://api.frankfurter.dev/v1/latest?base=USD&symbols=BRL"


class SemCotacao(Exception):
    pass


@dataclass(frozen=True)
class Cotacao:
    valor: str      # reais por dólar, como a fonte informou
    fonte: str
    data: str       # da cotação, já por extenso
    consultada: str  # ISO, hora deste computador


def _baixar(url: str) -> dict:
    pedido = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(pedido, timeout=6) as r:
        return json.loads(r.read(100_000), parse_float=str, parse_int=str)


def _conferir(valor: str, dia: datetime, agora: datetime) -> str:
    numero = Decimal(valor)
    if not numero.is_finite() or not 0 < numero < 1000 or not -timedelta(days=1) <= agora - dia <= ANTIGA:
        raise ValueError(f"cotação fora do esperado: {valor} de {dia}")
    return valor


def _banco_central(baixar: Callable, agora: datetime) -> Cotacao:
    def dia(d: datetime) -> str:
        return f"'{d:%m-%d-%Y}'"
    filtro = {"@i": dia(agora - timedelta(days=10)), "@f": dia(agora + timedelta(days=1)), "$top": "1",
              "$orderby": "dataHoraCotacao desc", "$format": "json"}
    consulta = urllib.parse.urlencode(filtro, safe="@$'", quote_via=urllib.parse.quote)
    item = baixar(f"{_PTAX}?{consulta}")["value"][0]
    quando = datetime.fromisoformat(item["dataHoraCotacao"][:19])
    return Cotacao(_conferir(item["cotacaoVenda"], quando, agora), "Banco Central do Brasil, PTAX de venda",
                   f"{quando:%d/%m/%Y às %H:%M} (horário de Brasília)", agora.isoformat(timespec="seconds"))


def _banco_europeu(baixar: Callable, agora: datetime) -> Cotacao:
    r = baixar(_BCE)
    quando = datetime.fromisoformat(r["date"])
    return Cotacao(_conferir(r["rates"]["BRL"], quando, agora), "Banco Central Europeu, via Frankfurter",
                   f"{quando:%d/%m/%Y} (referência do dia; a fonte não informa o horário)", agora.isoformat(timespec="seconds"))


def numero(valor: Decimal, casas: int = 2) -> str:
    return f"{valor:,.{casas}f}".translate(str.maketrans(",.", ".,"))


class Cambio:
    def __init__(self, arquivo: Path = ARQUIVO, baixar: Callable[[str], dict] = _baixar,
                 agora: Callable[[], datetime] = datetime.now) -> None:
        self._arquivo, self._baixar, self._agora = arquivo, baixar, agora
        self._trava = threading.Lock()

    def _guardada(self) -> tuple[Cotacao, timedelta] | None:
        try:
            c = Cotacao(**json.loads(self._arquivo.read_text("utf-8")))
            idade = self._agora() - datetime.fromisoformat(c.consultada)
            if Decimal(c.valor) > 0 and idade >= timedelta(0):
                return c, idade
        except (OSError, ValueError, TypeError, InvalidOperation):
            pass
        return None

    def cotacao(self) -> tuple[Cotacao, str]:
        """(cotação, aviso ou "")"""
        with self._trava:
            guardada = self._guardada()
            if guardada and guardada[1] < VALIDADE:
                return guardada[0], ""
            for fonte in (_banco_central, _banco_europeu):
                try:
                    nova = fonte(self._baixar, self._agora())
                except (OSError, ValueError, KeyError, IndexError, TypeError, InvalidOperation):
                    continue
                try:
                    self._arquivo.write_text(json.dumps(asdict(nova), ensure_ascii=False, indent=2), "utf-8")
                except OSError:
                    pass  # sem guardar, a próxima consulta de novo
                return nova, ""
            if guardada and guardada[1] < SEM_RESPOSTA:
                return guardada[0], "ATENÇÃO: as fontes não responderam agora; esta é a última cotação consultada."
            raise SemCotacao("as fontes de cotação não responderam e não há cotação recente guardada. Não estime o valor: "
                             "diga ao usuário que a conversão ficou pendente ou peça a cotação a ele")

    def converter(self, valores: Iterable[float | str], de: str) -> str:
        c, aviso = self.cotacao()
        taxa, para = Decimal(c.valor), "USD" if de == "BRL" else "BRL"
        linhas = []
        for v in valores:
            origem = Decimal(str(v))
            destino = (origem / taxa if de == "BRL" else origem * taxa).quantize(Decimal("0.01"), ROUND_HALF_UP)
            casas = max(2, -origem.as_tuple().exponent)
            linhas.append(f"{SIMBOLOS[de]} {numero(origem, casas)} = {SIMBOLOS[para]} {numero(destino)}")
        consultada = datetime.fromisoformat(c.consultada)
        return "\n".join([*linhas, f"Cotação: US$ 1 = R$ {numero(taxa, max(4, -taxa.normalize().as_tuple().exponent))}. Fonte: {c.fonte}. "
                          f"Data da cotação: {c.data}. Consultada em {consultada:%d/%m/%Y às %H:%M}.", *([aviso] if aviso else [])])
