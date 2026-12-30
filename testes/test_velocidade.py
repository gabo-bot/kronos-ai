"""Ritmos, esperas adaptativas, janelas lidas pela imagem e conferência de posições."""
import json
import time
import unittest
from dataclasses import replace
from unittest import mock

from PIL import Image, ImageDraw

from agente.cerebros import claude_sdk
from agente.cerebros.base import instrucoes
from agente.executores.base import Elemento, ElementoSumiu, Tela
from agente.sistema.windows.ocr import LeitorDeTexto, OcrIndisponivel
from agente.kronos import Ponte
from agente.motor import Motor
from agente.politica import chave_da_janela
from agente.velocidade import CUIDADO, EQUILIBRADO, PRECISO, RITMOS, TURBO, VELOCIDADES
from testes.test_kronos import TestPonte as _Ponte
from testes.test_motor import CHROME_PESSOAL, Base, ExecutorFalso


class ExecutorImagem(ExecutorFalso):
    """Janela que não expõe elementos: só a imagem e os textos lidos nela, como nos navegadores do AdsPower."""

    def __init__(self):
        super().__init__()
        self.ativa = self.sob_mouse = CHROME_PESSOAL
        self.endereco = "https://exemplo.com/"
        self.rotulos = {1_000_001: ("Criar", (100, 200, 80, 30)), 1_000_002: ("Publicar", (400, 200, 80, 30)),
                        1_000_003: ("Digite sua senha", (100, 480, 200, 20)), 1_000_004: ("Nome", (100, 580, 80, 20))}
        self.lotes, self.ao_clicar, self.animada, self.quadro = [], None, False, 0
        self.mudancas = []  # (instante, função) aplicadas quando a tela é observada

    def _passar_o_tempo(self):
        while self.mudancas and time.monotonic() >= self.mudancas[0][0]:
            self.mudancas.pop(0)[1]()

    def capturar(self):
        self._passar_o_tempo()
        tela = Image.new("RGB", (1920, 1080), "white")
        d = ImageDraw.Draw(tela)
        for nome, (x, y, w, h) in self.rotulos.values():
            d.rectangle((x, y, x + w, y + h), fill="navy")
            d.text((x + 5, y + 5), nome, fill="white", font_size=18)
        if self.animada:
            self.quadro += 1  # sempre a mesma área, que nunca para
            d.rectangle((1500, 400, 1600, 500), fill="black" if self.quadro % 2 else "gray")
        return tela

    def miniatura(self): return self.capturar().resize((480, 270)).convert("L")
    def _elemento(self, i): return Elemento(i, "rótulo", self.rotulos[i][0], caixa=self.rotulos[i][1])
    def elementos(self, janela):
        self._passar_o_tempo()
        return Tela([self._elemento(i) for i in self.rotulos], "", "\n".join(r[0] for r in self.rotulos.values()), True)

    def atualizar(self, id):
        if id not in self.rotulos:
            raise ElementoSumiu(id)
        return self._elemento(id)

    def elemento_em(self, x, y):
        return next((self._elemento(i) for i, (_, c) in self.rotulos.items()
                     if c[0] <= x <= c[0] + c[2] and c[1] <= y <= c[1] + c[3]), None)

    def elemento_em_foco(self): return None
    def texto_em(self, caixa):
        return "\n".join(n for n, (x, y, w, h) in self.rotulos.values()
                         if x < caixa[2] and x + w > caixa[0] and y < caixa[3] and y + h > caixa[1])

    def clicar(self, x, y, botao, vezes):
        self.feito.append(("clicar", x, y, botao, vezes))
        if self.ao_clicar:
            self.ao_clicar()

    def digitar(self, texto, continuar, pausa=0.01, lote=1):
        for i in range(0, len(texto), lote):
            continuar()
            self.feito.append(("texto", texto[i:i + lote]))


class BaseImagem(Base):
    velocidade = TURBO

    def setUp(self):
        super().setUp()
        self.ex = ExecutorImagem()
        self.perm.liberar("janelas", chave_da_janela(CHROME_PESSOAL), "teste", False)
        self.perm.liberar("sites", "exemplo.com", "permitido", False)
        self.motor = Motor(self.config, self.ex, self.registro, self.parada, self.perm, velocidade=self.velocidade)

    def passos(self, *passos):
        return self.motor.executar("agir", {"passos": list(passos)})

    def cliques(self): return [f for f in self.ex.feito if f[0] == "clicar"]


