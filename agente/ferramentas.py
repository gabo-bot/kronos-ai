"""Ferramentas oferecidas ao cérebro, em JSON Schema puro (sem depender de fornecedor)."""
from __future__ import annotations

from .sistema import regras

from typing import Any


def _esquema(obrigatorios: list[str], **props) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": obrigatorios,
            "additionalProperties": False}


_X = {"type": "integer", "minimum": 0}
_TEXTO = {"type": "string", "minLength": 1}
TECLA = (r"(ctrl|alt|shift|enter|tab|esc|espaco|backspace|delete|insert|home|end|pageup|pagedown|"
         r"cima|baixo|esquerda|direita|f([1-9]|1[0-2])|[a-z0-9-])")

ACOES = ["clicar", "duplo_clique", "clique_direito", "preencher", "escolher", "marcar", "desmarcar",
         "opcoes", "teclas", "esperar_texto", "digitar", "rolar"]

# Modos de execução, escolhidos pelo usuário. Um nunca usa as ferramentas do outro.
VISUAL, API = "visual", "api"
MODOS = {VISUAL: "Controle visual", API: "Integração por API"}
_SO_API = {"meta_ads"}
_NO_MODO_API = _SO_API | {"plano", "listar_pasta", "ler_arquivo", "esperar", "pedir_autorizacao", "usar_skill", "converter_moeda"}


def do_modo(modo: str, skills: bool = False) -> dict[str, tuple[str, dict[str, Any]]]:
    """Sem skills ativas, nada sobre elas é enviado ao modelo."""
    return {n: f for n, f in FERRAMENTAS.items() if (n in _NO_MODO_API if modo == API else n not in _SO_API)
            and (skills or n != "usar_skill")}


