from __future__ import annotations

import argparse
import asyncio
import subprocess
import sys

from .cerebros import Cerebro, criar_cerebro
from .config import Config, carregar, salvar_modelo
from .ferramentas import MODOS, VISUAL
from .sistema import SemSuporte, regras
from .velocidade import EQUILIBRADO, VELOCIDADES


def rodar(config: Config, tarefa: str, cerebro: Cerebro, modo: str = VISUAL,
          velocidade: str = EQUILIBRADO) -> int:
    """0 = concluída, 1 = falhou, 2 = interrompida."""
    from .sessao import Sessao
    from .skills import Acervo

    sessao = Sessao(config, cerebro, skills=Acervo())
    sessao.modo, sessao.velocidade = modo, velocidade
    try:
        return sessao.executar(tarefa)
    finally:
        sessao.encerrar()


def main() -> int:
    for fluxo in filter(None, (sys.stdout, sys.stderr)):  # no pythonw não há terminal
        fluxo.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(prog="agente", description="Agente que controla o computador.")
    p.add_argument("tarefa", nargs="?", default="chat",
                   help='Nada (abre o chat), uma tarefa entre aspas, "login", "status" ou "modelos"')
    p.add_argument("--modelo", help="Modelo só desta execução (apelido ou identificador). "
                   "Com \"modelos\", passa a ser o padrão")
    p.add_argument("--esforco", choices=["low", "medium", "high", "xhigh", "max"],
                   help="Esforço de raciocínio só desta execução")
    p.add_argument("--modo", choices=list(MODOS), default=VISUAL,
                   help="visual: mouse, teclado e navegação (padrão); api: integração oficial, sem a tela")
    p.add_argument("--velocidade", choices=list(VELOCIDADES), default=EQUILIBRADO,
                   help="Ritmo só desta execução (padrão: equilibrado)")
    args = p.parse_args()
    config = carregar()
    if args.esforco:
        config.esforco = args.esforco
    if args.tarefa == "modelos" or args.modelo:
        from .cerebros.claude_sdk import listar_modelos, resolver_modelo

        modelos = asyncio.run(listar_modelos())
        if args.modelo:
            try:
                config.modelo = resolver_modelo(args.modelo, modelos)
            except ValueError as e:
                print(e)
                return 1
        if args.tarefa == "modelos":
            if args.modelo:
                salvar_modelo(config.modelo)
            for m in {m["resolvedModel"]: m for m in modelos}.values():
                marca = "*" if m["resolvedModel"] == config.modelo else " "
                print(f"{marca} {m['resolvedModel']:<28} {m['description']}")
            print(f"* em uso. Para trocar o padrão: {regras.COMANDO} modelos --modelo sonnet")
            return 0

    if args.tarefa == "chat":
        from .kronos import abrir

        return abrir(config)
    if args.tarefa in ("login", "status"):
        from .cerebros.claude_sdk import CLAUDE_EXE, estado_login, limpar_ambiente

        if args.tarefa == "login":
            limpar_ambiente()
            return subprocess.call([str(CLAUDE_EXE), "auth", "login", "--claudeai"])
        estado = estado_login()
        print(f"Login: {estado.get('loggedIn')} | método: {estado.get('authMethod')} | "
              f"modelo: {config.modelo} | API paga autorizada: {config.permitir_api_paga}")
        return 0
    return rodar(config, args.tarefa, criar_cerebro(config), args.modo, args.velocidade)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SemSuporte as e:
        sys.exit(str(e))
