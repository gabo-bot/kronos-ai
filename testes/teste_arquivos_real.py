"""Vários arquivos no diálogo Abrir de verdade, em uma página local, sem IA.

  python -m testes.teste_arquivos_real

Não use o mouse nem o teclado durante o teste.
"""
from __future__ import annotations

import asyncio
import json
import shutil
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from agente.__main__ import rodar
from agente.cerebros import Cerebro, ResultadoTarefa
from agente.config import RAIZ, carregar

PASTA = RAIZ / "arquivos" / "_teste_arquivos"
PAGINA = """<!doctype html><meta charset=utf-8><title>Biblioteca de teste</title><style>body{font:18px sans-serif;margin:30px}
button{font-size:18px;padding:12px;margin-right:10px}</style><h1>Biblioteca</h1><p>No máximo 10 arquivos por carregamento.</p>
<button onclick="v.click()">Carregar mídias</button><button onclick="u.click()">Carregar uma mídia</button>
<input id=v type=file multiple hidden><input id=u type=file hidden><p id=n>0 na biblioteca</p><ul id=l></ul><script>
let total=0;for(const c of[v,u])c.onchange=async()=>{const f=[...c.files];c.value='';
await fetch('/lote',{method:'POST',body:JSON.stringify(f.map(x=>x.name))});
for(const x of f){const r=await fetch('/arquivo?'+encodeURIComponent(x.name),{method:'POST',body:x});if(r.ok){total++;
const i=document.createElement('li');i.textContent=x.name;l.append(i)}}n.textContent=total+' na biblioteca';}</script>"""


class Biblioteca:
    def __init__(self):
        self.lotes, self.recebidos = [], {}
        eu = self

        class Pedido(BaseHTTPRequestHandler):
            def responder(self, corpo=b""):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

            def do_GET(self):
                self.responder(PAGINA.encode())

            def do_POST(self):
                from urllib.parse import unquote
                corpo = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if self.path == "/lote":
                    eu.lotes.append(json.loads(corpo))
                else:
                    eu.recebidos.setdefault(unquote(self.path.split("?", 1)[1]), []).append(corpo)
                self.responder()

            def log_message(self, *_): pass
        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Pedido)
        self.url = f"http://127.0.0.1:{self.servidor.server_port}/"
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()


def criar(pasta, nomes):
    pasta.mkdir(parents=True, exist_ok=True)
    for i, n in enumerate(nomes):
        (pasta / n).write_bytes(f"conteúdo {i} de {n}".encode())
    return [str(pasta / n) for n in nomes]


class Roteiro(Cerebro):
    async def executar(self, tarefa, motor, contexto="", anexos=()):
        self.resultados = []
        await asyncio.to_thread(self.rodar, motor)
        return ResultadoTarefa(all(r for _, r in self.resultados), str(len(self.resultados)))

    def rodar(self, m):
        b = Biblioteca()

        def usar(ferramenta, erro=False, **a):
            r = m.executar(ferramenta, a)
            assert r.erro == erro, r.texto
            return r.texto

        def enviar(caminhos, botao="Carregar mídias", **k):
            usar("agir", passos=[{"acao": "clicar", "alvo": f"botão:{botao}"}])
            t = time.monotonic()
            r = usar("escolher_arquivos", caminhos=caminhos, **k)
            print(f"   {len(caminhos)} pedidos: {time.monotonic() - t:.1f} s")
            return r

        def chegou(n):
            usar("agir", passos=[{"acao": "esperar_texto", "valor": f"{n} na biblioteca"}])
            assert sum(map(len, b.recebidos.values())) == n, b.recebidos.keys()

        onze = criar(PASTA / "criativos validados", [
            "processada_IMG-30.png", "processada_IMG-22.png", "IMG-06.png", "IMG-24.png", "IMG-27.png",
            "Foto de paisagem com cores vibrantes.png", "Desenho de uma casa azul com jardim.png",
            "Fotografia de Exemplo da Praia (1).png", "AB IMG XYZ 01.jpg", "ab img 9, ação & reação.png", "Décimo primeiro.png"])

        def onze_com_limite_de_dez():
            r = enviar(onze, limite=10)
            assert "PENDENTES 1" in r, r
            chegou(10)
            assert [len(x) for x in b.lotes] == [10], b.lotes
            r = enviar(onze, limite=10)
            assert "não repetidos" in r, r
            chegou(11)
            assert [len(x) for x in b.lotes] == [10, 1] and all(len(v) == 1 for v in b.recebidos.values()), b.lotes

        def quarenta_de_duas_pastas():
            muitos = criar(PASTA / "a", [f"Imagem de teste com nome comprido número {i:02}.png" for i in range(20)]) + \
                criar(PASTA / "b", [f"Outra imagem de teste com nome comprido {i:02}.png" for i in range(20)])
            r = enviar(muitos)
            assert "PENDENTES 20" in r, r  # uma pasta por vez
            chegou(31)
            enviar(muitos)
            chegou(51)
            assert [len(x) for x in b.lotes[-2:]] == [20, 20], b.lotes

        def campo_de_um_arquivo():
            r = enviar(criar(PASTA / "c", ["x1.png", "x2.png"]), "Carregar uma mídia")
            assert "um arquivo por vez" in r and "PENDENTES 1" in r, r
            chegou(52)

        def digitando():
            """Se o campo não aceitar o texto de uma vez, a digitação também precisa funcionar, em lotes."""
            m.executor.escrever_campo = lambda *_: False
            dez = criar(PASTA / "criativos validados digitados", [f"Selfie no carro com adesivos vibrantes {i}.png" for i in range(10)])
            while True:
                r = enviar(dez)
                chegou(52 + len({n for l in b.lotes for n in l if "vibrantes " in n}))
                if "PENDENTES" not in r:
                    break
            chegou(62)
            assert all(len(v) == 1 for v in b.recebidos.values())

        def proibido():
            usar("agir", passos=[{"acao": "clicar", "alvo": "botão:Carregar mídias"}])
            usar("escolher_arquivos", True, caminhos=[onze[0], "C:\\Windows\\win.ini"])
            usar("agir", passos=[{"acao": "teclas", "valor": "esc"}])
            chegou(62)

        usar("abrir", url=b.url)
        for f in (onze_com_limite_de_dez, quarenta_de_duas_pastas, campo_de_um_arquivo, digitando, proibido):
            t = time.monotonic()
            try:
                f()
                print(f"OK    {time.monotonic() - t:5.1f}s  {f.__name__}", flush=True)
                self.resultados.append((f.__name__, True))
            except Exception as e:
                print(f"FALHA {time.monotonic() - t:5.1f}s  {f.__name__}: {type(e).__name__} {str(e)[:900]}", flush=True)
                self.resultados.append((f.__name__, False))
                m.executar("agir", {"passos": [{"acao": "teclas", "valor": "esc"}]})
        m.executar("abas", {"acao": "fechar", "numero": 1})


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cerebro = Roteiro()
    try:
        rodar(carregar(), "Teste de seleção de arquivos", cerebro)
    finally:
        shutil.rmtree(PASTA, ignore_errors=True)
    ok = len(cerebro.resultados) == 5 and all(r for _, r in cerebro.resultados)
    print("TESTE APROVADO" if ok else "TESTE REPROVADO")
    return int(not ok)


if __name__ == "__main__":
    sys.exit(main())
