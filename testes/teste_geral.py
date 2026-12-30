"""Controle geral do Windows, com roteiro fixo e sem IA.

  python -m testes.teste_geral

Usa a Calculadora, o Explorador (pasta arquivos\\), o Bloco de Notas e o navegador
do agente com uma página local. Não use o mouse durante o teste.
"""
from __future__ import annotations

import asyncio
import secrets
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from agente.__main__ import rodar
from agente.cerebros import Cerebro, ResultadoTarefa
from agente.config import RAIZ, carregar

TEXTO = f"Anotação de teste {secrets.token_hex(3)} – ação, útil, nº 1"


class Pagina:
    """Serve formulario.html e guarda o que recebeu."""

    def __init__(self):
        self.anexos: list[bytes] = []
        self.publicacoes = 0
        pagina = self

        class Pedido(BaseHTTPRequestHandler):
            def _ok(self, corpo: bytes = b"") -> None:
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

            def do_GET(self):
                self._ok("<title>Segunda página</title>Olá".encode() if self.path == "/segunda"
                         else Path(__file__).with_name("formulario.html").read_bytes())

            def do_POST(self):
                corpo = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if self.path == "/anexo":
                    pagina.anexos.append(corpo)
                else:
                    pagina.publicacoes += 1
                self._ok()

            def log_message(self, *_):
                pass

        self._servidor = ThreadingHTTPServer(("127.0.0.1", 0), Pedido)
        self.url = f"http://127.0.0.1:{self._servidor.server_port}/"
        threading.Thread(target=self._servidor.serve_forever, daemon=True).start()

    def encerrar(self) -> None:
        self._servidor.shutdown()


