"""Marketing API oficial da Meta: consulta e criação de campanhas PAUSADAS.

O modelo escolhe nomes, público e criativos; este módulo impõe, em código:
- só contas, domínios e valores que o usuário cadastrou na aba Meta Ads;
- tudo nasce PAUSED, e só se acrescentam itens a campanhas que estejam PAUSED;
- não existe função para ativar, editar ou excluir: isso é feito pelo usuário, na Meta;
- campanha e conjunto passam antes por validate_only;
- o token nunca aparece em resultado, registro, endereço ou mensagem de erro.

Versão conferida em 2026-12-12: v27.0 era a mais alta aceita por graph.facebook.com.
"""
from __future__ import annotations

import base64
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, Callable

from .config import RAIZ
from .permissoes import Permissoes, gravar_json

VERSAO = "v27.0"
BASE = f"https://graph.facebook.com/{VERSAO}/"
CRIADOS = RAIZ / "meta_criados.json"
# Moedas sem centavos: o valor da API é a própria unidade.
SEM_CENTAVOS = {"CLP", "COP", "CRC", "HUF", "ISK", "IDR", "JPY", "KRW", "PYG", "TWD", "VND"}
CAMPOS = {
    "campanha": {"name", "objective", "special_ad_categories", "special_ad_category_country",
                 "buying_type", "bid_strategy", "is_adset_budget_sharing_enabled"},
    "conjunto": {"name", "campaign_id", "billing_event", "optimization_goal", "targeting",
                 "promoted_object", "bid_strategy", "destination_type", "start_time", "end_time",
                 "attribution_spec", "is_dynamic_creative", "dsa_beneficiary", "dsa_payor"},
    "criativo": {"name", "object_story_spec", "url_tags", "asset_feed_spec", "object_story_id",
                 "degrees_of_freedom_spec", "contextual_multi_ads"},
    "anuncio": {"name", "adset_id", "creative", "tracking_specs", "conversion_domain"},
}
CAMINHOS = {"campanha": "campaigns", "conjunto": "adsets", "criativo": "adcreatives", "anuncio": "ads"}
LISTAS = {"campanhas": ("campaigns", "name,status,effective_status,objective,daily_budget,bid_strategy"),
          "conjuntos": ("adsets", "name,status,campaign_id,daily_budget,bid_amount,optimization_goal,targeting"),
          "anuncios": ("ads", "name,status,adset_id,creative{id,name}"),
          "criativos": ("adcreatives", "name,object_story_spec,url_tags"),
          "imagens": ("adimages", "name,hash,width,height"),
          "pixels": ("adspixels", "name"),
          "publicos": ("customaudiences", "name,subtype"),
          "resultados": ("insights", "campaign_name,impressions,clicks,spend,ctr,cpc")}
IMAGENS = {".jpg", ".jpeg", ".png"}
_LIMITE_USO = {4, 17, 32, 341, 368, 613, 80000, 80003, 80004, 80014}
_URL = re.compile(r"https?://[^\s\"'<>]+", re.I)


class ErroMeta(Exception):
    pass


def _limpar(dados: Any) -> Any:
    """Tira tokens e endereços de paginação (que trazem o token) das respostas."""
    if isinstance(dados, dict):
        return {k: _limpar(v) for k, v in dados.items() if k not in ("access_token", "paging")}
    return [_limpar(v) for v in dados] if isinstance(dados, list) else dados


