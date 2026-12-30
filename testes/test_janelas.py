"""Várias janelas do mesmo programa, com computador simulado.

Rodar: .venv\\Scripts\\python -m unittest -b testes.test_janelas
"""
import unittest
from dataclasses import replace

from agente.executores.base import Janela
from agente.parada import ExecucaoParada
from agente.permissoes import PERMITIDO, Permissoes
from testes.test_motor import CHROME_AGENTE, NOTEPAD
from testes.test_permissoes import ComPerguntas

TITULO = "Painel - SunBrowser"
P62 = Janela(62, TITULO, "sunbrowser.exe", False, "Chrome_WidgetWin_1", 1062, 62, "Sun.a62.Default", "62")
P63 = Janela(63, TITULO, "sunbrowser.exe", False, "Chrome_WidgetWin_1", 1063, 63, "Sun.a63.Default", "63", True)
P53 = Janela(53, "Gerenciador de Anúncios - SunBrowser", "sunbrowser.exe", False, "Chrome_WidgetWin_1", 1053, 53,
             "Sun.a53.Default", "53")
DOC1 = Janela(71, "Um.docx - Word", "winword.exe", pid=700, dono=71)
DOC2 = Janela(72, "Dois.docx - Word", "winword.exe", pid=700, dono=72)


class ComJanelas(ComPerguntas):
    def setUp(self):
        super().setUp()
        self.ex.janelas = [NOTEPAD, CHROME_AGENTE, P62, P63, P53, DOC1, DOC2]
        self.perm.liberar("sites", "banco.com", PERMITIDO, sempre=False)

    def liberar(self, *janelas):
        for j in janelas:
            self.perm.liberar("janelas", f"{j.processo}|{j.pid}:{j.id}", j.titulo, sempre=False)

    def focar(self, j):
        texto = self.ok("focar_janela", janela=j.id)
        self.ex.sob_mouse = j
        return texto


class TestLista(ComJanelas):
    def test_cada_janela_aparece_com_identidade_propria(self):
        texto = self.ok("listar_janelas")
        for j in (P62, P63, P53, DOC1, DOC2):
            linha = next(l for l in texto.splitlines() if f"id {j.id} " in l)
            self.assertIn(f"PID {j.pid}", linha)
            self.assertIn(j.titulo, linha)
        self.assertIn("perfil 63", texto)
        self.assertIn("minimizada", texto)

    def test_titulo_bloqueado_aparece_com_o_motivo(self):
        """A causa do defeito: estas janelas sumiam da lista sem explicação."""
        pagar = replace(P53, titulo="Finalizar compra - SunBrowser")
        self.ex.janelas[self.ex.janelas.index(P53)] = pagar
        self.liberar(pagar)
        linha = next(l for l in self.ok("listar_janelas").splitlines() if "id 53 " in l)
        self.assertIn("finalizar compra", linha)
        self.assertIn("Não é possível ler nem agir", self.focar(pagar))
        self.assertEqual(self.ex.ativa.id, 53)
        self.bloqueia("ver_elementos")
        self.bloqueia("digitar", texto="x")
        self.bloqueia("clicar", x=100, y=100)

    def test_lista_muda_durante_a_execucao(self):
        self.ex.janelas.remove(P62)
        self.ex.janelas.append(replace(P62, id=99, dono=99, pid=1099, rotulo="99", perfil="Sun.a99.Default"))
        texto = self.ok("listar_janelas")
        self.assertNotIn("id 62 ", texto)
        self.assertIn("perfil 99", texto)

    def test_titulo_de_janela_unica_sem_acesso_segue_privado(self):
        self.ex.janelas.append(Janela(80, "Conversa privada", "telegram.exe", pid=8, dono=80))
        self.assertNotIn("Conversa privada", self.ok("listar_janelas"))


