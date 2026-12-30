"""Testes do motor sem tocar no computador.

Rodar: .venv\\Scripts\\python -m unittest -b testes.test_motor
"""
import os
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from PIL import Image

from agente.config import RAIZ, carregar
from agente.executores.base import Aplicativo, Elemento, ElementoSumiu, Executor, Janela, Tela
from agente.limpeza import limpar
from agente.motor import Motor
from agente.parada import ExecucaoParada, Parada
from agente.permissoes import BLOQUEADO, PERMITIDO, Permissoes
from agente.politica import PROCESSOS_PROIBIDOS
from agente.registro import Registro

NOTEPAD = Janela(1, "Sem título", "notepad.exe")
TERMINAL = Janela(2, "PowerShell", "powershell.exe")
CHROME_PESSOAL = Janela(3, "Banco", "chrome.exe", False)
CHROME_AGENTE = Janela(4, "Página", "chrome.exe", True)
EXPLORADOR = Janela(6, "arquivos", "explorer.exe", False, "CabinetWClass")
DIALOGO = Janela(7, "Abrir", "chrome.exe", True, "#32770")
PASTA = RAIZ / "arquivos"


class ExecutorFalso(Executor):
    """Interface mínima: clicar em um campo dá foco, digitar altera o valor."""

    def __init__(self):
        self.feito, self.ativa, self.sob_mouse, self.ao_digitar = [], NOTEPAD, NOTEPAD, None
        self.janelas = [NOTEPAD, TERMINAL, CHROME_PESSOAL, CHROME_AGENTE]
        self.tela = {e.id: e for e in (
            Elemento(10, "campo", "Nome", "", caixa=(100, 100, 200, 30)),
            Elemento(11, "botão", "Salvar", caixa=(100, 200, 80, 30)),
            Elemento(12, "botão", "Publicar", caixa=(200, 200, 80, 30)),
            Elemento(13, "caixa", "Aceito", marcado=False, caixa=(100, 300, 20, 20)),
            Elemento(14, "campo", "Senha", senha=True, caixa=(100, 400, 200, 30)))}
        self.foco, self.coberto, self.ritmo = None, None, 0
        self.area, self.versao, self.resposta, self.perguntas = "texto privado", 1, False, []
        self.selecao = [(str(PASTA), [])]
        self.endereco = "https://banco.com/conta"

    def tamanho(self): return 1920, 1080
    def capturar(self): return Image.new("RGB", (1920, 1080))
    def mover(self, x, y): self.feito.append(("mover", x, y))

    def clicar(self, x, y, botao, vezes):
        self.feito.append(("clicar", x, y, botao, vezes))
        e = self.elemento_em(x, y)
        self.foco = e.id if e else None
        if e and e.tipo == "caixa":
            self.tela[e.id] = replace(e, marcado=not e.marcado)

    def rolar(self, x, y, direcao, passos): self.feito.append(("rolar", direcao, passos))

    def digitar(self, texto, continuar, pausa=0.01, lote=1):
        for c in texto:
            continuar()
            self.feito.append(("tecla", c))
            if self.foco in self.tela:
                e = self.tela[self.foco]
                if pausa < self.ritmo:  # programa lento: repete a letra errada
                    c = "i"
                self.tela[self.foco] = replace(e, valor=(e.valor or "") + c)
            if self.ao_digitar:
                self.ao_digitar()

    def pressionar(self, teclas):
        self.feito.append(("teclas", *teclas))
        if teclas == ["ctrl", "a"] and self.foco in self.tela:
            self.tela[self.foco] = replace(self.tela[self.foco], valor="")

    def soltar_tudo(self): pass
    def aplicativos(self):
        return [Aplicativo("Microsoft.WindowsCalculator_8wekyb3d8bbwe!App", "Calculadora"),
                Aplicativo("excel", "Excel", frozenset({"excel.exe"})),
                Aplicativo("ps", "Windows PowerShell", frozenset({"powershell.exe"}))]

    def abrir_aplicativo(self, app, continuar):
        self.feito.append(("app", app.nome))
        self.ativa = Janela(9, app.nome, next(iter(app.executaveis), "calculatorapp.exe"))
        return self.ativa

    def abrir_arquivo(self, arquivo, continuar):
        self.feito.append(("arquivo", arquivo))
        self.ativa = Janela(9, arquivo, "excel.exe")
        return self.ativa

    def url(self, janela): return self.endereco

    def abrir_url(self, url, continuar):
        self.feito.append(("url", url))
        self.ativa = CHROME_AGENTE

    def abrir_pasta(self, pasta, continuar): self.feito.append(("pasta", pasta))
    def janela_ativa(self): return self.ativa
    def janela_em(self, x, y): return self.sob_mouse
    def listar_janelas(self): return self.janelas

    def focar(self, janela):
        self.feito.append(("focar", janela.id))
        self.ativa = janela

    def elementos(self, janela): return Tela(list(self.tela.values()), "http://teste/")
    def abas(self, janela): return []

    def atualizar(self, id):
        if id not in self.tela:
            raise ElementoSumiu(id)
        return self.tela[id]

    def trazer(self, id): pass
    def abrir_lista(self, id): pass
    def obstaculo(self, id, x, y): return self.coberto

    def elemento_em(self, x, y):
        return next((e for e in self.tela.values() if e.caixa[0] <= x <= e.caixa[0] + e.caixa[2]
                     and e.caixa[1] <= y <= e.caixa[1] + e.caixa[3]), None)

    def elemento_em_foco(self): return self.tela.get(self.foco)
    def dialogo_de_arquivo(self, janela):
        return (self.tela[10], False) if janela == DIALOGO else None
    def explorador(self, janela): return self.selecao
    def ler_area(self): return self.area

    def escrever_area(self, texto):
        self.area, self.versao = texto, self.versao + 1

    def versao_area(self): return self.versao

    def perguntar(self, texto, continuar):
        self.perguntas.append(texto)
        return self.resposta


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.config = carregar()
        self.config.pausa_apos_acao = 0
        self.ex, self.parada = ExecutorFalso(), Parada()
        self.registro = Registro(self.tmp)
        self.addCleanup(self.registro.fechar)
        self.perm = Permissoes(None)
        self.motor = Motor(self.config, self.ex, self.registro, self.parada, self.perm)

    def bloqueia(self, ferramenta, /, **args):
        antes = list(self.ex.feito)
        r = self.motor.executar(ferramenta, args)
        self.assertTrue(r.erro, r.texto)
        self.assertEqual(antes, self.ex.feito, "a ação bloqueada chegou ao executor")
        return r.texto

    def agir(self, *passos):
        return self.motor.executar("agir", {"passos": [
            {k: v for k, v in zip(("acao", "alvo", "valor"), p) if v is not None} for p in passos]})


