"""Interface Kronos AI: HTML, CSS e JavaScript (pasta web/), iguais em todos os sistemas.

A página só conversa com a Ponte, e a Ponte só com a Sessao: toda ação no computador passa pelo
motor. A janela pertence ao Python, que não está entre os programas permitidos; por isso o agente
não consegue clicar na própria interface nem responder às perguntas por você.
"""
from __future__ import annotations

import hashlib
import json
import queue
import re
import threading
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from . import anexos as arquivos
from . import credenciais, documentos, historico, skills
from .config import PASTA_EXECUCOES, PERFIL_NAVEGADOR, RAIZ, Config, salvar_modelo
from .executores.base import Janela
from .ferramentas import MODOS
from .limpeza import apagar_tudo, aplicar, medir, tamanho
from .meta_ads import ErroMeta, MetaAds
from .motor import TITULO_CHAT
from .permissoes import BLOQUEADO, PERMITIDO, gravar_json, normalizar_site
from .politica import (CLASSES_EXPLORADOR, EXPLORADOR, EXTENSOES_ABRIVEIS, NAVEGADORES, PROCESSOS_PROIBIDOS, AcaoBloqueada, Politica, chave_da_janela,
                       chave_do_perfil, checar_pasta_liberavel)
from .sessao import CONCLUIDA, INTERROMPIDA, Sessao
from .sistema import captura, interface, regras
from .velocidade import VELOCIDADES

WEB = Path(__file__).parent / "web"
PREFERENCIAS = RAIZ / "interface.json"
DADOS = RAIZ / "dados_interface"  # cache da página
PRAZO_PERGUNTA = 600              # s sem resposta: vale "Não"
DESCANSO = 300                    # s sem uso, no modo econômico, até fechar o processo do Claude
MAX_ANEXOS = 10

_NOMES = {"ver_elementos": "Lendo a janela", "ver_tela": "Olhando a tela", "ampliar": "Ampliando a tela",
          "listar_janelas": "Vendo as janelas abertas", "focar_janela": "Trocando de janela",
          "listar_pasta": "Vendo a pasta", "ler_arquivo": "Lendo o arquivo", "escolher_arquivos": "Escolhendo arquivos",
          "area_transferencia": "Área de transferência", "pedir_autorizacao": "Pedindo autorização",
          "pedir_acesso": "Pedindo acesso", "organizar_arquivos": "Organizando arquivos",
          "meta_ads": "API da Meta", "mover_mouse": "Movendo o mouse", "usar_skill": "Skill",
          "converter_moeda": "Convertendo moeda"}
_TIPOS = {"ação": "acao", "passo": "acao", "plano": "plano", "falha": "falha", "erro": "falha",
          "bloqueio": "bloqueio", "recuperou": "acao", "decisão": "decisao", "parada": "parada",
          "limpeza": "limpeza", "skill": "skill"}


def _versao() -> int:
    """Muda quando algum arquivo do programa muda."""
    return max(p.stat().st_mtime_ns for p in WEB.parent.rglob("*") if p.suffix in (".py", ".js", ".css", ".html"))


_AO_ABRIR = _versao()


def atividade(tipo: str, mensagem: str) -> dict[str, str] | None:
    """Linha do painel de atividade, ou None para o que só interessa ao registro."""
    mensagem = " ".join(mensagem.split())
    if tipo not in _TIPOS or tipo == "ação" and mensagem.startswith(("agir ", "plano ", "usar_skill ")):
        return None  # os passos, o plano e as skills têm linha própria
    if tipo == "skill":
        mensagem = f"Usando a skill {mensagem}"
    mensagem = mensagem.replace("EMERGÊNCIA:", "Parada:")
    if tipo in ("ação", "falha", "erro", "bloqueio", "parada"):
        nome, _, resto = mensagem.partition(" ")
        mensagem = f"{_NOMES.get(nome, nome)} {resto}".strip()
    return {"tipo": _TIPOS[tipo], "texto": mensagem[:1].upper() + mensagem[1:400]}