class TestJanelaPelaImagem(BaseImagem):
    def test_leitura_traz_textos_e_imagem_e_o_texto_serve_de_alvo(self):
        r = self.motor.executar("ver_elementos", {})
        self.assertIn("Criar @81,125", r.texto)
        self.assertTrue(r.imagem)
        r = self.passos({"acao": "clicar", "alvo": "Criar"})
        self.assertFalse(r.erro, r.texto)
        self.assertEqual(self.cliques(), [("clicar", 140, 215, "esquerdo", 1)])

    def test_publicar_pergunta_por_nome_e_por_posicao(self):
        self.motor.executar("ver_tela", {})
        for r in (self.passos({"acao": "clicar", "alvo": "Publicar"}), self.passos({"acao": "clicar", "x": 256, "y": 125}),
                  self.motor.executar("clicar", {"x": 256, "y": 125})):
            self.assertTrue(r.erro)
            self.assertIn("não autorizou", r.texto)
        self.assertEqual(len(self.ex.perguntas), 3)
        self.assertEqual(self.cliques(), [])

    def test_posicao_desatualizada_nao_e_clicada(self):
        self.motor.executar("ver_tela", {})
        self.ex.rotulos[1_000_001] = ("Excluir", (100, 200, 80, 30))
        for ferramenta, args in (("clicar", {"x": 81, "y": 125}),
                                 ("agir", {"passos": [{"acao": "clicar", "x": 81, "y": 125}]})):
            r = self.motor.executar(ferramenta, args)
            self.assertTrue(r.erro)
            self.assertIn("a tela mudou nesse ponto", r.texto)
            self.assertTrue(r.imagem, "devia devolver a captura nova")
            self.ex.rotulos[1_000_001] = ("Duplicar", (100, 200, 80, 30))
        self.assertEqual(self.cliques(), [])

    def test_sem_nenhuma_captura_nao_clica_por_posicao(self):
        self.assertTrue(self.motor.executar("clicar", {"x": 81, "y": 125}).erro)
        self.assertEqual(self.cliques(), [])

    def test_posicoes_em_sequencia_param_quando_a_tela_muda(self):
        self.motor.executar("ver_tela", {})

        def abrir():
            self.ex.rotulos[1_000_004] = ("Outra coisa aqui", (60, 570, 200, 40))
        self.ex.ao_clicar = abrir
        r = self.passos({"acao": "clicar", "x": 81, "y": 125}, {"acao": "preencher", "x": 81, "y": 344, "valor": "Alfa"})
        self.assertIn("1 de 2 passos feitos", r.texto)
        self.assertEqual(len(self.cliques()), 1)
        self.assertFalse([f for f in self.ex.feito if f[0] == "texto"])

    def test_senha_reconhecida_pelo_texto_em_volta(self):
        self.motor.executar("ver_tela", {})
        r = self.passos({"acao": "preencher", "x": 150, "y": 305, "valor": "123"})
        self.assertIn("BLOQUEADO", r.texto)
        self.passos({"acao": "clicar", "x": 150, "y": 305})
        self.assertIn("BLOQUEADO", self.motor.executar("digitar", {"texto": "123"}).texto)
        self.assertFalse([f for f in self.ex.feito if f[0] == "texto"])

    def test_texto_so_depois_de_clicar_no_campo_e_enter_so_sem_tab(self):
        self.motor.executar("ver_elementos", {})
        self.assertIn("clique antes", self.motor.executar("digitar", {"texto": "Alfa"}).texto)
        r = self.passos({"acao": "preencher", "x": 81, "y": 344, "valor": "Alfa"}, {"acao": "teclas", "valor": "tab"},
                        {"acao": "teclas", "valor": "enter"})
        self.assertIn("2 de 3 passos", r.texto)
        self.assertNotIn(("teclas", "enter"), self.ex.feito)

    def test_devolve_o_resultado_depois_do_carregamento(self):
        self.motor.executar("ver_tela", {})

        def carregar():
            agora = time.monotonic()
            self.ex.mudancas = [(agora + 0.5, lambda: self.ex.rotulos.update({9: ("Pronto", (700, 700, 200, 40))}))]
        self.ex.ao_clicar = carregar
        r = self.passos({"acao": "clicar", "alvo": "Criar"})
        self.assertIn("Pronto", r.texto)

    def test_espera_termina_quando_a_tela_muda(self):
        self.motor.executar("ver_elementos", {})
        self.ex.mudancas = [(time.monotonic() + 0.4, lambda: self.ex.rotulos.update({9: ("Pronto", (700, 700, 200, 40))}))]
        inicio = time.monotonic()
        r = self.motor.executar("esperar", {"segundos": 10})
        self.assertLess(time.monotonic() - inicio, 3)
        self.assertIn("Pronto", r.texto)
        self.assertTrue(r.imagem)

    def test_animacao_sem_fim_nao_prende_o_agente(self):
        self.motor.executar("ver_elementos", {})
        self.ex.animada = True
        with mock.patch.dict(RITMOS, {TURBO: replace(RITMOS[TURBO], maximo=1.5)}):
            self.motor.executar("ver_elementos", {})
            inicio = time.monotonic()
            self.motor.executar("ver_elementos", {})
        self.assertLess(time.monotonic() - inicio, 1.2, "devia ignorar a área que nunca para")

    def test_parada_durante_a_espera(self):
        self.motor.executar("ver_elementos", {})
        self.ex.mudancas = [(time.monotonic() + 0.3, lambda: self.parada.acionar("teste"))]
        inicio = time.monotonic()
        with self.assertRaises(Exception):
            self.motor.executar("esperar", {"segundos": 10})
        self.assertLess(time.monotonic() - inicio, 1)