class TestAutorizacao(ComJanelas):
    def test_uma_janela_nao_libera_as_outras(self):
        self.respostas = ["Só esta janela"]
        self.ok("pedir_acesso", janela=62, motivo="t")
        self.assertIn("perfil 62", self.feitas[0][0])
        self.focar(P62)
        self.bloqueia("focar_janela", janela=63)
        self.ex.ativa = self.ex.sob_mouse = P63  # nem por estar na frente
        self.motor._trabalho = None
        self.bloqueia("digitar", texto="x")

    def test_pedir_pelo_programa_com_varias_janelas_exige_escolha(self):
        texto = self.bloqueia("pedir_acesso", processo="sunbrowser.exe", motivo="t")
        self.assertIn("3 janelas", texto)
        self.assertEqual(self.feitas, [])

    def test_perfil_sempre_sobrevive_a_fechar_e_reabrir(self):
        self.perm = Permissoes(self.tmp / "p.json")
        self.motor = self.novo_motor()
        self.respostas = ["Sempre este perfil"]
        self.ok("pedir_acesso", janela=62, motivo="t")
        self.perm = Permissoes(self.tmp / "p.json")
        pol = self.novo_motor().politica
        self.assertTrue(pol.autorizada(replace(P62, id=500, dono=500, pid=5000)))
        self.assertFalse(pol.autorizada(P63))

    def test_programa_sem_perfil_nao_oferece_sempre(self):
        self.respostas = ["Só esta janela"]
        self.ok("pedir_acesso", janela=71, motivo="t")
        self.assertEqual(self.feitas[0][1], ("Só esta janela", "Todas do programa"))
        self.bloqueia("focar_janela", janela=72)
        self.assertTrue(self.motor.politica.autorizada(Janela(75, "Salvar como", "winword.exe", False, "#32770", 700, 71)))

    def test_numero_de_janela_reaproveitado_nao_herda(self):
        self.liberar(P62)
        self.assertFalse(self.motor.politica.autorizada(replace(P62, pid=9999)))

    def test_permissao_do_programa_continua_valendo(self):
        self.perm.liberar("aplicativos", "winword.exe", "Word", sempre=True)
        self.focar(DOC1)
        self.focar(DOC2)
        self.assertEqual(self.feitas, [])

    def test_proibidos_continuam(self):
        self.ex.janelas.append(Janela(90, "AdsPower", "adspower global.exe", pid=9, dono=90))
        self.bloqueia("pedir_acesso", janela=90, motivo="t")
        self.assertEqual(self.feitas, [])

    def test_site_bloqueado_vale_na_janela_autorizada(self):
        self.liberar(P62)
        self.ex.endereco = "https://www.facebook.com/x"
        self.assertIn("Não é possível ler nem agir", self.focar(P62))
        self.bloqueia("ver_elementos")
        self.assertEqual(len(self.feitas), 1)  # site com aviso: pergunta uma vez por tarefa

    def test_gerenciador_de_anuncios_funciona_com_uma_so_autorizacao(self):
        """Liberar o site não bastava: o título da página continuava bloqueado."""
        self.liberar(P53)
        self.ex.endereco = "https://adsmanager.facebook.com/adsmanager/manage/campaigns"
        self.respostas = ["Nesta conversa"]
        self.assertNotIn("Não é possível", self.focar(P53))
        self.assertIn("termos da Meta", self.feitas[0][0])
        self.assertFalse(self.agir(("preencher", "Nome", "tste")).erro)
        self.ex.endereco = "https://business.facebook.com/latest"
        self.motor._urls.clear()
        self.ok("ver_elementos")
        self.assertEqual(len(self.feitas), 1)
        self.agir(("clicar", "Publicar"))  # publicar continua perguntado, sem "Sempre"
        self.assertEqual(self.feitas[-1][1], ("Só desta vez",))
        self.assertFalse([f for f in self.ex.feito if f[:3] == ("clicar", 240, 215)])