class Ponte:
    """Métodos públicos: chamados pela página, cada um em uma thread. Os com _ ficam fora dela."""

    def __init__(self, sessao: Sessao, config: Config, listar_modelos: Callable[[], list[dict]] | None = None,
                 login: Callable[[], dict] | None = None, conversas: Path = historico.PASTA,
                 preferencias: Path = PREFERENCIAS, registros: Path = PASTA_EXECUCOES,
                 descanso: float = DESCANSO):
        self._sessao, self._config, self._p = sessao, config, sessao.permissoes
        self._listar_modelos, self._login = listar_modelos, login
        self._conversas, self._arq_preferencias, self._registros = conversas, preferencias, registros
        self._descanso = descanso
        self._janela: Any = None                                 # JanelaWeb
        self._eventos: queue.SimpleQueue = queue.SimpleQueue()   # threads -> página
        self._pedidos: queue.SimpleQueue = queue.SimpleQueue()   # página -> thread da sessão
        self._trava = threading.Lock()
        self._ocupado = self._fechando = False
        self._medidas = ""
        self._anexos: dict[str, Path] = {}               # escolhidos e ainda não enviados
        self._deposito = arquivos.Deposito(conversas)
        self._vistos: dict[str, arquivos.Anexo] = {}     # os que a página mostra e pode abrir
        self._importada: skills.Skill | None = None      # lida do arquivo e ainda não salva
        self._capturando = threading.Lock()
        threading.Thread(target=self._deposito.limpar, daemon=True).start()
        self._pergunta: dict | None = None
        self._abertas: dict[str, Janela] = {}
        self._opcoes_app: dict[str, tuple] = {}
        self._prefs = {"economico": False, "lateral": True, "painel": False}
        try:
            lidas = json.loads(preferencias.read_text("utf-8"))
            self._prefs.update({c: bool(lidas[c]) for c in self._prefs if c in lidas})
            if lidas.get("execucao") in MODOS:
                sessao.modo = lidas["execucao"]
            if lidas.get("velocidade") in VELOCIDADES:
                sessao.velocidade = lidas["velocidade"]
        except (OSError, ValueError, TypeError):
            pass  # na primeira vez não existe; danificado, volta ao padrão
        sessao.ao_evento = self._ouvir
        sessao.ao_controlar = self._sair_da_frente
        sessao.perguntar = self._perguntar
        self._trabalho = threading.Thread(target=self._trabalhar, daemon=True)
        self._trabalho.start()

    def _ligar(self, janela) -> None:
        self._janela = janela
        threading.Thread(target=self._entregar, daemon=True).start()

    # --- eventos para a página

    def _emitir(self, tipo: str, dados=None) -> None:
        self._eventos.put({"tipo": tipo, "dados": dados})

    def _entregar(self) -> None:
        """Junta os eventos próximos em uma entrega só. Parada, a thread não consome nada."""
        while True:
            lote = [self._eventos.get()]
            time.sleep(0.12 if self._prefs["economico"] else 0.04)
            while not self._eventos.empty():
                e = self._eventos.get()
                if e["tipo"] == lote[-1]["tipo"] == "parcial":
                    lote[-1]["dados"] += e["dados"]
                else:
                    lote.append(e)
            try:
                self._janela.entregar(lote)
            except Exception:
                if self._fechando:
                    return

    def _ouvir(self, tipo: str, valor: str) -> None:
        """Eventos da sessão."""
        if tipo in ("parcial", "agente"):
            self._emitir(tipo, valor)
        elif tipo == "medidas":
            self._medidas = ", ".join(valor.split(", ")[:2]).replace(" 1 ações", " 1 ação")
        elif tipo == "fim":
            # Só o que o agente ainda não disse: erros e interrupções.
            resto = valor.removeprefix("Encerrado pelo agente. ").removeprefix("Falhou. ").strip()
            if resto:
                self._emitir("alerta", resto)
        elif linha := atividade(tipo, valor):
            if tipo == "skill":
                self._emitir("skill", valor)
            self._emitir("atividade", {**linha, "hora": f"{datetime.now():%H:%M:%S}"})

    def _acompanhar(self) -> None:
        """Etapas, tempo e número de ações, só enquanto há tarefa."""
        while self._ocupado:
            a = self._sessao.andamento()
            if a and not (self._janela and self._janela.minimizada()):
                self._emitir("andamento", {**a, "limite": self._p.valor("limites", "acoes")})
            time.sleep(1 if self._prefs["economico"] else 0.5)

    # --- thread da sessão

    def _trabalhar(self) -> None:
        """Única thread que usa a sessão."""
        desperto = False
        while True:
            try:
                tipo, valor, resposta = self._pedidos.get(
                    timeout=self._descanso if desperto and self._prefs["economico"] else None)
            except queue.Empty:
                desperto = False
                self._sessao.descansar()
                continue
            try:
                if tipo == "tarefa":
                    desperto = True
                    self._tarefa(*valor)
                elif tipo == "nova":
                    self._sessao.nova_conversa()
                    resposta.put((True, None))
                elif tipo == "abrir":
                    resposta.put((True, self._ver_conversa(self._sessao.abrir_conversa(valor))))
                elif tipo == "fim":
                    self._sessao.encerrar()
                    return
                # "acordar" só refaz a espera acima, quando o modo econômico muda
            except Exception as e:
                if resposta:
                    resposta.put((False, str(e)))
                elif tipo == "fim":
                    return
                else:
                    self._emitir("alerta", str(e))

    def _tarefa(self, texto: str, escolhidos: list[arquivos.Anexo]) -> None:
        situacao = "Não concluído"
        try:
            situacao = {CONCLUIDA: "Concluído", INTERROMPIDA: "Interrompido"}.get(
                self._sessao.executar(texto, escolhidos), situacao)
        finally:
            self._ocupado = False
            c = self._sessao.conversa
            self._emitir("pronto", {"situacao": situacao, "medidas": self._medidas, "conversa": c.id,
                                    "titulo": c.titulo})
            if self._janela and self._janela.minimizada():
                self._janela.trazer()

    def _pedir(self, tipo: str, valor=None):
        if self._ocupado:
            raise ValueError("Espere a tarefa terminar ou interrompa antes.")
        resposta: queue.SimpleQueue = queue.SimpleQueue()
        self._pedidos.put((tipo, valor, resposta))
        certo, retorno = resposta.get(timeout=30)
        if not certo:
            raise ValueError(retorno)
        return retorno

    # --- chamados pelo motor

    def _sair_da_frente(self) -> None:
        if self._janela:
            self._janela.minimizar()
            time.sleep(0.25)  # a janela anterior leva um instante para reassumir a frente

    def _perguntar(self, texto: str, opcoes: tuple[str, ...], continuar) -> str:
        """Espera o usuário responder. continuar() lança se houver parada."""
        pergunta = {"id": f"{time.monotonic_ns()}", "opcoes": opcoes, "resposta": queue.SimpleQueue()}
        publica = {"id": pergunta["id"], "texto": texto.strip(), "opcoes": list(opcoes)}
        estava_fora = bool(self._janela and self._janela.minimizada())
        pergunta["publica"], self._pergunta = publica, pergunta
        self._emitir("pergunta", publica)
        if self._janela:
            self._janela.trazer(no_topo=True)
        fim = time.monotonic() + PRAZO_PERGUNTA
        try:
            while time.monotonic() < fim:
                try:
                    return pergunta["resposta"].get(timeout=0.1)
                except queue.Empty:
                    continuar()
            return ""
        finally:
            self._pergunta = None
            self._emitir("pergunta_fim", pergunta["id"])
            if self._janela:
                self._janela.soltar_topo()
                if estava_fora:
                    self._sair_da_frente()

    # --- conversa

    def iniciar(self) -> dict:
        """A página carregou: devolve tudo o que ela mostra de início."""
        threading.Thread(target=self._verificar, daemon=True).start()
        return {"preferencias": self._prefs, "execucao": self._sessao.modo,
                "velocidade": self._sessao.velocidade, "modelo": self._config.modelo, "ocupado": self._ocupado,
                "skills": self.skills(), "conversas": self.conversas(), "atual": self._ver_conversa(self._sessao.conversa),
                "pergunta": self._pergunta and self._pergunta["publica"]}

    def enviar(self, texto: str, ids: list[str]) -> dict:
        texto = texto.strip()
        if _versao() != _AO_ABRIR:
            # O Python segue com as regras que leu ao abrir, mesmo que os arquivos já sejam outros.
            raise ValueError("O Kronos AI foi atualizado. Feche esta janela e abra de novo para usar a versão nova.")
        with self._trava:
            if self._ocupado or self._fechando:
                raise ValueError("O agente ainda está trabalhando na mensagem anterior.")
            escolhidos = [self._anexos.pop(i) for i in ids if i in self._anexos]
            if not texto and not escolhidos:
                raise ValueError("Escreva uma mensagem.")
            self._ocupado, self._medidas = True, ""
        texto = texto or "Veja o que anexei."
        escolhidos = [self._deposito.guardar(p) for p in escolhidos]
        self._pedidos.put(("tarefa", (texto, escolhidos), None))
        threading.Thread(target=self._acompanhar, daemon=True).start()
        return {"de": "usuario", "texto": texto, "anexos": [self._ver_anexo(a) for a in escolhidos]}

    def parar(self) -> None:
        self._sessao.parar("botão Interromper")

    def pausar(self) -> None:
        self._sessao.pausar()

    def continuar(self) -> None:
        self._sessao.continuar()

    def responder(self, id: str, opcao: str) -> None:
        p = self._pergunta
        if p and p["id"] == id:
            p["resposta"].put(opcao if opcao in p["opcoes"] else "")

    def nova(self) -> None:
        self._pedir("nova")
        self._descartar_anexos()

    def abrir(self, id: str) -> dict:
        self._descartar_anexos()
        return self._pedir("abrir", id)

    def excluir(self, id: str) -> bool:
        """Devolve True se era a conversa aberta."""
        atual = id == self._sessao.conversa.id
        if atual:
            self.nova()
        historico.excluir(id, self._conversas)
        return atual

    def conversas(self, busca: str = "") -> list[dict]:
        linhas = historico.buscar(busca, self._conversas) if busca.strip() else \
            [(id, titulo, "") for id, titulo in historico.listar(self._conversas)]
        hoje, saida = datetime.now().date(), []
        for id, titulo, trecho in linhas:
            try:
                dias = (hoje - datetime.fromtimestamp((self._conversas / f"{id}.json").stat().st_mtime).date()).days
            except OSError:
                continue
            grupo = "Hoje" if dias <= 0 else "Ontem" if dias == 1 else "Últimos 7 dias" if dias < 7 else \
                "Últimos 30 dias" if dias < 30 else "Mais antigas"
            saida.append({"id": id, "titulo": titulo, "trecho": trecho, "grupo": grupo})
        return saida

    def _ver_conversa(self, c: historico.Conversa) -> dict:
        return {"id": c.id, "titulo": c.titulo, "skills": c.skills, "mensagens": [
            {**m, "anexos": [self._ver_anexo(a) for a in m.get("anexos", ())]} for m in c.mensagens]}

    # --- anexos

    def _ver_anexo(self, valor) -> dict:
        a = arquivos.Anexo.de(valor)
        chave = hashlib.sha1(f"{a.caminho}|{a.copia}".encode()).hexdigest()[:16]
        self._vistos[chave] = a
        return {"chave": chave, "nome": a.nome, "caminho": a.caminho, "imagem": arquivos.miniatura(a.enviado)}

    def ver_anexo(self, chave: str) -> dict:
        """Para o visor: a imagem grande ou o texto do documento, como foi enviado."""
        a = self._vistos[chave]
        p = a.enviado
        if not p.is_file():
            raise ValueError("Este arquivo não está mais no computador, e não havia cópia dele.")
        r = {"nome": a.nome, "caminho": str(a.em_uso), "abrir": p.suffix.lower() in EXTENSOES_ABRIVEIS,
             "imagem": arquivos.miniatura(p, 2400), "texto": "", "aviso": ""}
        if not r["imagem"]:
            try:
                r["texto"], partes = documentos.parte(documentos.ler(p))
                if partes > 1:
                    r["aviso"] = f"Começo do arquivo (parte 1 de {partes})."
            except documentos.NaoLido as e:
                r["aviso"] = f"Sem visualização: {e}."
        return r

    def abrir_anexo(self, chave: str) -> None:
        """Só documentos e imagens abrem, e só por um clique do usuário. Programas e scripts, nunca."""
        p = self._vistos[chave].enviado
        if p.suffix.lower() not in EXTENSOES_ABRIVEIS:
            raise ValueError("Este tipo de arquivo não é aberto por aqui.")
        interface.abrir(p)

    def mostrar_na_pasta(self, chave: str) -> None:
        p = self._vistos[chave].em_uso
        if not p.exists():
            raise ValueError("Este arquivo não está mais no computador.")
        interface.mostrar_na_pasta(p)

    def _anexar(self, caminhos) -> dict:
        """Escolher o arquivo já o autoriza nesta conversa, só ele e não a pasta."""
        novos, erros = [], []
        for caminho in caminhos:
            nome = Path(caminho).name
            try:
                p = checar_pasta_liberavel(caminho)
            except AcaoBloqueada as e:
                erros.append(f"{nome}: {e}")
                continue
            if p.is_dir():
                erros.append(f"{nome}: é uma pasta. Autorize pastas em Configurações, na aba Pastas.")
            elif not p.is_file():
                erros.append(f"{nome}: arquivo não encontrado.")
            else:
                self._incluir(p, novos, erros)
        return {"novos": novos, "erros": erros}

    def _incluir(self, p: Path, novos: list, erros: list) -> None:
        if arquivos.eh_imagem(p) and p.stat().st_size > arquivos.MAX_MB * 1024 * 1024:
            erros.append(f"{p.name}: a imagem passa de {arquivos.MAX_MB} MB.")
        elif len(self._anexos) >= MAX_ANEXOS:
            erros.append(f"{p.name}: o limite é de {MAX_ANEXOS} anexos por mensagem.")
        elif p not in self._anexos.values():
            self._p.liberar("pastas", str(p), p.name, sempre=False)
            id = f"a{time.monotonic_ns()}{len(self._anexos)}"
            self._anexos[id] = p
            novos.append({"id": id, **self._ver_anexo(p)})

    def _incluir_copia(self, p: Path) -> dict:
        novos, erros = [], []
        self._incluir(p, novos, erros)
        if erros and p not in self._anexos.values():
            self._deposito.soltar([p])
        return {"novos": novos, "erros": erros}

    def escolher_arquivos(self, so_imagens: bool = False) -> dict:
        return self._anexar(self._janela.escolher_arquivos(so_imagens))

    def colar(self, conteudo: str, nome: str = "") -> dict:
        return self._incluir_copia(self._deposito.guardar_colado(conteudo, nome))

    def janelas_para_captura(self) -> list[dict]:
        """O que o usuário tem aberto, menos a própria interface. Escolher uma captura só a imagem dela."""
        return [{"id": j.id, "titulo": j.titulo, "programa": j.nome_perfil or j.processo.removesuffix(".exe"),
                 "minimizada": j.minimizada}
                for j in self._sessao.executor.listar_janelas()
                if j.titulo and j.raiz == j.id and j.titulo != TITULO_CHAT
                and j.processo not in regras.OCULTOS
                and (j.processo != EXPLORADOR or j.classe in CLASSES_EXPLORADOR)]

    def capturar(self, tipo: str, janela: int = 0) -> dict:
        """tela, janela ou regiao. A interface sai da frente e volta em seguida."""
        if self._ocupado:
            raise ValueError("Espere a tarefa terminar ou interrompa antes.")
        if tipo not in ("tela", "janela", "regiao"):
            raise ValueError("Captura desconhecida.")
        if not self._capturando.acquire(blocking=False):
            raise ValueError("Já há uma captura em andamento.")
        try:
            if tipo == "janela":
                imagem = captura.janela(int(janela))
            else:
                area = captura.monitor(self._janela.id)
                self._janela.minimizar()
                try:
                    time.sleep(0.5)  # a animação do Windows
                    imagem = captura.tela(area) if tipo == "tela" else captura.regiao(area)
                finally:
                    self._janela.trazer()
        finally:
            self._capturando.release()
        if imagem is None:
            return {"novos": [], "erros": []}
        return self._incluir_copia(self._deposito.guardar_captura(imagem, f"captura_{datetime.now():%Y%m%d_%H%M%S}"))

    def _descartar_anexos(self) -> None:
        sobras = list(self._anexos.values())
        self._anexos.clear()
        self._deposito.soltar(sobras)

    def remover_anexo(self, id: str) -> None:
        p = self._anexos.pop(id, None)
        if p:
            if str(p) not in self._p.listar("pastas", so_permanentes=True):
                self._p.revogar("pastas", str(p))
            self._deposito.soltar([p])

    def _soltar(self, evento: dict) -> None:
        """Arquivos arrastados para a janela."""
        if self._ocupado:
            return
        soltos = (evento.get("dataTransfer") or {}).get("files") or []
        caminhos = [f["pywebviewFullPath"] for f in soltos if f.get("pywebviewFullPath")]
        r = self._anexar(caminhos)
        if len(caminhos) < len(soltos):
            r["erros"].append("Só é possível soltar arquivos que estejam no computador.")
        self._emitir("anexados", r)

    def abrir_link(self, url: str) -> None:
        if url.startswith(("https://", "http://")):
            interface.abrir(url)

    # --- skills: só o usuário, pela interface, cria e altera

    @property
    def _acervo(self) -> skills.Acervo:
        if self._sessao.skills is None:
            raise ValueError("As skills não estão disponíveis.")
        return self._sessao.skills

    def skills(self) -> list[dict]:
        """Sem as instruções, que só o editor pede. `tamanho` é quanto a skill ocupa na conversa quando usada."""
        return [{"id": s.id, "nome": s.nome, "descricao": s.descricao, "categoria": s.categoria, "ativa": s.ativa,
                 "automatica": s.automatica, "tamanho": len(s.instrucoes)}
                for s in (self._sessao.skills.listar() if self._sessao.skills else ())]

    def abrir_skill(self, id: str) -> dict:
        return {**vars(s := self._acervo.abrir(id)), "tamanho": len(s.instrucoes)}

    def salvar_skill(self, dados: dict) -> str:
        """Cria ou altera. O que veio no arquivo importado e não aparece no editor é preservado."""
        textos = {c: str(dados.get(c) or "") for c in ("nome", "categoria", "descricao", "instrucoes")}
        id = str(dados.get("id") or "")
        base = self._acervo.abrir(id) if id else self._importada if dados.get("importada") else None
        s = replace(base or skills.Skill("", "", ""), **textos, automatica=bool(dados.get("automatica", True)), id=id)
        salva = self._acervo.salvar(s)
        self._importada = None
        return salva.id

    def excluir_skill(self, id: str) -> None:
        self._acervo.excluir(id)

    def duplicar_skill(self, id: str) -> str:
        return self._acervo.duplicar(id).id

    def ativar_skill(self, id: str, ativa: bool) -> None:
        self._acervo.ativar(id, bool(ativa))

    def importar_skill(self) -> dict | None:
        """Lê o SKILL.md escolhido e o devolve para o usuário conferir no editor. Nada é gravado até ele salvar."""
        caminhos = self._janela.escolher_arquivos(tipo="skill")
        if not caminhos:
            return None
        p = Path(caminhos[0])
        if p.stat().st_size > 4 * skills.MAX["instrucoes"]:
            raise ValueError("Este arquivo é grande demais para ser uma skill.")
        try:
            s = skills.ler(p.read_text("utf-8-sig"), p.parent.name if p.name.upper() == "SKILL.MD" else p.stem)
        except UnicodeDecodeError:
            raise ValueError("Este arquivo não é um texto em UTF-8.") from None
        avisos = []
        if not s.descricao:
            avisos.append("O arquivo não traz descrição. Escreva quando a skill deve ser usada.")
        if re.search(r"^allowed-tools:", s.extras, re.M):
            avisos.append("O arquivo pede ferramentas liberadas (allowed-tools). O Kronos ignora: skills não dão permissões.")
        if p.name.upper() == "SKILL.MD" and (n := sum(x != p for x in p.parent.iterdir())):
            avisos.append(f"Só o texto do SKILL.md foi lido. {n} {'outro item' if n == 1 else 'outros itens'} da mesma "
                          "pasta não entram, e o agente não executa scripts de skills.")
        self._importada = replace(s, id="", ativa=True)
        return {**vars(self._importada), "avisos": avisos}

    def exportar_skill(self, id: str) -> bool:
        s = self._acervo.abrir(id)
        destino = self._janela.salvar_arquivo(f"{s.id}.md")
        if destino:
            Path(destino).write_text(skills.escrever(replace(s, ativa=True)), "utf-8", newline="\n")
        return bool(destino)

    def escolher_skills(self, ids: list[str]) -> list[str]:
        """As que o usuário quer nesta conversa. Valem a partir da próxima mensagem."""
        if self._ocupado:
            raise ValueError("Espere a tarefa terminar ou interrompa antes.")
        c = self._sessao.conversa
        c.skills = [s["id"] for s in self.skills() if s["ativa"] and s["id"] in ids]
        c.salvar()
        return c.skills

    # --- modelo, conexão e preferências

    def _verificar(self) -> None:
        self._emitir("conexao", {"situacao": "verificando"})
        try:
            estado = self._login() if self._login else {"loggedIn": True}
            if not estado.get("loggedIn"):
                self._emitir("conexao", {"situacao": "sem_login"})
                return
            modelos = self._listar_modelos() if self._listar_modelos else []
            self._emitir("conexao", {"situacao": "conectado", "plano": str(estado.get("subscriptionType") or ""),
                                     "hora": f"{datetime.now():%H:%M}"})
            vistos = {m["resolvedModel"]: {"id": m["resolvedModel"], "nome": m["displayName"],
                                           "descricao": m.get("description", "")}
                      for m in modelos if m["value"] != "default"}
            if vistos:
                self._emitir("modelos", list(vistos.values()))
        except Exception as e:
            self._emitir("conexao", {"situacao": "erro", "detalhe": str(e)[:300]})

    def verificar_conexao(self) -> None:
        self._verificar()

    def entrar(self) -> None:
        """Abre o login oficial do Claude Code em um terminal; quem entra é o usuário."""
        interface.abrir_login()

    def trocar_modelo(self, id: str) -> None:
        salvar_modelo(id)
        self._config.modelo = id

    def preferir(self, nome: str, valor: bool) -> None:
        if nome not in self._prefs:
            raise ValueError("Preferência desconhecida.")
        self._prefs[nome] = bool(valor)
        self._gravar_preferencias()
        if nome == "economico":
            self._pedidos.put(("acordar", None, None))

    def _gravar_preferencias(self) -> None:
        gravar_json(self._arq_preferencias, {**self._prefs, "execucao": self._sessao.modo,
                                              "velocidade": self._sessao.velocidade})

    def escolher_execucao(self, modo: str) -> None:
        """Controle visual ou API. Só a interface muda; o motor recusa o que for do outro modo."""
        if modo not in MODOS:
            raise ValueError("Modo desconhecido.")
        if self._ocupado:
            raise ValueError("Espere a tarefa terminar ou interrompa antes.")
        self._sessao.modo = modo
        self._gravar_preferencias()

    def escolher_velocidade(self, velocidade: str) -> None:
        """Preciso, Equilibrado ou Turbo. Muda só o ritmo, nunca as permissões."""
        if velocidade not in VELOCIDADES:
            raise ValueError("Velocidade desconhecida.")
        if self._ocupado:
            raise ValueError("Espere a tarefa terminar ou interrompa antes.")
        self._sessao.velocidade = velocidade
        self._gravar_preferencias()

    # --- permissões: só a interface altera

    def permissoes(self) -> dict:
        p, programas = self._p, {}
        for processo, nome in p.listar("aplicativos").items():
            programas.setdefault(nome, []).append(
                processo + (" (seu navegador pessoal)" if processo in NAVEGADORES else ""))
        for nome in p.listar("atalhos").values():
            programas.setdefault(nome, [])
        pastas, meta = p.listar("pastas", so_permanentes=True), p.grupo("meta")
        return {
            "aplicativos": [{"nome": n, "programas": ", ".join(x) or "identificado ao abrir"}
                            for n, x in sorted(programas.items(), key=lambda i: i[0].lower())],
            "sites": [{"site": s, "situacao": v} for s, v in sorted(p.listar("sites").items())],
            "pastas": [{"caminho": c, "sempre": c in pastas} for c in p.listar("pastas")],
            "botoes": [{"chave": c, "nome": n} for c, n in p.listar("botoes").items()],
            "limites": p.grupo("limites"), "limpeza": p.grupo("limpeza"), "meta": meta,
            "token": bool(credenciais.ler(credenciais.META))}

    def opcoes_aplicativos(self) -> list[dict]:
        ex = self._sessao.executor
        opcoes = {f"i{n}": (a.nome, {a.id: a.nome}, set(a.executaveis))
                  for n, a in enumerate(ex.aplicativos()) if not Politica.app_proibido(a)}
        for processo in {j.processo for j in ex.listar_janelas() if not j.perfil_isolado}:
            if processo and processo not in PROCESSOS_PROIBIDOS:
                opcoes[processo] = (processo.removesuffix(".exe").capitalize(), {}, {processo})
        self._opcoes_app = opcoes
        return [{"id": i, "nome": n, "origem": "Instalado" if ids else "Aberto agora"}
                for i, (n, ids, _) in sorted(opcoes.items(), key=lambda i: i[1][0].lower())]

    def adicionar_aplicativo(self, id: str, confirmado: bool) -> str | None:
        """Devolve o texto a confirmar, quando for um navegador pessoal."""
        nome, atalhos, executaveis = self._opcoes_app[id]
        if executaveis & NAVEGADORES and not confirmado:
            return (f"{nome} é o seu navegador, com os seus logins. O agente poderá usá-lo, mas cada site "
                    "ainda precisará da sua autorização.")
        for atalho, n in atalhos.items():
            self._p.liberar("atalhos", atalho, n, sempre=True)
        for exe in executaveis:
            self._p.liberar("aplicativos", exe, nome, sempre=True)
        return None

    def remover_aplicativo(self, nome: str) -> None:
        for tipo in ("aplicativos", "atalhos"):
            for chave, n in self._p.listar(tipo).items():
                if n == nome:
                    self._p.revogar(tipo, chave)

    def janelas(self) -> list[dict]:
        """As janelas abertas agora, uma a uma, e os perfis liberados que estão fechados."""
        abertas = [j for j in self._sessao.executor.listar_janelas()
                   if j.processo not in regras.OCULTOS | PROCESSOS_PROIBIDOS and not j.perfil_isolado
                   and j.raiz == j.id and not j.classe.startswith("Microsoft.UI.Content")
                   and (j.processo != EXPLORADOR or j.classe in CLASSES_EXPLORADOR)]
        self._abertas = {f"j{j.id}:{j.pid}": j for j in abertas}
        sempre = self._p.listar("janelas", so_permanentes=True)
        linhas = [{"id": i, "perfil": j.nome_perfil, "titulo": j.titulo or "(sem título)", "programa": j.processo,
                   "minimizada": j.minimizada, "pid": j.pid, "hwnd": j.id, "acesso": self._acesso(j, sempre),
                   "tem_perfil": chave_do_perfil(j) is not None}
                  for i, j in sorted(self._abertas.items(), key=lambda i: (i[1].processo, i[1].nome_perfil, i[1].id))]
        perfis = {chave_do_perfil(j) for j in abertas}
        return linhas + [{"id": f"p{c}", "perfil": "", "titulo": n, "programa": c.split("|")[0], "fechada": True,
                          "acesso": "sempre"} for c, n in sempre.items() if c not in perfis]

    def _acesso(self, j: Janela, sempre: dict) -> str:
        if self._p.tem("aplicativos", j.processo):
            return "programa"
        if chave_do_perfil(j) in sempre:
            return "sempre"
        return "conversa" if self._p.tem("janelas", chave_da_janela(j)) else "nao"

    def permitir_janela(self, id: str, sempre: bool) -> None:
        j = self._abertas.get(id)
        if not j:
            raise ValueError("Esta janela não está mais aberta.")
        chave = chave_do_perfil(j) if sempre else chave_da_janela(j)
        if chave is None:
            raise ValueError("Esta janela não tem um perfil que o Windows reconheça depois de fechar.")
        self._p.liberar("janelas", chave, f"{j.nome_perfil or j.titulo[:60]} ({j.processo})", sempre)

    def remover_janela(self, id: str) -> None:
        if id.startswith("p"):
            self._p.revogar("janelas", id[1:])
        elif j := self._abertas.get(id):
            for chave in (chave_da_janela(j), chave_do_perfil(j)):
                if chave:
                    self._p.revogar("janelas", chave)

    def definir_site(self, site: str, permitir: bool) -> None:
        self._p.liberar("sites", normalizar_site(site), PERMITIDO if permitir else BLOQUEADO, sempre=True)

    def adicionar_pasta(self) -> bool:
        pasta = self._janela.escolher_pasta()
        if pasta:
            try:
                p = checar_pasta_liberavel(pasta)
            except AcaoBloqueada as e:
                raise ValueError(str(e)) from None
            self._p.liberar("pastas", str(p), p.name, sempre=True)
        return bool(pasta)

    def remover_permissao(self, tipo: str, chave: str) -> None:
        if tipo not in ("sites", "pastas", "botoes"):
            raise ValueError("Permissão desconhecida.")
        self._p.revogar(tipo, chave)

    def salvar_numeros(self, grupo: str, valores: dict[str, str]) -> None:
        if grupo not in ("limites", "limpeza", "meta"):
            raise ValueError("Grupo desconhecido.")
        numeros = {}
        for nome, texto in valores.items():
            if not isinstance(self._p.valor(grupo, nome), (int, float)):
                raise ValueError("Campo desconhecido.")
            try:
                n = float(str(texto).strip().replace(",", "."))
                numeros[nome] = int(n) if n == int(n) else n
            except (ValueError, OverflowError):
                raise ValueError(f"Número inválido: {texto}") from None
        for nome, n in numeros.items():
            self._p.definir(grupo, nome, n)

    def espaco(self) -> list[dict]:
        """O que ocupa espaço, separando as capturas do agente das imagens anexadas às conversas."""
        capturas, texto, n = medir(self._registros)
        pasta = lambda p: tamanho(p) if p.is_dir() else 0
        linhas = [("capturas", "Capturas das execuções", "Imagens da tela tiradas pelo agente enquanto trabalha", capturas),
                  ("registros", "Registros das execuções", f"O que o agente fez, em texto: {n} execuç{'ão' if n == 1 else 'ões'}", texto),
                  ("anexos", "Anexos das conversas", "Cópias do que você anexou ou capturou no chat", pasta(self._deposito.pasta)),
                  ("conversas", "Conversas", "Histórico do chat", pasta(self._conversas))]
        if self._sessao.skills:
            linhas.append(("skills", "Skills", "", pasta(self._sessao.skills.pasta)))
        linhas += [("navegador", "Navegador do agente", "Perfil e cache do navegador que o agente abre", pasta(PERFIL_NAVEGADOR)),
                   ("interface", "Interface", "Cache da janela do Kronos", pasta(DADOS))]
        return [{"id": i, "nome": nome, "detalhe": d, "mb": round(b / 1048576, 1)} for i, nome, d, b in linhas]

    def limpar_agora(self) -> float:
        if self._ocupado:
            raise ValueError("Espere a tarefa terminar.")
        return round(aplicar(self._registros, self._p.grupo("limpeza")) / 1048576, 1)

    def apagar_registros(self) -> float:
        """Apaga todos os registros de execução e as capturas deles. Conversas e anexos não são tocados."""
        if self._ocupado:
            raise ValueError("Espere a tarefa terminar.")
        return round(apagar_tudo(self._registros) / 1048576, 1)

    def definir_capturas(self, modo: str, dias: int) -> None:
        self._p.definir("limpeza", "capturas", modo)
        self._p.definir("limpeza", "dias_capturas", int(dias))

    def abrir_registros(self) -> None:
        self._registros.mkdir(exist_ok=True)
        interface.abrir(self._registros)

    def guardar_token(self, token: str) -> None:
        token = token.strip()
        if len(token) < 20 or any(c.isspace() for c in token):
            raise ValueError("Isso não parece um token de acesso.")
        credenciais.guardar(credenciais.META, token)

    def apagar_token(self) -> None:
        credenciais.apagar(credenciais.META)

    def adicionar_meta(self, grupo: str, valor: str) -> None:
        if grupo == "contas":
            numero = valor.strip().removeprefix("act_")
            if not numero.isdigit():
                raise ValueError("Informe o número da conta de anúncios, como act_1234567890.")
            chave = f"act_{numero}"
        elif grupo == "dominios":
            chave = normalizar_site(valor)
        else:
            raise ValueError("Grupo desconhecido.")
        self._p.definir("meta", grupo, {**self._p.valor("meta", grupo), chave: ""})

    def remover_meta(self, grupo: str, chave: str) -> None:
        if grupo not in ("contas", "dominios"):
            raise ValueError("Grupo desconhecido.")
        self._p.definir("meta", grupo, {c: n for c, n in self._p.valor("meta", grupo).items() if c != chave})

    def testar_meta(self) -> str:
        """Só leitura: confere o token, as permissões e as contas."""
        try:
            r = MetaAds(self._p, lambda: credenciais.ler(credenciais.META), lambda _: False).situacao()
        except (ErroMeta, OSError) as e:
            raise ValueError(str(e)) from None
        linhas = [f"{c}: {d.get('erro') or d.get('name', '') + ' (' + d.get('currency', '?') + ')'}"
                  for c, d in r["contas"].items()] or ["Nenhuma conta autorizada ainda."]
        if r["faltam_permissoes"]:
            linhas.append("Faltam permissões no token: " + ", ".join(r["faltam_permissoes"]))
        return "Conexão funcionando.\n" + "\n".join(linhas)

    # --- fim

    def _encerrar(self) -> None:
        """Para a tarefa e fecha o Claude. Não fica preso se ele não responder."""
        self._fechando = True
        self._sessao.parar("interface fechada")
        self._pedidos.put(("fim", None, None))
        self._trabalho.join(15)