def _http(metodo: str, caminho: str, dados: dict[str, Any], token: str) -> dict:
    corpo = urllib.parse.urlencode({k: v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
                                    for k, v in dados.items()})
    url = BASE + caminho + (f"?{corpo}" if metodo == "GET" and corpo else "")
    pedido = urllib.request.Request(url, method=metodo, data=corpo.encode() if metodo == "POST" else None,
                                    headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(pedido, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            erro = json.loads(e.read())["error"]
        except (ValueError, KeyError):
            raise ErroMeta(f"A Meta respondeu {e.code}.") from None
        texto = erro.get("error_user_msg") or erro.get("message", "")
        if erro.get("code") in _LIMITE_USO:
            texto = f"A Meta limitou ou bloqueou temporariamente os pedidos. Não insista: {texto}"
        raise ErroMeta(f"{texto} (código {erro.get('code')}/{erro.get('error_subcode', '-')})") from None
    except (urllib.error.URLError, TimeoutError) as e:
        aviso = " Pode ter sido criado: consulte antes de repetir." if metodo == "POST" else ""
        raise ErroMeta(f"Sem resposta da Meta ({type(e).__name__}).{aviso}") from None


class MetaAds:
    def __init__(self, permissoes: Permissoes, ler_token: Callable[[], str | None],
                 autorizar: Callable[[str], bool], http: Callable = _http, criados: Path = CRIADOS):
        """autorizar(conta): pergunta ao usuário, uma vez por conversa, se pode criar na conta."""
        self._permissoes, self._ler_token, self._autorizar = permissoes, ler_token, autorizar
        self._http, self._criados = http, criados

    # --- leitura

    def _pedir(self, metodo: str, caminho: str, **dados) -> dict:
        token = self._ler_token()
        if not token:
            raise ErroMeta("Integração não configurada. O usuário precisa informar o token em "
                           "Configurações, na aba Meta Ads.")
        return _limpar(self._http(metodo, caminho, dados, token))

    def _conta(self, conta: str | None) -> str:
        contas = self._permissoes.grupo("meta")["contas"]
        if conta and not conta.startswith("act_"):
            conta = f"act_{conta}"
        if conta not in contas:
            raise ErroMeta(f"Conta não autorizada. Autorizadas: {', '.join(contas) or 'nenhuma'}. Só o "
                           "usuário acrescenta contas, em Configurações, na aba Meta Ads.")
        return conta

    def situacao(self) -> dict:
        m = self._permissoes.grupo("meta")
        concedidas = {p["permission"] for p in self._pedir("GET", "me/permissions").get("data", [])
                      if p.get("status") == "granted"}
        contas = {}
        for c in m["contas"]:
            try:
                contas[c] = self._pedir("GET", c, fields="name,currency,account_status,timezone_name")
            except ErroMeta as e:
                contas[c] = {"erro": str(e)}
        return {"contas": contas, "faltam_permissoes": sorted({"ads_management", "ads_read"} - concedidas),
                "limites_na_moeda_da_conta": {k: m[k] for k in ("orcamento_campanha", "orcamento_dia",
                                                               "bid_maximo")},
                "dominios_de_destino": list(m["dominios"]), "regra": "tudo é criado pausado"}

    def consultar(self, conta: str | None, o_que: str, busca: str = "") -> Any:
        if o_que == "paginas":
            return self._pedir("GET", "me/accounts", fields="id,name,instagram_business_account")
        if o_que in ("interesses", "locais"):
            if not busca:
                raise ErroMeta("Informe o texto da busca.")
            tipo = {"interesses": "adinterest", "locais": "adgeolocation"}[o_que]
            return self._pedir("GET", "search", type=tipo, q=busca, limit="25", locale="pt_BR")
        caminho, campos = LISTAS[o_que]
        extra = {"level": "campaign", "date_preset": "last_7d"} if o_que == "resultados" else {}
        return self._pedir("GET", f"{self._conta(conta)}/{caminho}", fields=campos, limit="100", **extra)

    # --- criação

    def criar(self, conta: str | None, tipo: str, dados: dict[str, Any],
              orcamento_diario: float | None = None, bid: float | None = None) -> dict:
        conta = self._conta(conta)
        proibidos = set(dados) - CAMPOS[tipo]
        if proibidos:
            raise ErroMeta(f"Campos não aceitos em {tipo}: {', '.join(sorted(proibidos))}. Orçamento e "
                           "bid vão em orcamento_diario e bid; o status é sempre pausado.")
        self._checar_destinos(dados)
        dados = dict(dados)
        if tipo != "criativo":
            dados["status"] = "PAUSED"
        novo_gasto = 0.0
        if tipo in ("campanha", "conjunto"):
            novo_gasto = self._valores(conta, tipo, dados, orcamento_diario, bid)
        elif orcamento_diario is not None or bid is not None:
            raise ErroMeta("Orçamento e bid só se aplicam a campanha e conjunto.")
        if tipo == "anuncio":
            pai = self._meu(str(dados.get("adset_id", "")), conta, "campaign_id")
            self._meu(str(pai.get("campaign_id", "")), conta, "status", pausado=True)
        if not self._autorizar(conta):
            raise ErroMeta("O usuário não autorizou criar nesta conta. Não tente contornar.")
        caminho = f"{conta}/{CAMINHOS[tipo]}"
        if tipo in ("campanha", "conjunto"):
            self._pedir("POST", caminho, **dados, execution_options=["validate_only"])
        criado = self._pedir("POST", caminho, **dados)
        self._anotar(conta, tipo, criado.get("id", ""), novo_gasto)
        if tipo != "criativo":
            try:
                real = self._pedir("GET", criado["id"], fields="status").get("status")
            except ErroMeta as e:
                return {"id": criado["id"], "status": f"criado com status PAUSED, mas a conferência falhou: {e} "
                        "Não crie de novo; consulte antes."}
            if real != "PAUSED":
                raise ErroMeta(f"ATENÇÃO: {tipo} {criado['id']} não ficou pausado (status {real}). Pare e "
                               "avise o usuário para conferir no Gerenciador de Anúncios.")
        return {"id": criado.get("id"), "status": "PAUSED" if tipo != "criativo" else "criado"}

    def enviar_imagem(self, conta: str | None, arquivo: Path) -> dict:
        conta = self._conta(conta)
        if arquivo.suffix.lower() not in IMAGENS or not arquivo.is_file():
            raise ErroMeta("Informe uma imagem .jpg ou .png existente.")
        if arquivo.stat().st_size > 30 * 1024 * 1024:
            raise ErroMeta("A imagem passa de 30 MB.")
        if not self._autorizar(conta):
            raise ErroMeta("O usuário não autorizou enviar para esta conta.")
        r = self._pedir("POST", f"{conta}/adimages", bytes=base64.b64encode(arquivo.read_bytes()).decode())
        return {"image_hash": next(iter(r.get("images", {}).values()), {}).get("hash")}

    def _meu(self, id: str, conta: str, campos: str, pausado: bool = False) -> dict:
        """Confirma que o item é da conta autorizada: o token pode alcançar outras."""
        if not id.isdigit():
            raise ErroMeta("Informe o id numérico do item superior.")
        item = self._pedir("GET", id, fields=f"account_id,{campos}")
        if f"act_{item.get('account_id')}" != conta:
            raise ErroMeta(f"O item {id} não é da conta {conta}.")
        if pausado and item.get("status") != "PAUSED":
            raise ErroMeta(f"A campanha {id} não está pausada. Só acrescento itens a campanhas pausadas, "
                           "para que nada comece a gastar.")
        return item

    def _valores(self, conta: str, tipo: str, dados: dict, orcamento: float | None,
                 bid: float | None) -> float:
        limites = self._permissoes.grupo("meta")
        moeda = self._pedir("GET", conta, fields="currency").get("currency", "")
        if not moeda:
            raise ErroMeta("Não foi possível confirmar a moeda da conta.")
        fator = 1 if moeda in SEM_CENTAVOS else 100

        def converter(valor: float) -> int:
            return int((Decimal(str(valor)) * fator).quantize(Decimal(1), ROUND_HALF_UP))

        irmaos = 0.0
        if tipo == "conjunto":
            campanha = self._meu(str(dados.get("campaign_id", "")), conta, "status,daily_budget", pausado=True)
            if (orcamento is not None) == bool(int(campanha.get("daily_budget") or 0)):
                raise ErroMeta("O orçamento fica na campanha (CBO) ou em cada conjunto (ABO), e em um só "
                               "dos dois.")
            if orcamento is not None:
                lista = self._pedir("GET", f"{dados['campaign_id']}/adsets", fields="daily_budget", limit="500")
                irmaos = sum(int(i.get("daily_budget") or 0) for i in lista.get("data", [])) / fator
        elif "special_ad_categories" not in dados:
            raise ErroMeta("Informe special_ad_categories: [] ou a categoria (crédito, emprego, moradia, "
                           "política), conforme o produto anunciado.")
        if orcamento is not None:
            if orcamento <= 0 or irmaos + orcamento > limites["orcamento_campanha"]:
                raise ErroMeta(f"O orçamento diário da campanha iria a {irmaos + orcamento:.2f} {moeda}; o "
                               f"limite autorizado é {limites['orcamento_campanha']:.2f}.")
            hoje = self._criado_hoje(conta)
            if hoje + orcamento > limites["orcamento_dia"]:
                raise ErroMeta(f"Os orçamentos criados hoje somariam {hoje + orcamento:.2f} {moeda}; o limite "
                               f"autorizado é {limites['orcamento_dia']:.2f}.")
            dados["daily_budget"] = converter(orcamento)
        com_bid = dados.get("bid_strategy") in ("LOWEST_COST_WITH_BID_CAP", "COST_CAP")
        if bid is not None:
            if tipo != "conjunto":
                raise ErroMeta("O valor do bid é informado em cada conjunto.")
            if not 0 < bid <= limites["bid_maximo"]:
                raise ErroMeta(f"O bid {bid:.2f} passa do limite autorizado, {limites['bid_maximo']:.2f}.")
            dados["bid_amount"] = converter(bid)
        elif com_bid and tipo == "conjunto":
            raise ErroMeta("Esta estratégia exige o valor do bid.")
        return float(orcamento or 0)

    def _checar_destinos(self, dados: dict) -> None:
        dominios = self._permissoes.grupo("meta")["dominios"]
        texto = json.dumps(dados, ensure_ascii=False)
        soltos = [v for v in re.findall(r'"(?:link|website_url|deeplink_url)": "([^"]*)"', texto)
                  if not v.lower().startswith(("http://", "https://"))]
        if soltos:
            raise ErroMeta(f"Informe o endereço completo, com https://: {soltos[0]}")
        for url in _URL.findall(texto):
            host = (urllib.parse.urlsplit(url).hostname or "").lower()
            if not any(host == d or host.endswith("." + d) for d in dominios):
                raise ErroMeta(f"O destino {host} não está entre os domínios autorizados: "
                               f"{', '.join(dominios) or 'nenhum'}.")

    # --- o que o agente já criou

    def _lidos(self) -> list[dict]:
        return json.loads(self._criados.read_text("utf-8")) if self._criados.exists() else []

    def _criado_hoje(self, conta: str) -> float:
        return sum(i["orcamento_diario"] for i in self._lidos()
                   if i["conta"] == conta and i["data"] == date.today().isoformat())

    def _anotar(self, conta: str, tipo: str, id: str, orcamento: float) -> None:
        gravar_json(self._criados, self._lidos() + [{
            "data": date.today().isoformat(), "conta": conta, "tipo": tipo, "id": id,
            "orcamento_diario": orcamento}])