class TestPolitica(Base):
    def test_coordenadas_convertidas_para_pixels_reais(self):
        self.motor.executar("ver_tela", {})
        self.assertFalse(self.motor.executar("clicar", {"x": 560, "y": 315}).erro)
        self.assertEqual(self.ex.feito[0], ("clicar", 960, 540, "esquerdo", 1))

    def test_painel_do_agente_sai_da_frente_de_acoes_por_posicao(self):
        self.motor.executar("ver_tela", {})
        painel = Janela(99, "Agente", "pythonw.exe", False, "TkTopLevel")
        chamadas = []

        def desviar():
            chamadas.append(1)
            self.ex.sob_mouse = NOTEPAD
        self.motor.ao_obstruir = desviar
        for nome, args in (("clicar", {}), ("mover_mouse", {}), ("rolar", {"direcao": "baixo"})):
            self.ex.sob_mouse = painel
            r = self.motor.executar(nome, {"x": 560, "y": 315, **args})
            self.assertFalse(r.erro, r.texto)
        self.assertEqual(len(chamadas), 3)
        # Se não sair, ou se for outra janela do Python, nada é clicado.
        self.motor.ao_obstruir = lambda: chamadas.append(1)
        self.ex.sob_mouse = painel
        self.bloqueia("clicar", x=561, y=315)
        self.assertEqual(len(chamadas), 4)
        self.ex.sob_mouse = replace(painel, titulo="Outro programa")
        self.bloqueia("clicar", x=562, y=315)
        self.assertEqual(len(chamadas), 4)

    def test_pontos_invalidos(self):
        self.bloqueia("clicar", x=1120, y=10)
        self.bloqueia("clicar", x=0, y=0)
        self.bloqueia("clicar", x=-5, y=10)

    def test_janelas_proibidas(self):
        self.ex.janelas = []
        for janela in (TERMINAL, CHROME_PESSOAL, None,
                       Janela(5, "Gerenciador de Anúncios", "chrome.exe", True),
                       Janela(8, "", "explorer.exe", False, "Shell_TrayWnd")):
            self.ex.ativa = self.ex.sob_mouse = janela
            for endereco in (None, "https://adsmanager.facebook.com/"):
                self.ex.endereco = endereco
                self.motor._urls.clear()
                self.bloqueia("clicar", x=100, y=100)
                self.bloqueia("digitar", texto="oi")
                self.bloqueia("agir", passos=[{"acao": "teclas", "valor": "enter"}])
                self.bloqueia("ver_elementos")

    def test_enderecos(self):
        for url in ("file:///C:/", "javascript:alert(1)", "https://facebook.com",
                    "https://adsmanager.facebook.com/x", "https://FACEBOOK.com./", "https://a:b@x.com",
                    "example.com"):
            self.bloqueia("abrir", url=url)
        self.assertFalse(self.motor.executar("abrir", {"url": "https://example.com"}).erro)

    def test_atalhos_aplicativos_e_ferramentas(self):
        for teclas in ("win+r", "alt+tab", "ctrl+alt+p", "f12"):
            self.bloqueia("agir", passos=[{"acao": "teclas", "valor": teclas}])
        self.bloqueia("abrir", aplicativo="powershell")
        self.bloqueia("executar_comando", c="dir")
        self.bloqueia("__init__")

    def test_lista_so_janelas_permitidas(self):
        texto = self.motor.executar("listar_janelas", {}).texto
        self.assertNotIn("Banco", texto)
        self.assertNotIn("PowerShell", texto)

    def test_acesso_a_aplicativo_aberto(self):
        for p in sorted(PROCESSOS_PROIBIDOS)[:5]:
            self.bloqueia("pedir_acesso", processo=p, motivo="teste")
        self.assertEqual(self.ex.perguntas, [])
        self.ex.janelas.append(Janela(9, "Pasta1", "excel.exe"))
        for _ in range(2):  # negado: não pergunta de novo na mesma tarefa
            self.bloqueia("pedir_acesso", processo="excel.exe", motivo="teste")
        self.assertEqual(len(self.ex.perguntas), 1)
        self.motor._negadas.clear()
        self.ex.resposta = True
        self.assertFalse(self.motor.executar("pedir_acesso", {"processo": "EXCEL.exe", "motivo": "t"}).erro)
        self.assertTrue(self.perm.tem("aplicativos", "excel.exe"))

    def test_botao_sensivel_depende_do_usuario(self):
        self.motor.executar("ver_tela", {})
        self.assertTrue(self.agir(("clicar", "Publicar")).erro)
        self.assertEqual(self.ex.feito, [])
        self.bloqueia("clicar", x=140, y=125)  # o mesmo botão, por coordenada
        self.assertEqual(len(self.ex.perguntas), 2)
        self.ex.resposta = True
        self.assertFalse(self.agir(("clicar", "Publicar")).erro)

    def test_botao_preautorizado_nao_pergunta(self):
        self.ex.tela[11] = replace(self.ex.tela[11], nome="Enviar")
        self.perm.liberar("botoes", "enviar @ notepad.exe", "Enviar", sempre=True)
        self.perm.liberar("botoes", "publicar @ notepad.exe", "Publicar", sempre=True)
        self.assertFalse(self.agir(("clicar", "Enviar")).erro)
        self.assertEqual(self.ex.perguntas, [])
        self.assertTrue(self.agir(("clicar", "Publicar")).erro)  # crítica: pergunta sempre
        self.assertEqual(len(self.ex.perguntas), 1)

    def test_senha(self):
        self.assertTrue(self.agir(("preencher", "Senha", "123")).erro)
        self.ex.foco = 14
        self.bloqueia("digitar", texto="123")

    def test_caminhos(self):
        p = self.motor.politica
        self.assertEqual(p.checar_caminho(str(PASTA / "x.txt")), PASTA / "x.txt")
        for ruim in ("C:\\Windows", str(PASTA / ".." / "config.json"), str(PASTA) + "2", "arquivos",
                     "\\\\servidor\\x"):
            self.bloqueia("listar_pasta", caminho=ruim)
        for nome in ("a.exe", "a.bat", "a.LNK", "a"):
            with self.assertRaises(Exception):
                p.checar_abrir_item(PASTA / nome)

    def test_explorador(self):
        self.ex.ativa = self.ex.sob_mouse = EXPLORADOR
        self.bloqueia("digitar", texto="powershell")
        self.ex.selecao = [(str(PASTA), [str(PASTA / "virus.exe")])]
        self.bloqueia("agir", passos=[{"acao": "teclas", "valor": "enter"}])
        self.bloqueia("agir", passos=[{"acao": "teclas", "valor": "delete"}])
        self.ex.selecao = [("C:\\Windows", [])]
        self.bloqueia("ver_elementos")

    def test_dialogo_de_arquivo(self):
        self.ex.ativa = self.ex.sob_mouse = DIALOGO
        self.bloqueia("digitar", texto="C:\\Windows\\win.ini")
        self.assertTrue(self.agir(("clicar", "Salvar")).erro)
        self.bloqueia("escolher_arquivos", caminhos=["C:\\Windows\\win.ini"])