class TestEsperaAdaptativa(BaseImagem):
    """O alvo não está na tela. Só se espera o prazo inteiro quando ele ainda pode aparecer."""
    inteiro = RITMOS[TURBO].texto / 2

    def abrir_menu(self, *depois):
        """Clicar em Criar abre um menu na hora; `depois` são (segundos, textos que surgem)."""
        def abrir():
            agora = time.monotonic()
            self.ex.rotulos[5] = ("Escolha o tipo de projeto", (600, 100, 500, 300))
            self.ex.mudancas = [(agora + s, lambda r=r: r(self.ex.rotulos)) for s, r in depois]
            self.ex.ao_clicar = None
        self.ex.ao_clicar = abrir

    def tentar(self, *antes):
        inicio = time.monotonic()
        r = self.passos(*antes, {"acao": "clicar", "alvo": "Vendas"})
        return r, time.monotonic() - inicio

    criar = {"acao": "clicar", "alvo": "Criar"}

    def test_tela_parada_desiste_cedo_e_sugere_rolar(self):
        self.motor.executar("ver_elementos", {})
        r, t = self.tentar()
        self.assertTrue(r.erro)
        self.assertIn("role até ele", r.texto)
        self.assertLess(t, self.inteiro)

    def test_menu_ja_aberto_desiste_cedo(self):
        self.abrir_menu()
        r, t = self.tentar(self.criar)
        self.assertTrue(r.erro)
        self.assertLess(t, self.inteiro)

    def test_clique_ainda_sem_efeito_espera_o_prazo_inteiro(self):
        def lento():
            self.ex.mudancas = [(time.monotonic() + 2.3, lambda: self.ex.rotulos.update({9: ("Vendas", (700, 700, 200, 40))}))]
            self.ex.ao_clicar = None
        self.ex.ao_clicar = lento
        r, _ = self.tentar(self.criar)
        self.assertFalse(r.erro, r.texto)
        self.assertEqual(self.cliques()[-1][1:3], (800, 720))

    def test_carregando_espera_o_prazo_inteiro(self):
        self.abrir_menu((0, lambda r: r.update({8: ("Carregando", (650, 200, 200, 40))})),
                        (2.3, lambda r: (r.pop(8), r.update({9: ("Vendas", (700, 700, 200, 40))}))))
        r, _ = self.tentar(self.criar)
        self.assertFalse(r.erro, r.texto)

    def test_tela_em_movimento_renova_a_espera(self):
        self.abrir_menu(*[(0.5 * i, lambda r, i=i: r.update({20 + i: (f"Linha {i}", (1200, 60 * i, 300, 40))})) for i in range(1, 8)],
                        (4, lambda r: r.update({9: ("Vendas", (700, 700, 200, 40))})))
        r, _ = self.tentar(self.criar)
        self.assertFalse(r.erro, r.texto)

    def test_aprende_com_a_janela_lenta(self):
        """Sem nenhum sinal de carregamento, desiste cedo demais uma vez, sem clicar em nada; depois espera."""
        self.abrir_menu()
        reler = self.motor._mudancas

        def surge_logo_depois_da_desistencia(**k):
            self.ex.rotulos[9] = ("Vendas", (700, 700, 200, 40))
            return reler(**k)
        with mock.patch.object(self.motor, "_mudancas", surge_logo_depois_da_desistencia):
            r, _ = self.tentar(self.criar)
        self.assertTrue(r.erro)
        self.assertEqual(len(self.cliques()), 1)
        self.assertIn("Vendas", r.texto.split("\n", 1)[1])
        self.motor._cuidado = 0
        self.ex.rotulos.pop(9)
        self.ex.mudancas = [(time.monotonic() + 2, lambda: self.ex.rotulos.update({9: ("Vendas", (700, 700, 200, 40))}))]
        r, _ = self.tentar()
        self.assertFalse(r.erro, r.texto)


