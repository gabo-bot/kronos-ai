"""Limpeza automática de execuções antigas, para não ocupar o SSD.

Só toca em pastas de execucoes/ cujo nome tem o formato criado por registro.py. As imagens anexadas às
conversas ficam em outra pasta e nunca passam por aqui.
"""
from __future__ import annotations

import re
import shutil
from datetime import datetime, timedelta
from pathlib import Path

_NOME = re.compile(r"^\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d-\d{6}$")


def tamanho(pasta: Path) -> int:
    return sum(a.stat().st_size for a in pasta.rglob("*") if a.is_file())


def execucoes(base: Path) -> list[Path]:
    """As pastas de execução, das mais antigas para as mais novas."""
    if not base.is_dir():
        return []
    return sorted(p for p in base.iterdir() if p.is_dir() and not p.is_symlink() and _NOME.match(p.name))


def medir(base: Path) -> tuple[int, int, int]:
    """(bytes de capturas, bytes do resto, quantas execuções)."""
    capturas = resto = 0
    pastas = execucoes(base)
    for p in pastas:
        for a in p.rglob("*"):
            if a.is_file():
                if a.parent == p and a.name.startswith("tela_") and a.suffix == ".jpg":
                    capturas += a.stat().st_size
                else:
                    resto += a.stat().st_size
    return capturas, resto, len(pastas)


def aplicar(base: Path, regras: dict) -> int:
    """Limpeza com as regras guardadas nas permissões (grupo "limpeza")."""
    return limpar(base, regras["dias_capturas"], regras["dias_registros"], regras["max_mb"])


def apagar_tudo(base: Path, exceto: Path | None = None) -> int:
    """Apaga todos os registros de execução, menos `exceto`. Devolve os bytes liberados."""
    liberado = 0
    for p in execucoes(base):
        if p != exceto:
            antes = tamanho(p)
            shutil.rmtree(p, ignore_errors=True)
            liberado += antes - (tamanho(p) if p.exists() else 0)
    return liberado


def limpar(base: Path, dias_capturas: float, dias_registros: float, max_mb: float,
           agora: datetime | None = None) -> int:
    """Apaga capturas e registros vencidos e, se passar de max_mb, os mais antigos.
    Devolve os bytes liberados."""
    if not base.is_dir():
        return 0
    agora = agora or datetime.now()
    pastas = execucoes(base)
    antes = sum(map(tamanho, pastas))
    restantes = []
    for p in pastas:
        idade = agora - datetime.strptime(p.name, "%Y-%m-%d_%H-%M-%S-%f")
        if idade > timedelta(days=dias_registros):
            shutil.rmtree(p, ignore_errors=True)
            continue
        if idade > timedelta(days=dias_capturas):
            apagar_capturas(p)
        restantes.append(p)
    total = sum(map(tamanho, restantes))
    for apagar in (apagar_capturas, lambda p: shutil.rmtree(p, ignore_errors=True)):
        for p in restantes:  # das mais antigas para as mais novas
            if total <= max_mb * 1024 * 1024:
                break
            if p.exists():
                antigo = tamanho(p)
                apagar(p)
                total -= antigo - (tamanho(p) if p.exists() else 0)
    return antes - sum(tamanho(p) for p in pastas if p.exists())


def apagar_capturas(pasta: Path) -> None:
    for imagem in pasta.glob("tela_*.jpg"):
        imagem.unlink(missing_ok=True)
