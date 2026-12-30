"""O que o usuário autorizou. Permanentes em permissoes.json; temporárias só na conversa.

Só a interface e as respostas do usuário às perguntas alteram estes dados: o modelo não
tem ferramenta para isso, e a pasta do projeto é proibida para ele (ver politica.py).
"""
from __future__ import annotations

import copy
import json
import os
import threading
import time
from pathlib import Path

from . import sistema
from .config import RAIZ
from .sistema import regras

ARQUIVO = RAIZ / "permissoes.json"
PERMITIDO, BLOQUEADO = "permitido", "bloqueado"

PADRAO = {
    # processo -> nome. Um navegador aqui significa o navegador PESSOAL do usuário.
    "aplicativos": regras.APLICATIVOS_PADRAO,
    # identificador do programa no sistema -> nome: os que o agente pode abrir
    "atalhos": regras.ATALHOS_PADRAO,
    "sites": {"facebook.com": BLOQUEADO, "fb.com": BLOQUEADO, "meta.com": BLOQUEADO,
              "instagram.com": BLOQUEADO},
    "pastas": {str(RAIZ / "arquivos"): "Arquivos do agente"},
    # Uma janela só, sem liberar o programa todo: "programa|perfil" -> nome. As que valem só na
    # conversa são "programa|PID:HWND".
    "janelas": {},
    "botoes": {},          # "enviar @ outlook.exe" -> descrição
    "limites": {"acoes": 400, "minutos": 30},
    # Capturas que o agente tira da tela: "nao" (não guarda), "problemas" (só de tarefas que falharam ou
    # foram interrompidas) ou "todas"; as guardadas vão embora após dias_capturas (1, 7 ou 30).
    "limpeza": {"capturas": "problemas", "dias_capturas": 7, "dias_registros": 30, "max_mb": 200},
    "meta": {"contas": {}, "dominios": {}, "orcamento_campanha": 50.0, "orcamento_dia": 100.0,
             "bid_maximo": 20.0},
}
# Valem só no sistema em que foram dadas: em outro, o mesmo nome pode ser outro programa.
DO_SISTEMA = ("aplicativos", "atalhos", "pastas", "janelas", "botoes")
_PROJETO = "<projeto>"  # no arquivo, o lugar desta pasta: ela pode mudar de computador
LISTAS = ("aplicativos", "atalhos", "sites", "pastas", "janelas", "botoes")
FAIXAS = {("limites", "acoes"): (10, 5000), ("limites", "minutos"): (1, 720),
          ("limpeza", "dias_registros"): (1, 3650),
          ("limpeza", "max_mb"): (10, 20000), ("meta", "orcamento_campanha"): (0, 1000000),
          ("meta", "orcamento_dia"): (0, 1000000), ("meta", "bid_maximo"): (0, 1000000)}
CAPTURAS = ("nao", "problemas", "todas")
PRAZOS_CAPTURAS = (1, 7, 30)
ESCOLHAS = {("limpeza", "capturas"): CAPTURAS, ("limpeza", "dias_capturas"): PRAZOS_CAPTURAS}


def _ajustar_limpeza(regras: dict) -> dict:
    """Versões anteriores aceitavam qualquer número de dias e não tinham o modo das capturas."""
    regras = {k: v for k, v in regras.items() if k in PADRAO["limpeza"]}
    if regras["capturas"] not in CAPTURAS:
        regras["capturas"] = PADRAO["limpeza"]["capturas"]
    dias = regras["dias_capturas"]
    if dias not in PRAZOS_CAPTURAS:
        regras["dias_capturas"] = next((p for p in PRAZOS_CAPTURAS if isinstance(dias, (int, float)) and dias <= p),
                                       PRAZOS_CAPTURAS[-1])
    return regras


def gravar_json(caminho: Path, dados) -> None:
    """Grava por inteiro ou não grava: uma queda no meio não corrompe o arquivo. O Windows recusa a
    troca enquanto alguém lê o arquivo (a lista de conversas, um antivírus); nesse caso, insiste."""
    provisorio = caminho.with_suffix(".tmp")
    provisorio.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    for tentativa in range(40):
        try:
            return os.replace(provisorio, caminho)
        except PermissionError:
            if tentativa == 39:
                raise
            time.sleep(0.05)


def _para_o_projeto(caminho: str) -> str:
    p = Path(caminho)
    return f"{_PROJETO}/{p.relative_to(RAIZ).as_posix()}" if RAIZ in p.parents else caminho


