"""Cérebro Claude, pelo Claude Agent SDK oficial (que executa o Claude Code oficial)."""
from __future__ import annotations

import asyncio
import base64
import json
import os
import subprocess
from pathlib import Path
from typing import Sequence

import claude_agent_sdk
from claude_agent_sdk import (AssistantMessage, ClaudeAgentOptions, ClaudeSDKClient, ResultMessage,
                              StreamEvent, SystemMessage, TextBlock, create_sdk_mcp_server, tool)

from ..anexos import Anexo, blocos
from ..config import RAIZ, Config
from ..ferramentas import do_modo
from ..motor import Motor
from ..parada import ExecucaoParada
from ..sistema import regras
from ..velocidade import esforco
from .base import Cerebro, ResultadoTarefa, instrucoes

CLAUDE_EXE = Path(claude_agent_sdk.__file__).parent / "_bundled" / regras.CLAUDE

# Credenciais cobradas por uso, fora da assinatura.
VARIAVEIS_PAGAS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE",
                   "ANTHROPIC_FEDERATION_RULE_ID", "CLAUDE_CODE_USE_BEDROCK",
                   "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY")
MANTER = {*VARIAVEIS_PAGAS, "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CONFIG_DIR"}


def limpar_ambiente() -> None:
    """Se o agente for aberto de dentro do Claude Code/Desktop, não herda aquela sessão."""
    for nome in list(os.environ):
        if nome.startswith(("CLAUDE", "ANTHROPIC_")) and nome not in MANTER:
            del os.environ[nome]