class TestPassos(Base):
    def test_preenche_confere_e_nao_repete(self):
        r = self.agir(("preencher", "Nome", "Olá"), ("marcar", "Aceito"), ("clicar", 11))
        self.assertFalse(r.erro, r.texto)
        self.assertIsNone(r.imagem)
        self.assertEqual(self.ex.tela[10].valor, "Olá")
        self.assertTrue(self.ex.tela[13].marcado)
        n = len(self.ex.feito)
        r = self.agir(("preencher", "Nome", "Olá"), ("marcar", "Aceito"))
        self.assertIn("já", r.texto)
        self.assertEqual(len(self.ex.feito), n)

    def test_preenche_varias_linhas_em_programa_que_as_omite(self):
        original = self.ex.digitar
        self.ex.digitar = lambda texto, *a: original(texto.replace("\n", ""), *a)
        self.assertFalse(self.agir(("preencher", "Nome", "a: 1\nb: 2")).erro)
        self.assertTrue(self.agir(("preencher", "Nome", "a: 1 b: 2")).erro is False)

    def test_para_no_passo_que_falha(self):
        self.ex.coberto = "Aviso"
        r = self.agir(("clicar", "Salvar"), ("preencher", "Nome", "x"))
        self.assertTrue(r.erro)
        self.assertIn('coberto por "Aviso"', r.texto)
        self.assertEqual(self.ex.feito, [])

    def test_reencontra_elemento_redesenhado(self):
        self.motor.executar("ver_elementos", {})
        self.ex.tela[99] = replace(self.ex.tela.pop(11), id=99)
        self.assertFalse(self.agir(("clicar", 11)).erro)

    def test_escolhe_opcao_pela_posicao(self):
        self.ex.tela[20] = Elemento(20, "lista", "Idade", "18", caixa=(100, 500, 80, 30))

        def clicar(x, y, botao, vezes):
            for i in range(60):
                self.ex.tela[100 + i] = Elemento(100 + i, "item", str(13 + i), caixa=(0, 0, 1, 1))

        def pressionar(teclas):
            self.ex.feito.append(teclas[0])
            if teclas == ["enter"]:
                self.ex.tela[20] = replace(self.ex.tela[20], valor=str(13 + self.ex.feito.count("baixo")))
        self.ex.clicar, self.ex.pressionar = clicar, pressionar
        r = self.agir(("escolher", "Idade", "44"))
        self.assertFalse(r.erro, r.texto)
        self.assertEqual(self.ex.tela[20].valor, "44")

    def test_digitar_confere_e_refaz_devagar(self):
        self.ex.foco, self.ex.ritmo = 10, 0.03
        self.assertFalse(self.motor.executar("digitar", {"texto": "ação útil"}).erro)
        self.assertEqual(self.ex.tela[10].valor, "ação útil")
        # Com texto do usuário no campo, só avisa: não apaga nada.
        r = self.motor.executar("digitar", {"texto": "mais"})
        self.assertTrue(r.erro)
        self.assertEqual(self.ex.tela[10].valor, "ação útiliiii")

    def test_nome_ambiguo(self):
        self.ex.tela[98] = Elemento(98, "botão", "Salvar", caixa=(500, 500, 50, 20))
        self.assertIn("ambíguo", self.agir(("clicar", "Salvar")).texto)

    def test_sem_efeito_duas_vezes_e_barrado(self):
        self.motor.executar("ver_elementos", {})
        for _ in range(2):
            self.assertFalse(self.agir(("clicar", "Salvar")).erro)
        n = len(self.ex.feito)
        self.assertIn("2 vezes", self.agir(("clicar", "Salvar")).texto)
        self.assertEqual(len(self.ex.feito), n)

    def test_devolve_o_foco(self):
        self.motor.executar("ver_elementos", {})
        self.ex.ativa = TERMINAL
        self.assertFalse(self.agir(("preencher", "Nome", "x")).erro)
        self.assertIn(("focar", 1), self.ex.feito)

    def test_imagem_so_quando_a_tela_muda(self):
        self.assertTrue(self.motor.executar("ver_tela", {}).imagem)
        self.assertIsNone(self.motor.executar("ver_tela", {}).imagem)

    def test_area_de_transferencia(self):
        self.bloqueia("area_transferencia", acao="ler")  # o que o usuário copiou é privado
        self.motor.executar("area_transferencia", {"acao": "escrever", "texto": "abc"})
        self.assertEqual(self.motor.executar("area_transferencia", {"acao": "ler"}).texto, "abc")
        self.motor.encerrar()
        self.assertEqual(self.ex.area, "texto privado")

    def test_plano(self):
        self.motor.executar("plano", {"acao": "definir", "etapas": ["a", "b"]})
        self.assertTrue(self.motor.executar("plano", {"acao": "concluir", "etapa": 1}).erro)
        self.motor.executar("plano", {"acao": "concluir", "etapa": 1, "evidencia": "vi na tela"})
        self.assertEqual(self.motor.plano.pendentes, ["b"])