class TestRitmo(BaseImagem):
    def digitados(self, velocidade):
        self.ex.feito.clear()
        self.motor = Motor(self.config, self.ex, self.registro, self.parada, self.perm, velocidade=velocidade)
        self.motor.executar("ver_tela", {})
        self.passos({"acao": "preencher", "x": 81, "y": 344, "valor": "x" * 24})
        return [len(f[1]) for f in self.ex.feito if f[0] == "texto"]

    def test_digitacao_em_lotes(self):
        self.assertEqual(self.digitados(PRECISO), [1] * 24)
        self.assertEqual(self.digitados(TURBO), [12, 12])

    def test_turbo_volta_ao_cuidado_e_depois_acelera(self):
        self.motor.executar("ver_elementos", {})
        self.assertEqual(self.motor.ritmo, RITMOS[TURBO])
        with mock.patch.dict(RITMOS, {t: replace(r, texto=0.4, ausente=0.2) for t, r in RITMOS.items()}):
            r = self.passos({"acao": "clicar", "alvo": "Não existe"})
            self.assertIn("Analise o estado com calma", r.texto)
            self.assertEqual(self.motor.ritmo, RITMOS[PRECISO])
            for _ in range(CUIDADO):
                self.motor.executar("ver_elementos", {})
            self.assertEqual(self.motor.ritmo, RITMOS[TURBO])

    def test_as_regras_nao_dependem_do_ritmo(self):
        for v in VELOCIDADES:
            self.ex.perguntas.clear()
            self.motor = Motor(self.config, self.ex, self.registro, self.parada, self.perm, velocidade=v)
            self.assertTrue(self.passos({"acao": "clicar", "alvo": "Publicar"}).erro, v)
            self.assertEqual(len(self.ex.perguntas), 1, v)
            texto = instrucoes(self.config, self.perm, velocidade=v)
            self.assertIn(VELOCIDADES[v], texto)
            self.assertIn("Não faça compras", texto)

    def test_area_de_transferencia_ocupada_nao_impede_a_tarefa(self):
        with mock.patch.object(self.ex, "ler_area", side_effect=OSError("em uso")):
            motor = Motor(self.config, self.ex, self.registro, self.parada, self.perm)
        self.assertFalse(motor.executar("ver_tela", {}).erro)
        motor.encerrar()

    def test_computador_bloqueado(self):
        with mock.patch.object(self.ex, "bloqueado", return_value=True):
            self.assertIn("tela de bloqueio", self.bloqueia("focar_janela", janela=CHROME_PESSOAL.id))
            self.bloqueia("ver_tela")
            self.assertFalse(self.motor.executar("listar_janelas", {}).erro)

    def test_plano_marca_varias_etapas(self):
        self.motor.executar("plano", {"acao": "definir", "etapas": ["a", "b", "c"]})
        self.motor.executar("plano", {"acao": "concluir", "feitas": [
            {"etapa": 1, "evidencia": "vi"}, {"etapa": 2, "evidencia": "vi"}]})
        self.assertEqual(self.motor.plano.pendentes, ["c"])

    def test_esforco_muda_so_no_turbo(self):
        cerebro = claude_sdk.CerebroClaude(self.config)
        opcoes = {}
        for v in VELOCIDADES:
            self.motor.velocidade = v
            opcoes[v] = cerebro._opcoes(self.motor)
        self.assertEqual([opcoes[v].effort for v in (PRECISO, EQUILIBRADO, TURBO)],
                         [self.config.esforco, self.config.esforco, "low"])
        self.assertEqual(len({tuple(o.allowed_tools) for o in opcoes.values()}), 1)


