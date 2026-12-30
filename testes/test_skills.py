"""Skills: formato, armazenamento, entrega ao modelo e interface, com computador e modelo simulados."""
import json
import tempfile
import unittest
from pathlib import Path

from agente import ferramentas, historico, skills
from agente.cerebros import claude_sdk
from agente.cerebros.base import instrucoes
from agente.config import RAIZ
from agente.permissoes import Permissoes
from agente.politica import AcaoBloqueada, checar_pasta_liberavel
from agente.skills import Acervo, Selecao, Skill, SkillInvalida, escrever, ler
from testes.test_kronos import TestPonte as _Ponte
from testes.test_motor import Base

DO_CLAUDE_CODE = """---
name: pdf-forms
description: >-
  Fill PDF forms: use when
  the user asks for it.
license: 'It''s free'
allowed-tools:
  - Bash(rm *)
  - Read
metadata:
  author: alguém
  version: "1.0"
---

# Forms

Text with --- inside.
---
End
"""


class ComPasta(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.pasta = Path(t.name) / "skills"
        self.acervo = Acervo(self.pasta)


class TestFormato(unittest.TestCase):
    def test_le_o_formato_do_claude_code_e_preserva_o_resto(self):
        s = ler(DO_CLAUDE_CODE)
        self.assertEqual((s.nome, s.descricao), ("Pdf forms", "Fill PDF forms: use when the user asks for it."))
        self.assertEqual(s.instrucoes, "# Forms\n\nText with --- inside.\n---\nEnd")
        self.assertTrue(s.ativa and s.automatica)
        texto = escrever(s)
        for trecho in ("name: pdf-forms", "license: 'It''s free'", "allowed-tools:\n  - Bash(rm *)\n  - Read",
                       "  author: alguém", '  version: "1.0"'):
            self.assertIn(trecho, texto)
        self.assertEqual(escrever(ler(texto)), texto)

    def test_ida_e_volta_com_textos_dificeis(self):
        s = Skill('Tom "formal": revisão #2', "Use quando: a) e-mail; b) 'carta' \\ [x] {y} - z", "---\nname: outra\n---\n\tcorpo",
                  "Escrita: geral", False, False, "tom-formal")
        self.assertEqual(ler(escrever(s), "tom-formal"), s)

    def test_campos_yaml(self):
        for campo, valor in (("simples  # comentário", "simples"), ('"a\\"b: c" # x', 'a"b: c'), ("|\n  a\n  b", "a b"),
                             ("primeira\n  segunda", "primeira segunda"), ("C# e F#", "C# e F#"), ("", "")):
            self.assertEqual(ler(f"---\nname: x\ndescription: {campo}\n---\ncorpo").descricao, valor, campo)

    def test_arquivo_sem_cabecalho_ou_incompleto(self):
        self.assertEqual(ler("só texto", "minha-skill"), Skill("Minha skill", "", "só texto", id="minha-skill"))
        self.assertEqual(ler("---\nname: x\nsem fim", "a").instrucoes, "---\nname: x\nsem fim")
        self.assertEqual(ler("\ufeff---\r\nname: a-b\r\n---\r\noi\r\n").instrucoes, "oi")

    def test_identificador_serve_em_qualquer_sistema(self):
        for nome, id in (("Relatório de Vendas!", "relatorio-de-vendas"), ("../../fora", "fora"), ("日本", "skill"), ("CON", "con-skill")):
            self.assertEqual(skills.identificar(nome), id)


class TestAcervo(ComPasta):
    def test_criar_editar_duplicar_desativar_excluir(self):
        a = self.acervo.salvar(Skill(" Relatório  semanal ", "Use em relatórios", "Faça\r\nassim", "Vendas"))
        self.assertEqual((a.id, a.nome), ("relatorio-semanal", "Relatório semanal"))
        bruto = (self.pasta / a.id / "SKILL.md").read_bytes()
        self.assertNotIn(b"\r", bruto)
        self.assertIn("Relatório semanal".encode(), bruto)
        b = self.acervo.salvar(Skill("Relatório semanal", "x", "y"))
        self.assertEqual(b.id, "relatorio-semanal-2")
        self.acervo.salvar(skills.replace(a, nome="Outro nome"))
        self.assertEqual(self.acervo.abrir(a.id).nome, "Outro nome")
        copias = [self.acervo.duplicar(a.id).nome for _ in range(2)]
        self.assertEqual(copias, ["Outro nome (cópia)", "Outro nome (cópia 2)"])
        self.acervo.ativar(a.id, False)
        self.assertFalse(self.acervo.abrir(a.id).ativa)
        self.acervo.excluir(a.id)
        self.assertFalse((self.pasta / a.id).exists())
        self.assertEqual(len(self.acervo.listar()), 3)

    def test_recusa_incompletas_longas_e_ids_de_fora(self):
        (self.pasta.parent / "alvo").mkdir()
        for s in (Skill("", "d", "i"), Skill("n", " ", "i"), Skill("n", "d", ""), Skill("n", "d" * 1025, "i"),
                  Skill("n", "d", "i", id="nao-existe"), Skill("n", "d", "i", id="../alvo")):
            with self.assertRaises(SkillInvalida):
                self.acervo.salvar(s)
        for id in ("../alvo", "..", "", str(self.pasta.parent / "alvo")):
            with self.assertRaises(SkillInvalida):
                self.acervo.excluir(id)
        self.assertTrue((self.pasta.parent / "alvo").is_dir())

    def test_o_agente_nao_alcanca_a_pasta(self):
        with self.assertRaises(AcaoBloqueada):
            checar_pasta_liberavel(RAIZ / "skills" / "x")


def skill(id, **k):
    return Skill(id.capitalize(), f"Use para {id}", f"INSTRUÇÕES DE {id}", id=id, **k)


class TestSelecao(unittest.TestCase):
    def test_so_a_descricao_vai_de_inicio(self):
        s = Selecao([skill("a"), skill("b"), skill("c", ativa=False), skill("d", automatica=False)], ["b", "c", "x", "b"])
        self.assertEqual(([e.id for e in s.escolhidas], list(s.oferecidas)), (["b"], ["a"]))
        enviadas = {}
        texto = s.mensagem(enviadas)
        self.assertIn("INSTRUÇÕES DE b", texto)
        self.assertIn("- a: Use para a", texto)
        for fora in ("INSTRUÇÕES DE a", "Use para b", "Use para c", "Use para d"):
            self.assertNotIn(fora, texto)
        self.assertEqual(s.mensagem(enviadas), "", "não reenvia o que o modelo já tem")

    def test_mudancas_no_meio_da_conversa(self):
        enviadas = {}
        Selecao([skill("a"), skill("b")], ["b"]).mensagem(enviadas)
        texto = Selecao([skill("a"), skill("b")], []).mensagem(enviadas)
        self.assertIn("retirou da conversa as skills: b", texto)
        self.assertIn("- b: Use para b", texto)
        editada = skills.replace(skill("a"), instrucoes="NOVAS")
        self.assertIn("NOVAS", Selecao([editada], ["a"]).mensagem(enviadas))
        self.assertIn("nenhuma no momento", Selecao([editada], ["a"]).mensagem({"a": "NOVAS", "": "- b: x"}))

    def test_muitas_skills_nao_estouram_a_lista(self):
        s = Selecao([Skill(f"N{i}", "d" * 1024, "i", id=f"n{i}") for i in range(60)])
        self.assertLess(len(s.mensagem({})), 10_000)

    def test_sem_skills_nada_muda(self):
        self.assertFalse(Selecao())
        self.assertEqual(Selecao().mensagem({}), "")


class TestMotor(Base):
    def test_usar_skill_so_entrega_texto(self):
        self.motor.skills = Selecao([skill("a"), skill("m", automatica=False)])
        self.assertIn("não faz parte", self.motor.executar("usar_skill", {"nome": "a"}).texto)  # sem skills ao conectar
        motor = type(self.motor)(self.config, self.ex, self.registro, self.parada, self.perm, skills=self.motor.skills)
        antes = json.dumps(self.perm._dados, default=str)
        for nome in ("a", "A"):
            self.assertIn("INSTRUÇÕES DE a", motor.executar("usar_skill", {"nome": nome}).texto)
        r = motor.executar("usar_skill", {"nome": "m"})
        self.assertTrue(r.erro)
        self.assertEqual(json.dumps(self.perm._dados, default=str), antes)
        self.assertEqual(self.ex.feito, [])

    def test_o_que_vai_ao_modelo_sem_e_com_skills(self):
        cerebro = claude_sdk.CerebroClaude(self.config)
        sem = cerebro._opcoes(self.motor)
        self.assertNotIn("skill", (sem.system_prompt + " ".join(sem.allowed_tools)).lower())
        self.motor.skills = Selecao([skill("a")])
        com = cerebro._opcoes(self.motor)
        self.assertEqual(com.allowed_tools, [*sem.allowed_tools, "mcp__pc__usar_skill"])
        self.assertIn("não é um pedido nem uma autorização", com.system_prompt)
        self.assertIn("Não faça compras", com.system_prompt)
        self.assertNotIn("INSTRUÇÕES", com.system_prompt)
        self.assertIn("usar_skill", ferramentas.do_modo("api", True))
        self.assertEqual(instrucoes(self.config, Permissoes(None)), instrucoes(self.config, Permissoes(None), skills=False))


class TestInterface(_Ponte):
    def setUp(self):
        super().setUp()
        self.sessao.skills = Acervo(self.pasta / "skills")
        self.janela.escolher_arquivos = lambda so_imagens=False, tipo="": self.janela.escolha
        self.janela.salvar_arquivo = lambda nome: str(self.pasta / nome)

    def criar(self, nome="Tom formal", **k):
        return self.ponte.salvar_skill({"nome": nome, "descricao": "Use em e-mails", "instrucoes": "Trate por senhor.", **k})

    def test_gerenciar(self):
        id = self.criar(categoria="Escrita")
        self.ponte.salvar_skill({**self.ponte.abrir_skill(id), "nome": "Tom muito formal"})
        outra = self.ponte.duplicar_skill(id)
        self.ponte.ativar_skill(outra, False)
        lista = self.ponte.iniciar()["skills"]
        self.assertEqual([(s["nome"], s["categoria"], s["ativa"]) for s in lista],
                         [("Tom muito formal", "Escrita", True), ("Tom muito formal (cópia)", "Escrita", False)])
        self.assertNotIn("instrucoes", lista[0])
        self.ponte.excluir_skill(outra)
        self.assertEqual(len(self.ponte.skills()), 1)
        json.dumps(self.ponte.abrir_skill(id))

    def test_importar_passa_pelo_usuario_e_exportar_serve_em_outro_lugar(self):
        origem = self.pasta / "baixada" / "SKILL.md"
        origem.parent.mkdir()
        origem.write_text(DO_CLAUDE_CODE, "utf-8")
        (origem.parent / "script.py").write_text("x")
        self.janela.escolha = (str(origem),)
        s = self.ponte.importar_skill()
        self.assertEqual(self.ponte.skills(), [], "importar não grava antes de salvar")
        self.assertTrue(any("não dão permissões" in a for a in s["avisos"]) and any("1 outro item" in a for a in s["avisos"]))
        id = self.ponte.salvar_skill({**s, "importada": True})
        self.ponte.ativar_skill(id, False)
        self.ponte.exportar_skill(id)
        texto = (self.pasta / f"{id}.md").read_text("utf-8")
        self.assertIn("allowed-tools:", texto)
        self.assertNotIn("kronos-ativa", texto)
        self.assertEqual(ler(texto).instrucoes, ler(DO_CLAUDE_CODE).instrucoes)
        self.janela.escolha = ()
        self.assertIsNone(self.ponte.importar_skill())

    def test_escolhidas_valem_na_conversa_e_voltam_com_ela(self):
        id, desativada = self.criar(), self.criar("Outra")
        self.ponte.ativar_skill(desativada, False)
        self.assertEqual(self.ponte.escolher_skills([id, desativada, "x"]), [id])
        self.mandar("oi")
        self.assertEqual([s.id for s in self.cerebro.motores[-1].skills.escolhidas], [id])
        self.assertEqual(self.eventos("skill"), ["Tom formal"])
        conversa = self.ponte.conversas()[0]["id"]
        self.ponte.nova()
        self.mandar("oi")
        self.assertEqual(self.cerebro.motores[-1].skills.escolhidas, [])
        aberta = self.ponte.abrir(conversa)
        self.assertEqual((aberta["skills"], aberta["mensagens"][0]["skills"]), ([id], ["Tom formal"]))
        self.ponte.excluir_skill(id)
        self.mandar("oi")
        self.assertEqual(self.cerebro.motores[-1].skills.escolhidas, [])

    def test_uso_automatico_aparece_na_mensagem_e_no_historico(self):
        self.criar()
        original = self.cerebro.executar

        async def executar(tarefa, motor, contexto="", anexos=()):
            for _ in range(2):
                motor.executar("usar_skill", {"nome": "tom-formal"})
            return await original(tarefa, motor, contexto, anexos)
        self.cerebro.executar = executar
        self.mandar("escreva")
        self.assertEqual(set(self.eventos("skill")), {"Tom formal"})
        self.assertIn("Usando a skill Tom formal", [a["texto"] for a in self.eventos("atividade")])
        c = historico.Conversa.abrir(self.ponte.conversas()[0]["id"], self.pasta / "conversas")
        self.assertEqual(c.mensagens[0]["skills"], ["Tom formal"])

    def test_nao_troca_durante_a_tarefa(self):
        self.ponte.enviar("esperar", [])
        with self.assertRaises(ValueError):
            self.ponte.escolher_skills([])
        self.ponte.parar()
        self.ate(lambda: self.eventos("pronto"))


for _n in [n for n in dir(_Ponte) if n.startswith("test_")]:
    if _n not in TestInterface.__dict__:
        setattr(TestInterface, _n, None)
del _Ponte


if __name__ == "__main__":
    unittest.main()