FERRAMENTAS: dict[str, tuple[str, dict[str, Any]]] = {
    "plano": (
        "Registra o plano da tarefa. definir: lista de etapas verificáveis (3 a 10). concluir ou "
        "impedir: marca etapas, com a evidência observada; várias de uma vez em `feitas`. ver: mostra o plano.",
        _esquema(["acao"], acao={"enum": ["definir", "concluir", "impedir", "ver"]},
                 etapas={"type": "array", "items": _TEXTO, "minItems": 1, "maxItems": 20},
                 etapa={"type": "integer", "minimum": 1}, evidencia={"type": "string"},
                 feitas={"type": "array", "minItems": 1, "items": _esquema(
                     ["etapa", "evidencia"], etapa={"type": "integer", "minimum": 1}, evidencia=_TEXTO)})),
    "abrir": (
        "Abre exatamente um destes: aplicativo instalado (nome, como no menu Iniciar), url http(s) em "
        "uma aba do navegador do agente, pasta no Explorador, ou arquivo no programa padrão (caminhos "
        "completos). O que ainda não "
        "estiver autorizado é perguntado ao usuário automaticamente.",
        _esquema([], aplicativo=_TEXTO, url={"type": "string", "maxLength": 2000}, pasta=_TEXTO,
                 arquivo=_TEXTO)),
    "listar_janelas": (
        "Lista, uma a uma, as janelas abertas neste instante, inclusive minimizadas e várias do mesmo "
        "programa, com id, título, perfil e PID. Se o navegador mostrar o número ou nome do perfil, ele "
        "aparece em 'perfil'.", _esquema([])),
    "focar_janela": (
        "Alterna para uma janela já aberta, mesmo minimizada ou atrás de outras, e confirma que é ela que "
        "está na frente. Informe `janela` (id de listar_janelas) ou `titulo` (parte do título, ou o perfil). "
        "Com várias janelas do mesmo programa, use o id.",
        _esquema([], janela={"type": "integer", "minimum": 1}, titulo=_TEXTO)),
    "pedir_acesso": (
        "Pede ao usuário acesso ao que já está aberto: uma `janela` (id de listar_janelas) ou, se o programa "
        "só tiver uma, pelo `processo`. Inclui o navegador pessoal dele "
        f"({regras.EXEMPLOS}). Use o navegador pessoal só se a tarefa depender das "
        "contas ou abas do usuário.",
        _esquema(["motivo"], janela={"type": "integer", "minimum": 1}, processo={"type": "string", "pattern": regras.PROCESSO},
                 motivo=_TEXTO)),
    "abas": ("Lista, ativa ou fecha abas da janela ativa. O número vem de listar.",
             _esquema(["acao"], acao={"enum": ["listar", "ativar", "fechar"]},
                      numero={"type": "integer", "minimum": 1})),
    "ver_elementos": (
        "Lê a janela ativa como texto: id, tipo, nome, valor e estado de cada elemento. É a forma "
        "mais barata e precisa de observar. `filtro` mostra só o que contém o texto.",
        _esquema([], filtro=_TEXTO)),
    "agir": (
        "Executa passos em sequência na janela ativa, confere cada um e devolve só o que mudou na "
        "janela. Para no primeiro que falhar. Agrupe em uma chamada tudo o que já souber fazer. "
        "`alvo` é o id ou o nome do elemento (o nome serve para elementos que só vão aparecer após "
        "um passo anterior; aceita tipo:nome, como botão:Salvar). Rola até o alvo sozinho.\n"
        "preencher: substitui o conteúdo do campo por `valor` e confere. escolher: opção `valor` de "
        "uma lista. opcoes: mostra as opções da lista. marcar/desmarcar: não altera se já estiver "
        "assim. teclas: combinação em `valor`, como ctrl+s. esperar_texto: aguarda `valor` aparecer. "
        "digitar: `valor` no cursor, sem apagar.\n"
        "Em janelas que não expõem elementos, o alvo pode ser um texto visível, e clicar, preencher e rolar "
        "(`valor`: baixo 5) aceitam `x` e `y` da última captura no lugar do alvo. Vários passos por posição "
        "cabem na mesma chamada; se a tela tiver mudado em um ponto, o passo não é feito e vem a captura nova.",
        _esquema(["passos"], passos={
            "type": "array", "minItems": 1, "maxItems": 40,
            "items": _esquema(["acao"], acao={"enum": ACOES},
                              alvo={"type": ["integer", "string"]}, x=_X, y=_X,
                              valor={"type": "string", "maxLength": 5000})})),
    "ver_tela": (
        "Captura a tela em imagem. Use para conferir visualmente um marco importante ou quando "
        "ver_elementos não bastar.", _esquema([])),
    "ampliar": ("Amplia uma região da última captura, para ler detalhes.", _esquema(
        ["x", "y", "largura", "altura"], x=_X, y=_X,
        largura={"type": "integer", "minimum": 20}, altura={"type": "integer", "minimum": 20})),
    "clicar": ("Clica em um ponto da última captura. Prefira agir.", _esquema(
        ["x", "y"], x=_X, y=_X, botao={"enum": ["esquerdo", "direito", "meio"]},
        vezes={"type": "integer", "minimum": 1, "maximum": 3})),
    "mover_mouse": ("Leva o mouse a um ponto da última captura, sem clicar.",
                    _esquema(["x", "y"], x=_X, y=_X)),
    "rolar": ("Gira a roda do mouse sobre um ponto da última captura.", _esquema(
        ["x", "y", "direcao"], x=_X, y=_X, direcao={"enum": ["cima", "baixo"]},
        passos={"type": "integer", "minimum": 1, "maximum": 20})),
    "digitar": ("Digita no cursor da janela ativa, sem apagar nada. Quebra de linha é Enter.",
                _esquema(["texto"], texto={"type": "string", "minLength": 1, "maxLength": 5000})),
    "area_transferencia": (
        "ler: texto copiado durante esta execução. escrever: coloca texto para colar com ctrl+v.",
        _esquema(["acao"], acao={"enum": ["ler", "escrever"]},
                 texto={"type": "string", "maxLength": 20000})),
    "listar_pasta": ("Lista o conteúdo de uma pasta. Sem caminho, mostra as já autorizadas.",
                     _esquema([], caminho=_TEXTO)),
    "ler_arquivo": (
        "Lê o conteúdo de um arquivo sem abri-lo na tela: PDF, Word, Excel, CSV, textos, código e imagens. Arquivos "
        "longos vêm em partes: `parte` escolhe qual, e `buscar` mostra só as linhas com o termo. `pagina` lê uma "
        "página de PDF, com a imagem se for digitalizada.",
        _esquema(["caminho"], caminho=_TEXTO, parte={"type": "integer", "minimum": 1}, buscar=_TEXTO,
                 pagina={"type": "integer", "minimum": 1})),
    "organizar_arquivos": (
        "criar_pasta, copiar ou mover (também serve para renomear), com caminhos completos. Nunca "
        "substitui o que já existe e não exclui.",
        _esquema(["acao", "destino"], acao={"enum": ["criar_pasta", "copiar", "mover"]}, origem=_TEXTO,
                 destino=_TEXTO)),
    "meta_ads": (
        "API oficial de anúncios da Meta. Comece por situacao (contas e limites autorizados). consultar: "
        "lê `o_que`; interesses, locais usam `busca`. criar: `tipo` com `dados` nos campos da Marketing "
        "API v27.0, na ordem campanha, conjunto, criativo, anuncio. Tudo nasce pausado: não envie status. "
        "Valores vão em orcamento_diario e bid, na moeda da conta (50.5), nunca em dados. CBO: orçamento "
        "e bid_strategy na campanha; ABO: em cada conjunto. O bid é sempre por conjunto. enviar_imagem: "
        "devolve image_hash. Não ativa, edita nem exclui.",
        _esquema(["acao"], acao={"enum": ["situacao", "consultar", "criar", "enviar_imagem"]},
                 conta={"type": "string", "pattern": r"^(act_)?\d+$"},
                 o_que={"enum": ["campanhas", "conjuntos", "anuncios", "criativos", "imagens", "pixels",
                                 "publicos", "resultados", "paginas", "interesses", "locais"]},
                 busca=_TEXTO, tipo={"enum": ["campanha", "conjunto", "criativo", "anuncio"]},
                 dados={"type": "object"}, arquivo=_TEXTO,
                 orcamento_diario={"type": "number", "exclusiveMinimum": 0},
                 bid={"type": "number", "exclusiveMinimum": 0})),
    "escolher_arquivos": (
        "Responde ao diálogo Abrir ou Salvar do sistema já aberto, com caminhos completos. Para vários arquivos, mande "
        "todos em uma só chamada: são selecionados juntos e confirmados uma vez. `limite` é o máximo por carregamento "
        "que a interface informar, se informar; o que passar dele volta na resposta como pendente, para o próximo lote. "
        "Não confunda com o máximo de mídias por anúncio, que não limita o carregamento.",
        _esquema(["caminhos"], caminhos={"type": "array", "minItems": 1, "maxItems": 200, "items": _TEXTO},
                 limite={"type": "integer", "minimum": 1})),
    "converter_moeda": (
        "Converte valores entre real e dólar pela cotação oficial, sem navegador, e informa a cotação, a fonte e a data. "
        "`de` é a moeda dos `valores`.",
        _esquema(["valores", "de"], valores={"type": "array", "minItems": 1, "maxItems": 50,
                                             "items": {"type": "number", "minimum": 0, "maximum": 1e12}},
                 de={"enum": ["BRL", "USD"]})),
    "esperar": (
        "Aguarda a tela mudar e parar, por no máximo `segundos`, e devolve o que mudou. `exato` cumpre o tempo todo.",
        _esquema(["segundos"], segundos={"type": "number", "minimum": 0.1, "maximum": 15},
                 exato={"type": "boolean"})),
    "pedir_autorizacao": (
        "Pergunta Sim/Não ao usuário antes de uma ação sensível que não esteja nas autorizações "
        "prévias, exceto cliques em botões, que já são perguntados sozinhos. Descreva o que será feito, com quais dados e o efeito. Vale só para essa ação.",
        _esquema(["acao"], acao={"type": "string", "minLength": 10, "maxLength": 1000})),
    "usar_skill": ("Traz as instruções de uma skill da lista de skills disponíveis.", _esquema(["nome"], nome=_TEXTO)),
}
