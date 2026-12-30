"""Teste da interface Kronos AI na janela real do WebView2, com modelo e computador simulados.

Abre a janela, usa os botões pela própria página e fecha. Não gasta a assinatura, não usa o mouse
e não altera as permissões nem as conversas de verdade.

Rodar: .venv\\Scripts\\python -m testes.teste_interface_real [pasta para as fotos]
"""
import asyncio
import json
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

from PIL import Image, ImageGrab

from agente.cerebros import Cerebro, ResultadoTarefa
from agente.config import RAIZ, carregar
from agente.kronos import Ponte, mostrar
from agente.permissoes import Permissoes
from agente.sessao import Sessao
from agente.skills import Acervo
from testes import amostras
from testes.test_janelas import DOC1, P62, P63
from testes.test_kronos import VigiaFalso
from testes.test_motor import ExecutorFalso

RESPOSTA = """Organizei os três arquivos e conferi os totais.

| Cliente | Total |
|---|---|
| Ana Lima | R$ 444,00 |
| Rui Dias | R$ 360,00 |

1. Criei a pasta `pedidos`
2. Movi os **três** arquivos
   - sem substituir nenhum

```python
def total(itens):
    return sum(i.valor for i in itens)  # <b>não é HTML</b>
```

> Nada foi enviado. Veja [a documentação](https://exemplo.com).

<img src=x onerror="document.body.dataset.invadida=1"> <script>document.body.dataset.invadida=1</script>"""


class CerebroDeTeste(Cerebro):
    async def executar(self, tarefa, motor, contexto="", anexos=()):
        agir = lambda nome, args: asyncio.to_thread(motor.executar, nome, args)
        if motor.skills.oferecidas:
            await agir("usar_skill", {"nome": next(iter(motor.skills.oferecidas))})
        await agir("plano", {"acao": "definir", "etapas": ["Ler os pedidos", "Conferir os totais", "Organizar a pasta"]})
        if "publicar" in tarefa:
            await agir("agir", {"passos": [{"acao": "clicar", "alvo": "Publicar"}]})
        elif "esperar" in tarefa:
            await agir("plano", {"acao": "concluir", "etapa": 1, "evidencia": "3 pedidos na lista"})
            await agir("esperar", {"segundos": 15})
        motor.parada.conferir()
        for i in range(0, len(RESPOSTA), 12):
            motor.registro.parcial(RESPOSTA[i:i + 12])
            await asyncio.sleep(0.01)
        motor.registro.evento("agente", RESPOSTA)
        return ResultadoTarefa(True, RESPOSTA)