class TestParada(Base):
    def test_nada_executa_depois_da_parada(self):
        self.parada.acionar("teste")
        with self.assertRaises(ExecucaoParada):
            self.agir(("clicar", "Salvar"))
        self.assertEqual(self.ex.feito, [])

    def test_para_no_meio_da_digitacao(self):
        self.ex.ao_digitar = lambda: len(self.ex.feito) == 3 and self.parada.acionar("teste")
        with self.assertRaises(ExecucaoParada):
            self.motor.executar("digitar", {"texto": "abcdefgh"})
        self.assertEqual(len(self.ex.feito), 3)

    def test_para_entre_passos(self):
        self.ex.ao_digitar = lambda: self.parada.acionar("teste")
        with self.assertRaises(ExecucaoParada):
            self.agir(("preencher", "Nome", "x"), ("clicar", "Salvar"))
        self.assertEqual(sum(f[0] == "clicar" for f in self.ex.feito), 1)

    def test_troca_de_foco_interrompe_digitacao(self):
        def trocar():
            self.ex.ativa = TERMINAL
        self.ex.ao_digitar = trocar
        self.assertTrue(self.motor.executar("digitar", {"texto": "abcdefgh"}).erro)
        self.assertEqual(sum(f[0] == "tecla" for f in self.ex.feito), 1)

    def test_parada_encerra_espera(self):
        threading.Timer(0.2, self.parada.acionar, ["teste"]).start()
        inicio = time.monotonic()
        with self.assertRaises(ExecucaoParada):
            self.motor.executar("esperar", {"segundos": 10})
        self.assertLess(time.monotonic() - inicio, 1)

    def test_limite_de_acoes_conta_cada_passo(self):
        self.perm._dados["limites"]["acoes"] = 2
        with self.assertRaises(ExecucaoParada):
            self.agir(*[("preencher", "Nome", str(n)) for n in range(3)])


