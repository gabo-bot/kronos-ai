"""Teste real: controla mouse, teclado e navegador contra uma página local.

  python -m testes.teste_real            roteiro fixo, sem IA e sem internet
  python -m testes.teste_real claude     o Claude decide as ações (usa a assinatura)
  python -m testes.teste_real parada     confirma a parada no meio da digitação

O servidor local confere o que a página recebeu, sem confiar no relato do agente.
Não mexa no mouse nem no teclado durante o teste.
"""
from __future__ import annotations

import asyncio
import ctypes
import io
import secrets
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PIL import Image

from agente.__main__ import rodar
from agente.cerebros import Cerebro, ResultadoTarefa, criar_cerebro
from agente.config import carregar

NOME = "Anotação Verão – ação nº 1"
CODIGO = secrets.token_hex(3).upper()
recebidos: list[str] = []


class Servidor(BaseHTTPRequestHandler):
    def _responder(self, corpo: bytes, tipo: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def do_GET(self):
        if self.path == "/":
            self._responder(Path(__file__).with_name("pagina_teste.html").read_bytes(), "text/html")
        else:
            self.send_error(404)

    def do_POST(self):
        recebidos.append(self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8"))
        self._responder(CODIGO.encode(), "text/plain")

    def log_message(self, *_):
        pass


def localizar(jpeg: bytes, cor: str) -> tuple[int, int] | None:
    """Centro da área de uma cor na captura: é a "visão" do roteiro sem IA."""
    img = Image.open(io.BytesIO(jpeg)).convert("RGB")
    teste = {"azul": lambda r, g, b: r < 60 and g < 60 and b > 200,
             "verde": lambda r, g, b: r < 60 and g > 200 and b < 60}[cor]
    px = img.load()
    pontos = [(x, y) for y in range(0, img.height, 2) for x in range(0, img.width, 2)
              if teste(*px[x, y])]
    if len(pontos) < 50:
        return None
    xs, ys = [p[0] for p in pontos], [p[1] for p in pontos]
    return (min(xs) + max(xs)) // 2, (min(ys) + max(ys)) // 2


class Roteiro(Cerebro):
    """Cérebro sem IA. Prova também que o cérebro é intercambiável."""

    def __init__(self, url: str, parar: bool):
        self.url, self.parar = url, parar

    async def executar(self, tarefa, motor, contexto=""):
        return await asyncio.to_thread(self._passos, motor)

    def _passos(self, motor) -> ResultadoTarefa:
        def agir(ferramenta, /, **args):
            r = motor.executar(ferramenta, args)
            if r.erro:
                raise RuntimeError(r.texto)
            return r

        if not self.parar:
            agir("abrir", aplicativo="calculadora")
        agir("abrir", url=self.url)
        r = agir("ver_tela")
        campo = localizar(r.imagem, "azul")
        for _ in range(8):
            if campo:
                break
            agir("esperar", segundos=2)
            r = agir("ver_tela")
            campo = localizar(r.imagem, "azul") if r.imagem else None
        if campo is None:
            return ResultadoTarefa(False, "Campo azul não encontrado na tela.")
        agir("clicar", x=campo[0], y=campo[1])
        if self.parar:
            def atalho():  # simula o usuário apertando Ctrl+Alt+P
                u = ctypes.WinDLL("user32")
                for vk, f in ((0x11, 0), (0x12, 0), (0x50, 0), (0x50, 2), (0x12, 2), (0x11, 2)):
                    u.keybd_event(vk, 0, f, 0)
            threading.Timer(1.5, atalho).start()
            agir("digitar", texto="x" * 3000)
            return ResultadoTarefa(False, "A digitação terminou sem ser interrompida.")
        agir("digitar", texto=NOME)
        agir("ver_tela")
        # A lista fica logo abaixo do campo.
        r = agir("rolar", x=campo[0], y=campo[1] + 110, direcao="baixo", passos=15)
        botao = localizar(r.imagem, "verde")
        if botao is None:
            return ResultadoTarefa(False, "Botão verde não apareceu depois da rolagem.")
        agir("clicar", x=botao[0], y=botao[1])
        return ResultadoTarefa(True, "Roteiro concluído.")


def main() -> int:
    for fluxo in (sys.stdout, sys.stderr):
        fluxo.reconfigure(encoding="utf-8", errors="replace")
    modo = sys.argv[1] if len(sys.argv) > 1 else "roteiro"
    if modo not in ("roteiro", "claude", "parada"):
        sys.exit(__doc__)
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Servidor)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{servidor.server_port}/"
    config = carregar()
    tarefa = (f'Abra {url}, preencha o campo de nome com exatamente "{NOME}" e salve o '
              "rascunho (o botão fica no fim da área de rolagem). Informe o código exibido.")
    if modo == "claude":
        cerebro = criar_cerebro(config)
    else:
        cerebro = Roteiro(url, parar=modo == "parada")
    codigo = rodar(config, tarefa, cerebro)
    servidor.shutdown()

    ok = (codigo == 2 and not recebidos) if modo == "parada" else (codigo == 0 and recebidos == [NOME])
    print(f"Servidor recebeu: {recebidos} | código da página: {CODIGO} | saída: {codigo}")
    print("TESTE APROVADO" if ok else "TESTE REPROVADO")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