class Roteiro:
    def __init__(self, web, ponte, executor, fotos):
        self.web, self.ponte, self.ex, self.fotos = web, ponte, executor, fotos
        self.falhas = 0

    def js(self, codigo):
        return self.web._w.evaluate_js(codigo)

    def ate(self, codigo, prazo=8):
        fim = time.monotonic() + prazo
        while not (r := self.js(codigo)):
            assert time.monotonic() < fim, f"não aconteceu: {codigo}"
            time.sleep(0.05)
        return r

    def clicar(self, seletor):
        self.ate(f"!!document.querySelector({json.dumps(seletor)})")
        self.js(f"document.querySelector({json.dumps(seletor)}).click()")

    def clicar_texto(self, texto, onde="body"):
        achar = (f"[...document.querySelectorAll({json.dumps(onde + ' button')})]"
                 f".find(b => b.textContent.trim() === {json.dumps(texto)} && !b.disabled)")
        self.ate(f"!!{achar}")
        self.js(f"{achar}.click()")

    def escrever(self, texto):
        self.js(f"(() => {{ const e = document.getElementById('entrada'); e.value = {json.dumps(texto)};"
                "e.dispatchEvent(new Event('input')); })()")

    def enviar(self, texto):
        self.escrever(texto)
        self.clicar("#enviar")

    def tela(self):
        import ctypes
        from ctypes import wintypes
        time.sleep(0.45)
        r = wintypes.RECT()
        ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(self.web.id), 9, ctypes.byref(r), 16)
        return ImageGrab.grab((r.left, r.top, r.right, r.bottom), all_screens=True)

    def foto(self, nome):
        if self.fotos:
            self.tela().save(self.fotos / f"{nome}.png")

    def conferir_desenho(self):
        """A janela já voltou toda preta depois de minimizar e restaurar depressa."""
        tela = self.tela()
        claro = tela.crop((0, 70, *tela.size)).convert("L").getextrema()[1]
        assert claro > 200, f"a janela voltou sem conteúdo (brilho {claro})"

    # --- etapas

    def inicio(self):
        self.ate("document.body.dataset.pronta === 'sim'")
        assert self.js("document.fonts.check('15px Inter')"), "a fonte Inter não carregou"
        assert self.js("getComputedStyle(document.body).backgroundColor") == "rgb(0, 0, 0)"
        self.ate("document.getElementById('conexao').dataset.situacao === 'conectado'")
        assert self.js("document.getElementById('enviar').disabled")
        antes = self.js("document.getElementById('ponteiro').getAttribute('transform')")
        self.ate(f"document.getElementById('ponteiro').getAttribute('transform') !== {json.dumps(antes)}", 2)
        self.foto("1_inicio")

    def menus(self):
        self.clicar("#modo")
        assert self.js("[...document.querySelectorAll('.menu button')].map(b => b.disabled)") == [False, True]
        self.foto("2_modo")
        self.clicar("#modo")
        self.clicar("#execucao")
        self.foto("2_execucao")
        self.js("document.querySelectorAll('.menu button')[1].click()")
        self.ate("document.getElementById('execucao').textContent === 'API da Meta'")
        assert self.ponte._sessao.modo == "api"
        self.clicar("#execucao")
        self.js("document.querySelectorAll('.menu button')[0].click()")
        self.ate("document.getElementById('execucao').textContent === 'Controle visual'")
        assert self.ponte._sessao.modo == "visual"
        self.clicar("#velocidade")
        self.foto("2_velocidade")
        self.js("document.querySelectorAll('.menu button')[2].click()")
        self.ate("document.getElementById('velocidade').textContent === 'Turbo'")
        assert self.ponte._sessao.velocidade == "turbo"
        self.clicar("#modelo")
        self.ate("document.querySelectorAll('.menu button').length === 2")
        self.clicar("#modelo")
        assert not self.js("!!document.querySelector('.menu')")

    def conversa(self):
        self.enviar("Organize os pedidos e confira os totais")
        self.ate("!document.getElementById('parar').hidden")
        self.ate("!!document.querySelector('.msg.md')")  # começou a aparecer
        ao_vivo = self.js("document.querySelector('.msg.md').textContent.length")
        self.ate("!!document.querySelector('.resumo')")
        assert ao_vivo < self.js("document.querySelector('.msg.md').textContent.length"), "não apareceu aos poucos"
        for s in ("table td", "ol li ul li", ".bloco pre code", "blockquote a", "strong"):
            assert self.js(f"!!document.querySelector('.md {s}')"), f"Markdown sem {s}"
        assert not self.js("!!document.querySelector('.md img, .md script, .bloco b') || !!document.body.dataset.invadida")
        self.ate("document.querySelectorAll('.conversa').length === 1")
        self.foto("3_conversa")

    def pausa_e_interrupcao(self):
        if not self.js("document.body.classList.contains('com-painel')"):
            self.clicar("#abrir-painel")
        self.enviar("esperar um pouco")
        self.ate("document.querySelector('#etapas .feita') && document.querySelector('#etapas .agora')")
        self.clicar("#pausar")
        self.ate("document.getElementById('pausar').textContent === 'Continuar'")
        assert self.js("document.getElementById('parar').getBoundingClientRect().right < document.getElementById('caixa').getBoundingClientRect().right"), "botão fora da caixa"
        self.foto("4_pausado")
        self.clicar("#pausar")
        self.ate("document.getElementById('pausar').textContent === 'Pausar'")
        self.clicar("#parar")
        self.ate("[...document.querySelectorAll('.resumo')].some(r => r.textContent.startsWith('Interrompido'))", 3)
        assert self.js("document.getElementById('parar').hidden && !document.getElementById('enviar').hidden")

    def pergunta(self):
        self.enviar("publicar o formulário")
        self.ate("document.getElementById('dialogo').open")
        assert self.js("document.querySelector('#dialogo .forte').disabled"), "daria para aceitar sem ler"
        assert not self.web.minimizada()
        self.conferir_desenho()
        self.foto("5_pergunta")
        self.clicar_texto("Só desta vez", "#dialogo")
        self.ate("document.querySelectorAll('.resumo').length === 3")
        assert ("clicar", 240, 215, "esquerdo", 1) in self.ex.feito
        assert not self.web.minimizada(), "a janela não voltou no fim"

    def imagem_colada(self):
        self.js("""(() => {
            const c = document.createElement('canvas'); c.width = 900; c.height = 500;
            const x = c.getContext('2d'); x.fillStyle = '#888'; x.fillRect(0, 0, 900, 500);
            x.fillStyle = '#fff'; x.font = '80px Inter'; x.fillText('Imagem colada', 170, 270);
            c.toBlob(b => {
                const d = new DataTransfer(); d.items.add(new File([b], 'image.png', {type: 'image/png'}));
                document.dispatchEvent(new ClipboardEvent('paste', {clipboardData: d, bubbles: true}));
            });
        })()""")
        self.ate("!!document.querySelector('#anexos img')")
        self.escrever("O que mostra esta imagem?\nE o que mais dá para ver nela?")
        self.foto("6_anexo")
        self.clicar("#enviar")
        self.ate("!!document.querySelector('.msg.usuario .miniaturas img')")
        self.ate("document.querySelectorAll('.resumo').length === 4")

    def anexos_e_visor(self):
        pasta = self.arquivos
        escolhidos = [amostras.excel(pasta / "vendas.xlsx"), amostras.word(pasta / "contrato.docx", "Contrato", ["Prazo de 30 dias"]),
                      amostras.imagem(pasta / "foto.webp", ["Uma foto"])]
        self.web.escolher_arquivos = lambda so_imagens=False: escolhidos[2:] if so_imagens else escolhidos[:2]
        self.clicar("#anexar")
        assert self.js("[...document.querySelectorAll('.menu button')].map(b => b.textContent)") == [
            "Anexar imagens", "Anexar arquivos", "Capturar tela inteira", "Capturar janela específica", "Capturar região da tela", "Usar skills"]
        self.foto("6_menu")
        self.clicar_texto("Anexar arquivos", ".menu")
        self.ate("document.querySelectorAll('#anexos .anexo').length === 2")
        self.clicar("#anexar")
        self.clicar_texto("Anexar imagens", ".menu")
        self.ate("document.querySelectorAll('#anexos .anexo').length === 3")
        self.foto("6_varios")
        self.clicar("#anexos .ver")
        self.ate("document.getElementById('visor').open && document.querySelector('#visor pre').textContent.includes('Carla')")
        self.foto("6_planilha")
        self.clicar("#visor .icone")
        self.clicar("#anexos .anexo:nth-child(2) .remover")
        self.ate("document.querySelectorAll('#anexos .anexo').length === 2")
        self.js("""(() => { const d = new DataTransfer(); d.items.add(new File(['a;b\\n1;2'], 'colado.csv', {type: 'text/csv'}));
            document.dispatchEvent(new ClipboardEvent('paste', {clipboardData: d, bubbles: true})); })()""")
        self.ate("document.querySelectorAll('#anexos .anexo').length === 3")
        self.enviar("Compare os arquivos")
        self.ate("document.querySelectorAll('.resumo').length === 5")
        self.js("[...document.querySelectorAll('.msg.usuario .ver img')].at(-1).closest('button').click()")
        self.ate("document.getElementById('visor').open && document.querySelector('#visor img').naturalWidth === 900")
        self.foto("6_visor")
        self.clicar("#visor .imagem img")
        self.ate("document.querySelector('#visor .imagem').classList.contains('real')")
        self.js("document.getElementById('visor').close()")
        self.ate("!document.querySelector('#visor img')")  # não segura a imagem grande na memória
        self.ex.janelas = [P62, P63, DOC1]
        self.clicar("#anexar")
        self.clicar_texto("Capturar janela específica", ".menu")
        self.ate("document.querySelectorAll('#dialogo .janelas button').length === 3")
        self.foto("6_janelas")
        self.clicar_texto("Cancelar", "#dialogo")

    def captura_da_tela(self):
        self.clicar("#anexar")
        self.clicar_texto("Capturar tela inteira", ".menu")
        self.ate("document.querySelectorAll('#anexos .anexo img').length === 1", 12)
        assert not self.web.minimizada(), "a janela não voltou"
        self.conferir_desenho()
        self.clicar("#anexos .remover")
        self.ate("document.getElementById('anexos').hidden")

    def historico(self):
        self.clicar("#nova")
        self.ate("document.body.classList.contains('vazia')")
        self.enviar("segunda conversa")
        self.ate("document.querySelectorAll('.conversa').length === 2 && !!document.querySelector('.resumo')")
        self.js("(() => { const b = document.getElementById('busca'); b.value = 'confira os'; b.dispatchEvent(new Event('input')); })()")
        self.ate("document.querySelectorAll('.conversa').length === 1")
        self.clicar(".conversa button")
        self.ate("document.querySelector('.msg.usuario .texto').textContent.startsWith('Organize')")
        assert self.js("!!document.querySelector('.msg.usuario .miniaturas img')"), "a imagem não voltou no histórico"
        self.clicar(".conversa .icone")
        self.clicar_texto("Excluir", "#dialogo")
        self.ate("document.body.classList.contains('vazia')")
        self.js("(() => { const b = document.getElementById('busca'); b.value = ''; b.dispatchEvent(new Event('input')); })()")
        self.ate("document.querySelectorAll('.conversa').length === 1")

    def preencher(self, id, texto):
        self.js(f"(() => {{ const e = document.getElementById('{id}'); e.value = {json.dumps(texto)};"
                "e.dispatchEvent(new Event('input')); })()")

    def skills(self):
        self.clicar("#abrir-skills")
        self.ate("!!document.querySelector('.sem-skills')")
        self.foto("6_skills_vazio")
        for nome, grupo, descricao, texto in (
                ("Relatório semanal", "Vendas", "Use ao escrever o relatório semanal de vendas ou o resumo da semana.",
                 "# Relatório semanal\n\nEscreva **sempre** nesta ordem:\n\n1. Total da semana\n2. Variação contra a anterior\n"
                 "3. Três destaques\n\n> Valores em reais, com duas casas.\n\n<img src=x onerror=\"document.body.dataset.invadida=1\">"),
                ("Tom formal", "Escrita", "Use em mensagens para clientes e órgãos públicos.", "Trate por senhor ou senhora."),
                ("Nomes de arquivos", "", "Use ao criar ou renomear arquivos.", "Use data no começo: `2026-12-13 nome`.")):
            self.clicar_texto("Nova skill", "#skills")
            self.ate("!!document.getElementById('skill-nome')")
            self.preencher("skill-nome", nome), self.preencher("skill-categoria", grupo)
            self.preencher("skill-descricao", descricao), self.preencher("skill-instrucoes", texto)
            if grupo == "Vendas":
                self.ate("document.querySelectorAll('.previa ol li').length === 3")
                assert not self.js("!!document.querySelector('.previa img') || !!document.body.dataset.invadida")
                self.foto("6_skills_editor")
                self.js("(() => { const t = document.getElementById('skill-instrucoes'); t.focus(); t.setSelectionRange(2, 11); })()")
                self.clicar(".barra-editor button")
                self.ate("document.getElementById('skill-instrucoes').value.startsWith('# **Relatório** semanal')")
            self.clicar_texto("Salvar", "#skills")
            self.ate(f"[...document.querySelectorAll('.skill strong')].some(s => s.textContent === {json.dumps(nome)})")
        assert self.js("[...document.querySelectorAll('#lista-skills h3')].map(h => h.textContent)") == ["Escrita", "Vendas", "Sem categoria"]
        self.foto("6_skills_lista")
        self.preencher("busca-skills", "relatorio")  # sem acento
        self.ate("document.querySelectorAll('.skill').length === 1")
        self.preencher("busca-skills", "")
        acao = lambda id, nome: self.js(f"document.querySelector('[data-id={id}] [title={nome}]').click()")
        acao("tom-formal", "Duplicar")
        self.ate("!!document.querySelector('[data-id=tom-formal-copia]')")
        self.js("document.querySelector('[data-id=tom-formal-copia] .chave').click()")
        self.ate("document.querySelector('[data-id=tom-formal-copia]').classList.contains('inativa')")
        acao("tom-formal-copia", "Excluir")
        self.clicar_texto("Excluir", "#dialogo")
        self.ate("!document.querySelector('[data-id=tom-formal-copia]')")
        # Sair sem salvar pergunta antes.
        self.js("document.querySelector('[data-id=tom-formal] .abrir').click()")
        self.ate("document.getElementById('skill-nome')?.value === 'Tom formal'")
        self.preencher("skill-nome", "Mudei")
        self.clicar("#fechar-skills")
        self.ate("document.getElementById('dialogo').open")
        self.clicar_texto("Cancelar", "#dialogo")
        assert self.js("document.getElementById('skill-nome').value") == "Mudei"
        self.clicar("#fechar-skills")
        self.clicar_texto("Descartar", "#dialogo")
        self.ate("document.getElementById('skills').hidden")
        # Na conversa: uma escolhida e outra usada pelo agente.
        self.clicar("#nova")
        self.ate("document.body.classList.contains('vazia')")
        self.clicar("#anexar")
        self.clicar_texto("Usar skills", ".menu")
        self.ate("document.querySelectorAll('#dialogo .opcoes button').length === 3")
        self.js("[...document.querySelectorAll('#dialogo .opcoes button')].find(b => b.textContent.includes('Tom formal')).click()")
        self.foto("6_skills_escolher")
        self.clicar_texto("Usar", "#dialogo")
        self.ate("document.querySelector('.skill-escolhida')?.textContent === 'Tom formal'")
        self.enviar("Escreva o relatório")
        self.ate("!!document.querySelector('.resumo')")
        assert self.js("document.querySelector('.skills-usadas').textContent") == "Tom formal, Nomes de arquivos"
        self.js("document.getElementById('rolagem').scrollTop = 0")
        self.foto("6_skills_conversa")
        self.js("document.querySelector('.skill-escolhida button').click()")
        self.ate("document.getElementById('escolhidas').hidden")

    def configuracoes(self):
        self.ex.janelas = [P62, P63, DOC1]
        self.clicar("#ajustes")
        for aba in ("Geral", "Aplicativos", "Janelas", "Sites", "Pastas", "Ações", "Limites e espaço", "Meta Ads"):
            self.clicar_texto(aba, "#abas")
            self.ate(f"Ajustes.aberta === {json.dumps(aba)} && document.querySelectorAll('#aba .lista').length > 0")
            self.foto(f"7_{aba.split()[0].lower()}")
        self.clicar_texto("Janelas", "#abas")
        self.clicar_texto("Nesta conversa", "#aba")
        self.ate("[...document.querySelectorAll('#aba em')].some(e => e.textContent === 'Nesta conversa')")
        assert self.ponte._p.listar("janelas")
        self.clicar_texto("Sites", "#abas")
        self.ate("!!document.querySelector('#aba input')")
        self.js("document.querySelector('#aba input').value = 'https://www.exemplo.com/a'")
        self.clicar_texto("Permitir", "#aba")
        self.ate("[...document.querySelectorAll('#aba strong')].some(e => e.textContent === 'exemplo.com')")
        self.clicar_texto("Geral", "#abas")
        self.clicar("#aba .chave")
        self.ate("document.body.classList.contains('parado')")
        assert self.js("getComputedStyle(document.getElementById('ponteiro')).display") == "none"
        self.clicar("#aba .chave")
        self.ate("!document.body.classList.contains('parado')")
        self.armazenamento()
        self.clicar("#fechar-ajustes")

    def armazenamento(self):
        """Capturas, espaço e apagar registros pela página. Os anexos das conversas ficam."""
        registros = self.ponte._registros
        assert any(registros.glob("2*")), "as conversas anteriores deviam ter deixado registros"
        anexos = list(self.ponte._deposito.pasta.rglob("*.*"))
        self.clicar_texto("Limites e espaço", "#abas")
        self.ate("document.querySelectorAll('#aba select').length === 2")
        assert self.js("[...document.querySelectorAll('#aba select')].map(s => s.value).join()") == "problemas,7"
        nomes = self.js("[...document.querySelectorAll('#aba .lista strong')].map(s => s.textContent).join('|')")
        for nome in ("Capturas das execuções", "Registros das execuções", "Anexos das conversas", "Total"):
            assert nome in nomes, nome
        self.foto("7_armazenamento")
        self.js("(() => { const s = document.querySelector('#aba select'); s.value = 'nao'; s.dispatchEvent(new Event('change')); })()")
        self.ate("document.querySelectorAll('#aba select')[1].disabled")
        fim = time.monotonic() + 3
        while self.ponte._p.valor("limpeza", "capturas") != "nao":
            assert time.monotonic() < fim, "a escolha não foi salva"
            time.sleep(0.05)
        self.js("(() => { const [m, p] = document.querySelectorAll('#aba select'); m.value = 'todas'; p.value = '1'; p.disabled = false; p.dispatchEvent(new Event('change')); })()")
        fim = time.monotonic() + 3
        while self.ponte._p.grupo("limpeza") != {**self.ponte._p.grupo("limpeza"), "capturas": "todas", "dias_capturas": 1}:
            assert time.monotonic() < fim, self.ponte._p.grupo("limpeza")
            time.sleep(0.05)
        self.clicar_texto("Apagar todos os registros", "#aba")
        self.ate("document.getElementById('dialogo').open")
        assert "Conversas, anexos" in self.js("document.querySelector('#dialogo .dentro').textContent")
        self.foto("7_apagar_registros")
        self.clicar_texto("Cancelar", "#dialogo")
        assert any(registros.glob("2*")), "Cancelar não pode apagar"
        self.clicar_texto("Apagar todos os registros", "#aba")
        self.clicar_texto("Apagar registros", "#dialogo")
        fim = time.monotonic() + 5
        while any(registros.glob("2*")):
            assert time.monotonic() < fim, "os registros não foram apagados"
            time.sleep(0.05)
        assert list(self.ponte._deposito.pasta.rglob("*.*")) == anexos, "os anexos mudaram"
        assert self.ponte.conversas(), "as conversas sumiram"
        self.ponte.definir_capturas("problemas", 7)

    def janela_estreita(self):
        self.clicar("#abrir-painel")
        self.clicar("#recolher")
        self.foto("8_recolhida")
        self.tamanho = self.web._w.width, self.web._w.height
        self.web._w.resize(600, 600)
        time.sleep(0.5)
        assert self.js("document.documentElement.scrollWidth <= innerWidth"), "sobra conteúdo na horizontal"
        self.foto("9_estreita")
        self.clicar("#abrir-skills")
        self.ate("document.querySelectorAll('#lista-skills .skill').length === 3")
        assert self.js("(() => { const c = document.getElementById('skills-corpo'); return c.scrollWidth <= c.clientWidth; })()"), "lista larga demais"
        self.foto("9_estreita_skills")
        self.js("document.querySelector('.skill .abrir').click()")
        self.ate("!!document.getElementById('skill-nome')")
        assert self.js("(() => { const c = document.getElementById('skills-corpo'); return c.scrollWidth <= c.clientWidth; })()"), "editor largo demais"
        self.foto("9_estreita_editor")
        self.clicar("#fechar-skills")
        self.web._w.resize(*self.tamanho)
        self.clicar("#recolher")

    def fora_da_tela(self):
        self.web.minimizar()
        self.ate("document.body.classList.contains('parado')")
        self.web.trazer()
        self.ate("!document.body.classList.contains('parado')")
        for espera in (0.02, 0.1, 0.25, 0.25, 0.25, 0.5, 1.5):
            self.web.minimizar()
            time.sleep(espera)
            self.web.trazer(no_topo=True)
            self.conferir_desenho()
        self.web.soltar_topo()

    def rodar(self):
        try:
            for etapa in (self.inicio, self.menus, self.conversa, self.pausa_e_interrupcao, self.pergunta,
                          self.imagem_colada, self.anexos_e_visor, self.captura_da_tela, self.historico, self.skills, self.configuracoes, self.janela_estreita,
                          self.fora_da_tela):
                inicio = time.monotonic()
                try:
                    etapa()
                    print(f"OK     {time.monotonic() - inicio:5.1f}s  {etapa.__name__}", flush=True)
                except Exception:
                    self.falhas += 1
                    print(f"FALHA  {time.monotonic() - inicio:5.1f}s  {etapa.__name__}\n{traceback.format_exc()}", flush=True)
                    self.foto(f"falha_{etapa.__name__}")
        finally:
            self.web._w.destroy()


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    fotos = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if fotos:
        fotos.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        pasta, config, ex = Path(tmp), carregar(), ExecutorFalso()
        config.pausa_apos_acao = 0
        sessao = Sessao(config, CerebroDeTeste(), ex, VigiaFalso, pasta / "execucoes",
                        Permissoes(pasta / "permissoes.json"), pasta / "conversas", Acervo(pasta / "skills"))
        modelos = [{"value": i, "resolvedModel": i, "displayName": n, "description": d} for i, n, d in (
            (config.modelo, "Opus 5.5", "Para tarefas complexas"), ("claude-haiku-5-5", "Haiku 5.5", "O mais rápido"))]
        ponte = Ponte(sessao, config, lambda: modelos, lambda: {"loggedIn": True, "subscriptionType": "max"},
                      pasta / "conversas", pasta / "interface.json", pasta / "execucoes")
        roteiro = []

        def ao_abrir(web):
            roteiro.append(Roteiro(web, ponte, ex, fotos))
            roteiro[0].arquivos = RAIZ / "arquivos" / "_teste_interface"  # a política recusa a pasta temporária
            roteiro[0].arquivos.mkdir(parents=True, exist_ok=True)
            try:
                roteiro[0].rodar()
            finally:
                shutil.rmtree(roteiro[0].arquivos, ignore_errors=True)
        mostrar(ponte, ao_abrir, pasta / "webview")
    certo = bool(roteiro) and not roteiro[0].falhas
    print("TESTE APROVADO" if certo else "TESTE REPROVADO")
    return 0 if certo else 1


if __name__ == "__main__":
    sys.exit(main())