class TestAlternancia(ComJanelas):
    def setUp(self):
        super().setUp()
        self.liberar(P62, P63, DOC1, DOC2)

    def test_alterna_pelo_id_e_pelo_perfil(self):
        for j in (P62, P63, P62):
            self.assertIn(f"perfil {j.rotulo}", self.focar(j))
            self.assertEqual(self.ex.ativa.id, j.id)
        self.ok("focar_janela", titulo="63")
        self.assertEqual(self.ex.ativa.id, 63)

    def test_titulos_iguais_nao_sao_adivinhados(self):
        texto = self.bloqueia("focar_janela", titulo="Painel")
        self.assertIn("id 62", texto)
        self.assertIn("id 63", texto)

    def test_outro_perfil_na_frente_nao_recebe_a_acao(self):
        """Antes, qualquer janela do mesmo executável era aceita como a mesma."""
        self.focar(P62)
        self.ex.ativa = P63
        self.assertFalse(self.agir(("preencher", "Nome", "x")).erro)
        self.assertEqual(self.ex.ativa.id, 62)
        self.assertIn(("focar", 62), self.ex.feito[1:])

    def test_outro_documento_do_mesmo_processo_tambem_nao(self):
        self.focar(DOC1)
        self.ex.ativa = DOC2
        self.ok("ver_elementos")
        self.assertEqual(self.ex.ativa.id, 71)

    def test_clique_em_ponto_de_outra_janela(self):
        self.focar(P62)
        self.ex.sob_mouse = P63
        self.assertIn("outra janela", self.bloqueia("clicar", x=100, y=100))
        self.bloqueia("rolar", x=100, y=100, direcao="baixo")

    def test_troca_no_meio_da_digitacao(self):
        self.focar(P62)
        self.ex.ao_digitar = lambda: setattr(self.ex, "ativa", P63)
        self.assertTrue(self.motor.executar("digitar", {"texto": "abcdef"}).erro)
        self.assertEqual(sum(f[0] == "tecla" for f in self.ex.feito), 1)

    def test_janela_fechada_nao_passa_a_vez_para_outra(self):
        self.focar(P62)
        self.ex.janelas.remove(P62)
        self.ex.ativa = P63
        self.assertIn("foi fechada", self.bloqueia("digitar", texto="x"))
        self.focar(P63)
        self.ok("ver_elementos")

    def test_dialogo_e_janela_nova_da_propria_janela_sao_aceitos(self):
        self.focar(DOC1)
        self.ex.ativa = Janela(75, "Salvar como", "winword.exe", False, "#32770", 700, 71)
        self.ok("ver_elementos")
        nova = Janela(76, "Documento novo", "winword.exe", pid=700, dono=76)
        self.ex.janelas.append(nova)
        self.perm.liberar("aplicativos", "winword.exe", "Word", sempre=False)
        self.ex.ativa = nova
        self.ok("ver_elementos")
        self.ex.janelas.remove(nova)
        self.ex.ativa = DOC1  # fechou a nova: volta à que a abriu
        self.ok("ver_elementos")
        self.assertNotIn(("focar", 71), self.ex.feito[1:])

    def test_elemento_de_um_perfil_nao_e_procurado_no_outro(self):
        self.focar(P62)
        self.ex.tela[99] = replace(self.ex.tela.pop(11), id=99)
        self.focar(P63)
        self.ex.tela[98] = replace(self.ex.tela.pop(99), id=98)
        self.assertIn("não existe", self.agir(("clicar", 11)).texto)

    def test_foco_nao_confirmado_e_erro(self):
        self.ex.focar = lambda j: None
        self.assertIn("não ficou em primeiro plano", self.bloqueia("focar_janela", janela=62))

    def test_nunca_fecha_janelas(self):
        for j in (P62, P63, DOC1, DOC2):
            self.focar(j)
        self.assertFalse([f for f in self.ex.feito if f[0] == "teclas"])

    def test_parada_impede_a_troca(self):
        self.parada.acionar("teste")
        with self.assertRaises(ExecucaoParada):
            self.motor.executar("focar_janela", {"janela": 62})
        self.assertEqual(self.ex.feito, [])


if __name__ == "__main__":
    unittest.main()