class TestOcr(unittest.TestCase):
    def test_le_botoes(self):
        tela = Image.new("RGB", (900, 120), "white")
        d = ImageDraw.Draw(tela)
        for x, nome in ((20, "Duplicar"), (320, "Publicar"), (620, "Excluir")):
            d.rounded_rectangle((x, 30, x + 200, 80), 6, fill="#0a78be")
            d.text((x + 100, 55), nome, fill="white", font_size=22, anchor="mm")
        try:
            lidos = {t.texto: t.caixa for t in LeitorDeTexto().ler(tela)}
        except (OcrIndisponivel, OSError) as e:
            self.skipTest(str(e))
        self.assertEqual(set(lidos), {"Duplicar", "Publicar", "Excluir"})
        x, y, w, h = lidos["Publicar"]
        self.assertTrue(320 < x + w / 2 < 520 and 30 < y + h / 2 < 80)


class TestInterface(_Ponte):
    def test_velocidade_vale_na_proxima_mensagem_e_fica_guardada(self):
        self.assertEqual(self.ponte.iniciar()["velocidade"], EQUILIBRADO)
        self.ponte.escolher_velocidade(TURBO)
        self.mandar("oi")
        self.assertEqual(self.cerebro.motores[-1].velocidade, TURBO)
        self.ponte.preferir("painel", True)
        self.assertEqual(json.loads((self.pasta / "interface.json").read_text("utf-8"))["velocidade"], TURBO)
        self.sessao.velocidade = EQUILIBRADO
        outra = Ponte(self.sessao, self.config, conversas=self.pasta / "conversas",
                      preferencias=self.pasta / "interface.json")
        self.assertEqual(outra.iniciar()["velocidade"], TURBO)
        with self.assertRaises(ValueError):
            self.ponte.escolher_velocidade("outra")

    def test_nao_troca_durante_a_tarefa(self):
        self.ponte.enviar("esperar", [])
        with self.assertRaises(ValueError):
            self.ponte.escolher_velocidade(TURBO)
        self.ponte.parar()
        self.ate(lambda: self.eventos("pronto"))


for _n in [n for n in dir(_Ponte) if n.startswith("test_")]:
    setattr(TestInterface, _n, None)
del _Ponte


class TestAbrirAplicativoDaLoja(unittest.TestCase):
    def test_espera_a_janela_definitiva_mesmo_quando_demora(self):
        from agente.executores.base import Aplicativo, Janela
        from agente.sistema.windows import aplicativos

        provisoria = Janela(1, "Calculadora", "calculatorapp.exe", classe="Windows.UI.Core.CoreWindow", pid=10)
        sobra = Janela(3, "Calculadora", "calculatorapp.exe", classe="Windows.UI.Core.CoreWindow", pid=30)
        definitiva = Janela(2, "Calculadora", "calculatorapp.exe", classe="ApplicationFrameWindow", pid=20)
        relogio = [0.0]

        class Aberto(aplicativos.Aplicativos):
            focada = None

            def _listar(self):
                return [sobra, *([] if relogio[0] < 1 else [provisoria] if relogio[0] < 8 else [definitiva])]

            def _pertence(self, janela, app):
                return True

            def focar(self, janela):
                self.focada = janela

        with mock.patch.object(aplicativos.time, "monotonic", lambda: relogio[0]), \
                mock.patch.object(aplicativos.time, "sleep", lambda s: relogio.__setitem__(0, relogio[0] + s)), \
                mock.patch.object(aplicativos, "fantasma", lambda id: id == 3), \
                mock.patch.object(aplicativos.subprocess, "Popen"):
            e = Aberto()
            self.assertEqual(e.abrir_aplicativo(Aplicativo("x!App", "Calculadora"), lambda: None), definitiva)
            self.assertEqual(e.focada, definitiva)


if __name__ == "__main__":
    unittest.main()