class JanelaWeb:
    """A janela da interface, vista pela Ponte."""

    def __init__(self, janela, ponte: Ponte):
        self._w, self._ponte = janela, ponte
        self._nativa = interface.JanelaNativa(janela)
        janela.events.shown += self._nativa.estilizar
        janela.events.loaded += self._carregada
        janela.events.closing += self._fechar
        janela.events.minimized += lambda: self._economizar(True)
        janela.events.restored += lambda: self._economizar(False)
        janela.events.maximized += lambda: self._economizar(False)

    @property
    def id(self) -> int:
        return self._nativa.id

    def _carregada(self) -> None:
        from webview.dom import DOMEventHandler

        self._w.dom.document.events.drop += DOMEventHandler(self._ponte._soltar, prevent_default=True)

    def entregar(self, lote: list[dict]) -> None:
        self._w.run_js(f"window.Kronos && Kronos.receber({json.dumps(lote)})")

    def minimizada(self) -> bool:
        return self._nativa.minimizada()

    def minimizar(self) -> None:
        self._nativa.minimizar()

    def trazer(self, no_topo: bool = False) -> None:
        self._nativa.trazer(no_topo)

    def soltar_topo(self) -> None:
        self._nativa.soltar_topo()

    def _economizar(self, fora: bool) -> None:
        self._ponte._emitir("janela", {"minimizada": self.minimizada()})
        self._nativa.economizar(fora)

    def escolher_arquivos(self, so_imagens: bool = False, tipo: str = "") -> tuple[str, ...]:
        from webview import FileDialog

        tipos = ("Skill (*.md)",) if tipo == "skill" else ("Imagens (*.png;*.jpg;*.jpeg;*.webp)",) if so_imagens else ()
        return self._w.create_file_dialog(FileDialog.OPEN, allow_multiple=tipo != "skill", file_types=tipos) or ()

    def salvar_arquivo(self, nome: str) -> str | None:
        from webview import FileDialog

        escolha = self._w.create_file_dialog(FileDialog.SAVE, save_filename=nome, file_types=("Skill (*.md)",))
        return (escolha if isinstance(escolha, str) else escolha[0]) if escolha else None

    def escolher_pasta(self) -> str | None:
        from webview import FileDialog

        escolha = self._w.create_file_dialog(FileDialog.FOLDER)
        return (escolha if isinstance(escolha, str) else escolha[0]) if escolha else None

    def _fechar(self) -> bool | None:
        if self._ponte._fechando:
            return None
        self._ponte._fechando = True
        self._ponte._emitir("encerrando")

        def fechar() -> None:
            self._ponte._encerrar()
            self._w.destroy()
        threading.Thread(target=fechar, daemon=True).start()
        return False  # a janela fecha quando o Claude tiver terminado


