"""Seleção de vários arquivos no diálogo do sistema, com computador simulado."""
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from agente.executores.base import Elemento
from testes.test_motor import DIALOGO, PASTA, Base


class TestEscolherArquivos(Base):
    def setUp(self):
        super().setUp()
        pasta = tempfile.TemporaryDirectory(dir=PASTA, prefix="_teste mídias ")
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        self.arquivos = []
        for i in range(11):
            a = self.pasta / f"CTV {i:02}.png"
            a.write_bytes(b"x" * (i + 1))
            self.arquivos.append(str(a))
        self.entregues, self.entradas, self.de_uma_vez, self.varios, self.abre_pasta = [], [], True, True, True
        self.ex.dialogo_aceita_varios = lambda j: self.varios
        self.ex.escrever_campo = self._escrever
        original = self.ex.pressionar

        def pressionar(teclas):
            original(teclas)
            valor = self.ex.tela[10].valor
            if teclas == ["enter"] and Path(valor).is_dir():
                self.entradas.append(valor)
                if self.abre_pasta:
                    self.ex.tela[10] = replace(self.ex.tela[10], valor="")
            elif teclas == ["enter"]:
                self.entregues.append(self.ex.tela[10].valor)
                self.ex.janelas = [j for j in self.ex.janelas if j != DIALOGO]
        self.ex.pressionar = pressionar
        self.abrir()

    def _escrever(self, id, texto):
        if self.de_uma_vez:
            self.ex.tela[id] = replace(self.ex.tela[id], valor=texto)
        return self.de_uma_vez

    def abrir(self):
        self.ex.ativa = self.ex.sob_mouse = DIALOGO
        self.ex.janelas = [*self.ex.janelas, DIALOGO]
        self.ex.tela[10] = replace(self.ex.tela[10], valor="")
        self.motor._trabalho = None

    def escolher(self, caminhos, **k):
        return self.motor.executar("escolher_arquivos", {"caminhos": caminhos, **k})

    def nomes(self, i=-1):
        return [p.rsplit("\\", 1)[-1] for p in self.entregues[i].strip('"').split('" "')]

    def test_todos_de_uma_vez_com_uma_confirmacao(self):
        r = self.escolher(self.arquivos)
        self.assertFalse(r.erro, r.texto)
        self.assertEqual(len(self.entregues), 1)
        self.assertEqual(len(self.nomes()), 11)
        self.assertNotIn("PENDENTES", r.texto)

    def test_limite_divide_em_dois_lotes_sem_repetir(self):
        r = self.escolher(self.arquivos, limite=10)
        self.assertEqual(len(self.nomes()), 10)
        self.assertIn("PENDENTES 1", r.texto)
        self.assertIn("CTV 10.png", r.texto)
        self.abrir()
        r = self.escolher(self.arquivos, limite=10)  # mesmo mandando todos de novo
        self.assertEqual(self.nomes(), ["CTV 10.png"])
        self.assertIn("não repetidos", r.texto)
        self.assertNotIn("PENDENTES", r.texto)

    def test_reenvio_so_dos_ja_enviados_avisa(self):
        self.escolher(self.arquivos[:2])
        self.abrir()
        r = self.escolher(self.arquivos[:2])
        self.assertEqual(len(self.nomes()), 2)
        self.assertIn("já tinham sido enviados", r.texto)

    def test_repetidos_no_pedido_e_conteudo_igual(self):
        copia = self.pasta / "copia.png"
        copia.write_bytes(b"xx")
        r = self.escolher([self.arquivos[1], self.arquivos[1].upper(), str(copia)])
        self.assertEqual(len(self.nomes()), 2)
        self.assertIn("repetido", r.texto)
        self.assertIn("conteúdo idêntico", r.texto)

    def test_dialogo_de_um_arquivo_so(self):
        self.varios = False
        r = self.escolher(self.arquivos[:3])
        self.assertEqual(len(self.entregues), 1)
        self.assertTrue(self.entregues[0].endswith("CTV 00.png"))
        self.assertIn("um arquivo por vez", r.texto)
        self.assertIn("PENDENTES 2", r.texto)

    def test_campo_atrasado_nao_e_tratado_como_erro(self):
        """Como no uso real: as letras aparecem no campo bem depois de digitadas."""
        self.de_uma_vez = False
        leituras = [0]
        atualizar = self.ex.atualizar

        def atrasado(id):
            e = atualizar(id)
            if id == 10 and e.valor:
                leituras[0] += 1
                return replace(e, valor=e.valor[:leituras[0] * 8])
            return e
        self.ex.atualizar = atrasado
        r = self.escolher(self.arquivos[:10])
        self.assertFalse(r.erro, r.texto)
        self.assertEqual(len(self.nomes()), 10)
        self.assertEqual(self.entradas, [str(self.pasta)], "digitando, só cabem os nomes")

    def muitos(self, n):
        for i in range(n):
            a = self.pasta / f"{'nome comprido ' * 3}{i:03}.png"
            a.write_bytes(b"%d" % i)
            yield str(a)

    def test_lote_enorme_entra_na_pasta_e_usa_os_nomes(self):
        muitos = list(self.muitos(60))
        r = self.escolher(muitos)
        self.assertFalse(r.erro, r.texto)
        self.assertEqual((self.entradas, len(self.nomes())), ([str(self.pasta)], 60))
        self.assertNotIn("PENDENTES", r.texto)

    def test_o_que_nao_cabe_fica_para_o_proximo_lote(self):
        muitos = list(self.muitos(120))
        r = self.escolher(muitos)
        primeiro = self.nomes()
        self.assertLess(len(self.entregues[0]), 4001)
        self.assertIn(f"PENDENTES {120 - len(primeiro)}", r.texto)
        self.abrir()
        self.escolher(muitos)
        self.assertEqual(primeiro + self.nomes(), [Path(m).name for m in muitos])

    def test_dialogo_que_ja_estava_na_pasta(self):
        self.abre_pasta = False
        muitos = list(self.muitos(60))
        self.ex.tela[50] = Elemento(50, "item", Path(muitos[3]).stem, caixa=(0, 600, 10, 10))
        r = self.escolher(muitos)
        self.assertFalse(r.erro, r.texto)
        self.assertEqual(len(self.nomes()), 60)

    def test_pasta_que_nao_abre_nao_confirma_nada(self):
        self.abre_pasta = False
        r = self.escolher(list(self.muitos(60)))
        self.assertIn("não abriu a pasta", r.texto)
        self.assertEqual(self.entregues, [])

    def test_salvar_sempre_digita(self):
        """O Salvar do Windows ignora o texto posto de uma vez e grava com o nome sugerido."""
        self.ex.dialogo_de_arquivo = lambda j: (self.ex.tela[10], True) if j == DIALOGO else None
        self.ex.escrever_campo = lambda *_: self.fail("não digitou")
        novo = self.pasta / "novo.txt"
        self.ex.ao_digitar = lambda: novo.touch()
        r = self.escolher([str(novo)])
        self.assertFalse(r.erro, r.texto)
        self.assertEqual(self.entregues, [str(novo)])

    def test_campo_que_parou_e_erro_e_nada_e_confirmado(self):
        self.de_uma_vez = False
        atualizar = self.ex.atualizar
        self.ex.atualizar = lambda id: replace(atualizar(id), valor="C:") if id == 10 else atualizar(id)
        r = self.escolher(self.arquivos[:3])
        self.assertTrue(r.erro)
        self.assertIn("não aceitou", r.texto)
        self.assertEqual(self.entregues, [])

    def test_arquivo_proibido_ou_ausente_cancela_o_lote_inteiro(self):
        (self.pasta / "x.exe").write_bytes(b"1")
        for ruim in ("C:\\Windows\\win.ini", str(self.pasta / "x.exe"), str(self.pasta / "nao existe.png")):
            self.assertTrue(self.escolher([*self.arquivos[:2], ruim]).erro)
        self.assertEqual(self.entregues, [])


if __name__ == "__main__":
    unittest.main()
