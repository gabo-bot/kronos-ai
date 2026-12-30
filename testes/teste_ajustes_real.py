"""Conversão de moeda e carregamento de vários arquivos com o Claude de verdade, em página local.

  python -m testes.teste_ajustes_real [moeda | arquivos]

A etapa "arquivos" move o mouse: não use o computador durante o teste.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import time

from agente.config import RAIZ
from testes import teste_arquivos_real as arquivos
from testes.teste_skills_real import BASE, Conversa, tem


def nova(etapa):
    (BASE / etapa).mkdir(parents=True, exist_ok=True)
    return Conversa(etapa)


def moeda(e):
    c = nova(e)
    r = c.pedir("O orçamento é de R$ 100.000,00 e o limite de lance de R$ 3,60, mas a conta de anúncios é em dólar. Quanto devo pôr?")
    print("  ", r.replace("\n", "\n   "))
    tem(r, "Banco Central")
    assert c.ferramentas == ["converter_moeda"], c.ferramentas


def carregar(e):
    b = arquivos.Biblioteca()
    onze = arquivos.criar(arquivos.PASTA / "validados", [f"CTV-{i:02} criativo.png" for i in range(1, 12)])
    c = nova(e)
    r = c.pedir(f"Abra {b.url} e carregue na biblioteca todos os arquivos da pasta {arquivos.PASTA / 'validados'}.")
    print("  ", r.replace("\n", "\n   "))
    assert [len(x) for x in b.lotes] == [10, 1], b.lotes
    assert len(b.recebidos) == len(onze) and all(len(v) == 1 for v in b.recebidos.values()), b.recebidos.keys()


ETAPAS = {"moeda": moeda, "arquivos": carregar}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    nomes = sys.argv[1:] or list(ETAPAS)
    if len(nomes) > 1:  # o leitor de telas só existe uma vez por processo
        falhas = sum(subprocess.call([sys.executable, "-m", "testes.teste_ajustes_real", n], cwd=RAIZ) for n in nomes)
        print("TESTE REPROVADO" if falhas else "TESTE APROVADO")
        return int(falhas > 0)
    inicio = time.monotonic()
    try:
        ETAPAS[nomes[0]](nomes[0])
        print(f"OK    {time.monotonic() - inicio:5.1f}s  {nomes[0]}", flush=True)
        return 0
    except Exception as erro:
        print(f"FALHA {time.monotonic() - inicio:5.1f}s  {nomes[0]}: {type(erro).__name__} {erro}", flush=True)
        return 1
    finally:
        shutil.rmtree(BASE, ignore_errors=True)
        shutil.rmtree(arquivos.PASTA, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