def mostrar(ponte: Ponte, ao_abrir: Callable[[JanelaWeb], None] | None = None, dados: Path = DADOS) -> None:
    """Abre a janela e só volta quando ela fechar."""
    import webview

    interface.identificar()
    webview.settings["ALLOW_FILE_URLS"] = False  # a página lê apenas os arquivos da própria pasta
    x, y, w, h = interface.area_util()
    largura, altura = int(min(1180, w - 32)), int(min(800, h - 32))
    janela = webview.create_window(
        TITULO_CHAT, (WEB / "index.html").as_uri(), js_api=ponte, width=largura, height=altura,
        x=int(x + (w - largura) / 2), y=int(y + (h - altura) / 2),
        min_size=(560, 480),
        background_color="#000000", text_select=True, zoomable=True)
    web = JanelaWeb(janela, ponte)
    ponte._ligar(web)
    webview.start(func=(lambda: ao_abrir(web)) if ao_abrir else None, gui=interface.MOTOR_WEB, private_mode=False,
                  storage_path=str(dados), icon=str(WEB / interface.ICONE),
                  localization={"windows.fileFilter.allFiles": "Todos os arquivos"})


def abrir(config: Config) -> int:
    import asyncio

    from .cerebros import criar_cerebro
    from .cerebros.claude_sdk import estado_login, listar_modelos

    if interface.ja_aberto(TITULO_CHAT):
        return 0
    interface.sem_terminais()
    claude = config.cerebro == "claude"
    sessao = Sessao(config, criar_cerebro(config), conversas=historico.PASTA, skills=skills.Acervo())  # antes da janela: define a escala
    mostrar(Ponte(sessao, config, (lambda: asyncio.run(listar_modelos())) if claude else None,
                  estado_login if claude else None))
    return 0
