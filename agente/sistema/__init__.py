"""Tudo o que depende do sistema operacional, em uma pasta por sistema: windows/ e macos/.

O resto do programa importa daqui (`from .sistema import regras`) e recebe o módulo do computador em que
está rodando. Um módulo que ainda não existe para o sistema lança SemSuporte, com o motivo.

Módulos de cada sistema:
  regras       programas, pastas, teclas e textos próprios do sistema; obrigatório, porque a política depende dele
  executor     classe ExecutorLocal, que cumpre o contrato de executores/base.py
  vigia        classe Vigia: atalho global de emergência e painel flutuante
  captura      capturas pedidas no menu + (monitor, tela, janela, regiao)
  cofre        senhas e tokens no cofre do sistema (guardar, ler, apagar)
  interface    janela do Kronos e abertura de arquivos pelo usuário
"""
from __future__ import annotations

import platform
import sys
from importlib import import_module
from importlib.util import find_spec

NOME = {"win32": "windows", "darwin": "macos"}.get(sys.platform, sys.platform)
ROTULO = {"windows": "Windows", "macos": "macOS"}.get(NOME, NOME)
ARQUITETURA = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
MODULOS = ("regras", "executor", "vigia", "captura", "cofre", "interface")


class SemSuporte(ImportError):
    """Esta parte ainda não foi escrita para o sistema em uso."""


def __getattr__(nome: str):
    if nome not in MODULOS:
        raise AttributeError(nome)
    caminho = f"{__name__}.{NOME}"
    if find_spec(caminho) is None or find_spec(f"{caminho}.{nome}") is None:
        raise SemSuporte(f"O Kronos AI ainda não tem esta parte para {ROTULO} ({ARQUITETURA}): {nome}. "
                         "Veja PORTABILIDADE.md.")
    return import_module(f"{caminho}.{nome}")