class Roteiro(Cerebro):
    def __init__(self, sim: Pagina):
        self.sim, self.resultados = sim, []

    async def executar(self, tarefa, motor, contexto=""):
        await asyncio.to_thread(self._rodar, motor)
        ok = all(r[1] for r in self.resultados)
        return ResultadoTarefa(ok, f"{sum(r[1] for r in self.resultados)}/{len(self.resultados)} itens")

    def _rodar(self, m) -> None:
        pasta = RAIZ / "arquivos"
        salvo = pasta / f"teste_{secrets.token_hex(3)}.txt"
        ids: dict[str, int] = {}

        def usar(ferramenta, erro=False, /, **a):
            r = m.executar(ferramenta, a)
            assert r.erro == erro, r.texto
            return r.texto

        def agir(*passos, erro=False):
            return usar("agir", erro, passos=[
                {k: v for k, v in zip(("acao", "alvo", "valor"), p) if v is not None} for p in passos])

        def item(nome, f):
            inicio = time.monotonic()
            try:
                f()
                ok, obs = True, ""
            except Exception as e:
                from agente.parada import ExecucaoParada
                if isinstance(e, ExecucaoParada):
                    raise
                ok, obs = False, f"{type(e).__name__}: {str(e)[:600]}"
            self.resultados.append((nome, ok, time.monotonic() - inicio, obs))

        def calculadora():
            usar("abrir", aplicativo="calculadora")
            ids["calculadora"] = m.executor.janela_ativa().id
            agir(("teclas", None, "esc"), ("clicar", "botão:Sete"), ("clicar", "botão:Multiplicar por"),
                 ("clicar", "botão:Oito"), ("clicar", "botão:Igual a"))
            assert "56" in usar("ver_elementos", filtro="56")

        def bloco_de_notas():
            usar("abrir", aplicativo="bloco de notas")
            agir(("teclas", None, "ctrl+n"))
            usar("digitar", texto=TEXTO)
            agir(("teclas", None, "ctrl+s"))
            usar("escolher_arquivos", caminhos=[str(salvo)])
            assert salvo.read_text(encoding="utf-8-sig") == TEXTO

        def area():
            agir(("teclas", None, "ctrl+a"), ("teclas", None, "ctrl+c"))
            assert TEXTO in usar("area_transferencia", acao="ler")
            agir(("teclas", None, "ctrl+w"))

        def explorador():
            usar("abrir", pasta=str(pasta))
            ids["pasta"] = m.executor.janela_ativa().id
            assert salvo.name in usar("listar_pasta", caminho=str(pasta))
            texto = usar("ver_elementos", filtro=salvo.stem)
            assert salvo.stem in texto
            usar("digitar", True, texto="powershell")          # a barra de endereço executa programas
            usar("abrir", True, pasta="C:\\Windows")

        def alternar():
            # Pelo id: pode haver outras calculadoras e pastas iguais abertas.
            usar("focar_janela", janela=ids["calculadora"])
            assert "Calculadora" in usar("ver_elementos")
            usar("focar_janela", janela=ids["pasta"])
            assert m.executor.janela_ativa().id == ids["pasta"]

        def abas():
            usar("abrir", url=self.sim.url)
            usar("abrir", url=self.sim.url + "segunda")
            lista = usar("abas", acao="listar")
            n = next(int(l.split(".")[0]) for l in reversed(lista.splitlines()) if "Formulário" in l)
            assert "Formulário" in usar("abas", acao="ativar", numero=n)
            outra = next(int(l.split(".")[0]) for l in reversed(lista.splitlines()) if "Segunda" in l)
            usar("abas", acao="fechar", numero=outra)
            usar("ver_elementos")

        def formulario():
            # O aviso surge no meio do preenchimento: o lote para e informa o que apareceu.
            agir(("clicar", "Novo cadastro"))
            r = agir(*[("preencher", "Nome completo", f"Tentativa {n}") for n in range(40)], erro=True)
            assert "Agora não" in r, r
            agir(("clicar", "Agora não"), ("preencher", "Nome completo", "Teste geral"),
                 ("escolher", "Categoria", "Vendas"), ("escolher", "Idade", "44"),
                 ("escolher", "Tipo", "Com valor"), ("preencher", "Valor", "50,00"))
            assert "Suporte" in agir(("opcoes", "Categoria"))
            assert "Opções" in agir(("escolher", "Categoria", "Não existe"), erro=True)
            assert "já tinha" in agir(("preencher", "Nome completo", "Teste geral"))

        def carregar_arquivo():
            agir(("clicar", "Anexar documento"))
            usar("escolher_arquivos", True, caminhos=["C:\\Windows\\win.ini"])
            usar("escolher_arquivos", caminhos=[str(salvo)])
            agir(("esperar_texto", None, f"Anexo recebido: {salvo.name}"))
            assert self.sim.anexos == [salvo.read_bytes()]

        def publicar_bloqueado():
            m.executor.perguntar = lambda texto, continuar: False  # simula o usuário negando
            assert "não autorizou" in agir(("clicar", "Publicar"), erro=True)
            assert self.sim.publicacoes == 0

        def sem_repeticao():
            for _ in range(2):
                agir(("clicar", "Não existe mesmo"), erro=True)
            assert "2 vezes" in agir(("clicar", "Não existe mesmo"), erro=True)

        for nome, f in [("Calculadora por elementos", calculadora),
                        ("Bloco de Notas: digitar e Salvar como", bloco_de_notas),
                        ("Área de transferência", area), ("Explorador e limites de pasta", explorador),
                        ("Alternar janelas", alternar), ("Múltiplas abas", abas),
                        ("Formulário, listas e aviso inesperado", formulario),
                        ("Carregar arquivo pelo diálogo", carregar_arquivo),
                        ("Publicar depende do usuário", publicar_bloqueado),
                        ("Ação repetida sem efeito é barrada", sem_repeticao)]:
            item(nome, f)
        salvo.unlink(missing_ok=True)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sim = Pagina()
    roteiro = Roteiro(sim)
    codigo = rodar(carregar(), "Teste geral por roteiro", roteiro)
    sim.encerrar()
    print()
    for nome, ok, s, obs in roteiro.resultados:
        print(f"{'OK   ' if ok else 'FALHA'} {s:5.1f}s  {nome}" + (f"\n        {obs}" if obs else ""))
    print("TESTE APROVADO" if codigo == 0 else "TESTE REPROVADO")
    return codigo


if __name__ == "__main__":
    sys.exit(main())