def _do_projeto(caminho: str) -> str:
    return str(RAIZ / caminho.removeprefix(_PROJETO + "/")) if caminho.startswith(_PROJETO + "/") else caminho


def normalizar_site(texto: str) -> str:
    """'https://www.Exemplo.com/x' -> 'exemplo.com'"""
    host = texto.strip().lower().split("://")[-1].split("/")[0].split("?")[0].split("@")[-1]
    host = host.split(":")[0].strip(".").removeprefix("www.")
    if "." not in host and host != "localhost" or " " in host:
        raise ValueError(f"Endereço de site inválido: {texto}")
    return host


class Permissoes:
    def __init__(self, arquivo: Path | None = ARQUIVO):
        self._arquivo = arquivo
        self._trava = threading.RLock()
        self._dados = copy.deepcopy(PADRAO)
        self._conversa: dict[str, dict] = {t: {} for t in LISTAS}
        if arquivo and arquivo.exists():
            try:
                lido = json.loads(arquivo.read_text(encoding="utf-8"))
                outro = lido.get("sistema", "windows") != sistema.NOME
                for grupo, padrao in PADRAO.items():
                    if outro and grupo in DO_SISTEMA:
                        continue
                    valor = lido.get(grupo, padrao)
                    if not isinstance(valor, dict):
                        raise ValueError(grupo)
                    self._dados[grupo] = dict(valor) if grupo in LISTAS else {**padrao, **valor}
                self._dados["pastas"] = {_do_projeto(c): n for c, n in self._dados["pastas"].items()}
                self._dados["limpeza"] = _ajustar_limpeza(self._dados["limpeza"])
                if outro or "sistema" not in lido or self._dados["limpeza"] != lido.get("limpeza"):
                    self._salvar()
            except ValueError as e:
                raise ValueError(f"permissoes.json inválido ({e}). Corrija ou apague o arquivo para "
                                 "voltar ao padrão.") from None
        elif arquivo:
            self._salvar()

    def _salvar(self) -> None:
        if self._arquivo:
            gravar_json(self._arquivo, {"sistema": sistema.NOME, **self._dados, "pastas": {
                _para_o_projeto(c): n for c, n in self._dados["pastas"].items()}})

    # --- consulta

    def listar(self, tipo: str, so_permanentes: bool = False) -> dict[str, str]:
        with self._trava:
            return dict(self._dados[tipo]) if so_permanentes else \
                {**self._dados[tipo], **self._conversa[tipo]}

    def tem(self, tipo: str, chave: str) -> bool:
        with self._trava:
            return chave in self._dados[tipo] or chave in self._conversa[tipo]

    def site(self, host: str) -> str | None:
        """Situação do domínio mais específico que cobre o host."""
        sites = self.listar("sites")
        partes = host.lower().strip(".").split(".")
        for i in range(len(partes)):
            situacao = sites.get(".".join(partes[i:]))
            if situacao:
                return situacao
        return None

    def valor(self, grupo: str, nome: str):
        with self._trava:
            return copy.deepcopy(self._dados[grupo][nome])

    def grupo(self, grupo: str) -> dict:
        with self._trava:
            return copy.deepcopy(self._dados[grupo])

    # --- alteração

    def liberar(self, tipo: str, chave: str, valor: str, sempre: bool) -> None:
        with self._trava:
            if sempre:
                self._dados[tipo][chave] = valor
                self._conversa[tipo].pop(chave, None)
                self._salvar()
            else:
                self._conversa[tipo][chave] = valor

    def revogar(self, tipo: str, chave: str) -> None:
        with self._trava:
            self._conversa[tipo].pop(chave, None)
            if self._dados[tipo].pop(chave, None) is not None:
                self._salvar()

    def definir(self, grupo: str, nome: str, valor) -> None:
        faixa = FAIXAS.get((grupo, nome))
        if faixa and not faixa[0] <= valor <= faixa[1]:
            raise ValueError(f"Use um valor entre {faixa[0]} e {faixa[1]}.")
        escolhas = ESCOLHAS.get((grupo, nome))
        if escolhas is not None and valor not in escolhas:
            raise ValueError("Opção inválida.")
        with self._trava:
            self._dados[grupo][nome] = valor
            self._salvar()

    def esquecer_conversa(self) -> None:
        with self._trava:
            for temporarias in self._conversa.values():
                temporarias.clear()