def estado_login() -> dict:
    limpar_ambiente()
    r = subprocess.run([str(CLAUDE_EXE), "auth", "status", "--json"], capture_output=True,
                       text=True, encoding="utf-8", timeout=60,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(f"Não foi possível consultar o login: {r.stderr or r.stdout}") from None


def verificar_credencial(config: Config) -> str:
    """Garante que nada seja cobrado por API sem autorização. Devolve o método usado."""
    if not config.permitir_api_paga:
        pagas = [v for v in VARIAVEIS_PAGAS if os.environ.get(v)]
        if pagas:
            raise RuntimeError(
                f"{', '.join(pagas)} geraria cobrança por uso. Remova a variável ou, se você "
                "autoriza o gasto, defina permitir_api_paga como true no config.json.")
    estado = estado_login()
    if not estado.get("loggedIn"):
        raise RuntimeError(f"Claude Code sem login. Execute: {regras.COMANDO} login")
    metodo = str(estado.get("authMethod"))
    if not config.permitir_api_paga and metodo not in ("claude.ai", "oauth_token"):
        raise RuntimeError(
            f"O login atual ({metodo}) pode gerar cobrança por uso de API. Entre com a conta da "
            f"assinatura ({regras.COMANDO} login) ou autorize em permitir_api_paga.")
    return metodo


async def listar_modelos() -> list[dict]:
    """Modelos que a conta conectada pode usar. Não envia mensagem nem gasta tokens."""
    limpar_ambiente()
    opcoes = ClaudeAgentOptions(tools=[], setting_sources=[], strict_mcp_config=True,
                                cli_path=CLAUDE_EXE, cwd=RAIZ)
    async with ClaudeSDKClient(opcoes) as cliente:
        return (await cliente.get_server_info() or {}).get("models") or []


def resolver_modelo(pedido: str, modelos: list[dict]) -> str:
    """Aceita o identificador, o apelido (sonnet) ou o nome (Sonnet 5.5)."""
    for m in modelos:
        if pedido.strip().lower() in (str(m.get(c, "")).lower()
                                      for c in ("resolvedModel", "value", "displayName")):
            return m["resolvedModel"]
    nomes = sorted({m["resolvedModel"] for m in modelos})
    raise ValueError(f"Modelo {pedido} não disponível nesta conta. Disponíveis: {', '.join(nomes)}")


class CerebroClaude(Cerebro):
    def __init__(self, config: Config):
        self.config = config
        self._cliente: ClaudeSDKClient | None = None  # aberto enquanto durar a conversa
        self._motor: Motor | None = None              # o da mensagem atual
        self._modelo, self._modo = "", ("", "", False)  # ver _modo_de
        self._skills: dict[str, str] = {}  # o que esta conexão já recebeu
        self._turnos = 0
        self._totais: dict[str, int] = {}  # desde o início da conversa
        self._antes: dict[str, int] = {}   # idem, até a mensagem anterior

    async def executar(self, tarefa: str, motor: Motor, contexto: str = "",
                       anexos: Sequence[Anexo] = ()) -> ResultadoTarefa:
        self._motor, self._turnos = motor, 0
        if self._cliente and self._modo != self._modo_de(motor):
            await self.encerrar()  # instruções e ferramentas são fixas em cada conexão
        if contexto and self._cliente is None:
            tarefa = ("[Conversa anterior com este usuário, retomada pelo aplicativo. Serve de contexto; não "
                      f"refaça o que já foi feito.]\n{contexto}\n[Fim da conversa anterior]\n\n"
                      f"Mensagem atual do usuário:\n{tarefa}")
        await self._conectar(motor)
        if skills := motor.skills.mensagem(self._skills):
            tarefa = f"{skills}\n\n[Mensagem do usuário]\n{tarefa}"
        motor.parada.conferir()
        self._antes = dict(self._totais)
        trabalho = asyncio.create_task(self._conversar(tarefa, motor, anexos))
        while not trabalho.done() and not motor.parada.acionada:
            await asyncio.wait([trabalho], timeout=0.1)
        if motor.parada.acionada:
            await self._interromper(trabalho)
            motor.parada.conferir()
        try:
            return trabalho.result()
        except Exception:
            await self.encerrar()  # conexão em estado desconhecido: a próxima mensagem abre outra
            raise

    @staticmethod
    def _modo_de(motor: Motor) -> tuple[str, str, bool]:
        return motor.modo, motor.velocidade, bool(motor.skills)

    async def _conectar(self, motor: Motor) -> None:
        if self._cliente is None:
            metodo = await asyncio.to_thread(verificar_credencial, self.config)
            cliente = ClaudeSDKClient(self._opcoes(motor))
            await cliente.connect()
            self._cliente, self._modelo, self._totais = cliente, self.config.modelo, {}
            self._modo, self._skills = self._modo_de(motor), {}
            modelos = (await cliente.get_server_info() or {}).get("models") or []
            if modelos:
                try:
                    resolver_modelo(self.config.modelo, modelos)
                except ValueError:
                    await self.encerrar()
                    raise
            motor.registro.evento("modelo", f"{self.config.modelo} (login: {metodo})")
        elif self._modelo != self.config.modelo:
            await self._cliente.set_model(self.config.modelo)
            self._modelo = self.config.modelo
            motor.registro.evento("modelo", self.config.modelo)

    async def _interromper(self, trabalho: asyncio.Task) -> None:
        """O motor já não executa nada. Aqui só se encerra a resposta do modelo, de preferência
        mantendo a conversa; se ele não confirmar, a conexão é fechada."""
        try:
            if not trabalho.done():
                await asyncio.wait_for(self._cliente.interrupt(), 5)
                await asyncio.wait([trabalho], timeout=5)
        except Exception:
            pass
        if trabalho.done() and not trabalho.cancelled() and trabalho.exception() is None:
            return
        trabalho.cancel()
        await asyncio.wait([trabalho], timeout=5)
        await self.encerrar()

    async def encerrar(self) -> None:
        cliente, self._cliente = self._cliente, None
        if cliente:
            await cliente.disconnect()

    def _opcoes(self, motor: Motor) -> ClaudeAgentOptions:
        def adaptar(nome: str, descricao: str, esquema: dict):
            @tool(nome, descricao, esquema)
            async def chamar(args):
                try:
                    r = await asyncio.to_thread(self._motor.executar, nome, args)
                except ExecucaoParada as e:
                    return {"content": [{"type": "text", "text": str(e)}], "is_error": True}
                conteudo = [{"type": "text", "text": r.texto}]
                if r.imagem:
                    conteudo.append({"type": "image", "mimeType": "image/jpeg",
                                     "data": base64.b64encode(r.imagem).decode()})
                return {"content": conteudo, "is_error": r.erro and not r.imagem}  # a API não aceita imagem em erro
            return chamar

        disponiveis = do_modo(motor.modo, bool(motor.skills))
        ferramentas = [adaptar(n, d, e) for n, (d, e) in disponiveis.items()]
        return ClaudeAgentOptions(
            model=self.config.modelo,
            effort=esforco(motor.velocidade, self.config.esforco),
            system_prompt=instrucoes(self.config, motor.permissoes, motor.modo, motor.velocidade, bool(motor.skills)),
            tools=[],              # sem terminal, arquivos ou web nativos do Claude Code
            setting_sources=[],    # ignora configurações, hooks e plugins do usuário
            mcp_servers={"pc": create_sdk_mcp_server("pc", tools=ferramentas)},
            strict_mcp_config=True,
            allowed_tools=[f"mcp__pc__{n}" for n in disponiveis],
            permission_mode="dontAsk",  # o que não está em allowed_tools é negado
            # Não guarda a conversa (com as capturas) em ~/.claude/projects.
            extra_args={"no-session-persistence": None},
            max_buffer_size=20 * 1024 * 1024,  # capturas em base64
            include_partial_messages=True,     # a resposta aparece enquanto é escrita
            cli_path=CLAUDE_EXE,
            cwd=RAIZ,
        )

    async def _conversar(self, tarefa: str, motor: Motor, anexos: Sequence[Anexo]) -> ResultadoTarefa:
        cliente = self._cliente
        conteudo = await asyncio.to_thread(blocos, anexos) if anexos else []
        if conteudo:
            async def mensagem():
                yield {"type": "user", "parent_tool_use_id": None, "message": {
                    "role": "user", "content": [*conteudo, {"type": "text", "text": tarefa}]}}
            await cliente.query(mensagem())
        else:
            await cliente.query(tarefa)
        resultado = await self._receber(cliente, motor)
        if resultado.sucesso and motor.plano.pendentes and not motor.parada.acionada:
            motor.registro.evento("plano", "Há etapas em aberto; pedindo a conclusão")
            await cliente.query(
                "[Aviso automático do aplicativo] Estas etapas do seu plano seguem pendentes:\n- "
                + "\n- ".join(motor.plano.pendentes)
                + "\nConclua o que faltar. O que já estiver feito, marque com a evidência; o que "
                "não for possível ou depender de resposta do usuário, marque como impedido. O usuário "
                "já leu o seu relato: não o repita. Termine com uma frase curta, só com o que mudou.")
            resultado = await self._receber(cliente, motor)
            if motor.plano.pendentes:
                resultado.sucesso = False
        return resultado

    async def _receber(self, cliente: ClaudeSDKClient, motor: Motor) -> ResultadoTarefa:
        async for msg in cliente.receive_response():
            if isinstance(msg, SystemMessage) and msg.subtype == "init":
                extras = [t for t in msg.data.get("tools", []) if not t.startswith("mcp__pc__")]
                if extras:
                    raise RuntimeError(f"Ferramentas inesperadas habilitadas: {extras}")
            elif isinstance(msg, StreamEvent):
                delta = msg.event.get("delta") or {}
                if delta.get("type") == "text_delta" and not motor.parada.acionada:
                    motor.registro.parcial(delta.get("text", ""))
            elif isinstance(msg, AssistantMessage):
                for bloco in msg.content:
                    if isinstance(bloco, TextBlock) and bloco.text.strip() and \
                            not motor.parada.acionada:
                        motor.registro.evento("agente", bloco.text.strip())
            elif isinstance(msg, ResultMessage):
                relato = msg.result or "; ".join(msg.errors or []) or msg.subtype
                return ResultadoTarefa(not msg.is_error, relato, self._uso(msg))
        raise RuntimeError("O Claude Code encerrou sem devolver um resultado.")

    def _uso(self, msg: ResultMessage) -> dict:
        """Gasto desta mensagem. model_usage acumula desde o início da conversa."""
        self._turnos += msg.num_turns
        soma = {"entrada": "inputTokens", "cache_lido": "cacheReadInputTokens",
                "cache_gravado": "cacheCreationInputTokens", "saida": "outputTokens"}
        modelos = (msg.model_usage or {}).values()
        self._totais = {n: sum(m.get(c) or 0 for m in modelos) for n, c in soma.items()}
        return {"turnos": self._turnos,
                **{n: max(0, v - self._antes.get(n, 0)) for n, v in self._totais.items()}}