class TestLimpeza(Base):
    def _execucao(self, dias, kb=1):
        p = self.tmp / "x" / (datetime.now() - timedelta(days=dias)).strftime("%Y-%m-%d_%H-%M-%S-%f")
        p.mkdir(parents=True)
        (p / "tela_001.jpg").write_bytes(b"0" * kb * 1024)
        (p / "acoes.jsonl").write_text("{}")
        return p

    def test_por_idade(self):
        nova, media, velha = self._execucao(0), self._execucao(5), self._execucao(40)
        alheia = self.tmp / "x" / "minhas fotos"
        alheia.mkdir()
        (alheia / "tela_001.jpg").write_bytes(b"0")
        self.assertGreater(limpar(self.tmp / "x", 3, 30, 200), 0)
        self.assertTrue((nova / "tela_001.jpg").exists())
        self.assertFalse((media / "tela_001.jpg").exists())
        self.assertTrue((media / "acoes.jsonl").exists())
        self.assertFalse(velha.exists())
        self.assertTrue((alheia / "tela_001.jpg").exists())

    def test_por_tamanho_apaga_as_mais_antigas(self):
        antiga, nova = self._execucao(2, 800), self._execucao(1, 800)
        limpar(self.tmp / "x", 3, 30, 1)
        self.assertFalse((antiga / "tela_001.jpg").exists())
        self.assertTrue((nova / "tela_001.jpg").exists())


class TestCredencial(Base):
    def checar(self, estado, ambiente=None):
        from agente.cerebros import claude_sdk
        with mock.patch.dict(os.environ, ambiente or {}), \
                mock.patch.object(claude_sdk, "estado_login", return_value=estado):
            return claude_sdk.verificar_credencial(self.config)

    def test_recusa_cobranca_por_api(self):
        assinatura = {"loggedIn": True, "authMethod": "claude.ai"}
        self.assertEqual(self.checar(assinatura), "claude.ai")
        with self.assertRaises(RuntimeError):
            self.checar(assinatura, {"ANTHROPIC_API_KEY": "teste"})
        with self.assertRaises(RuntimeError):
            self.checar({"loggedIn": True, "authMethod": "api_key"})
        with self.assertRaises(RuntimeError):
            self.checar({"loggedIn": False, "authMethod": "none"})


if __name__ == "__main__":
    unittest.main()
