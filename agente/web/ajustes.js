/* Configurações e permissões. Cada aba lê o estado atual do Python e grava por ele. */
"use strict";

const Ajustes = (() => {
  const $ = id => document.getElementById(id);
  let aberta = "", relogio = 0;

  const botao = (texto, acao, forte) => el("button", {type: "button", class: "botao" + (forte ? " forte" : ""),
    onclick: async e => {
      const b = e.currentTarget;
      b.disabled = true;
      try { await acao(); } catch (erro) { avisar(erro.message); }
      b.disabled = false;
    }}, texto);
  const item = (titulo, detalhe, ...direita) => el("div", {class: "item"},
    el("div", {title: titulo}, el("strong", {}, titulo), detalhe && el("small", {title: detalhe}, detalhe)), ...direita);
  const solto = (...a) => { const i = item(...a); i.classList.add("solto"); return i; };
  const lista = (itens, vazia) => el("div", {class: "lista"}, itens.length ? itens : el("div", {class: "vazio"}, vazia));
  const remover = (tipo, chave) => botao("Remover", async () => { await api.remover_permissao(tipo, chave); await mostrar(); });
  const campo = (rotulo, props) => el("input", {class: "entrada", "aria-label": rotulo, placeholder: rotulo, autocomplete: "off", spellcheck: "false", ...props});

  function chave(nome, ligada, acao) {
    const c = el("button", {type: "button", class: "chave", role: "switch", "aria-label": nome, "aria-checked": String(ligada),
      onclick: async () => {
        ligada = !ligada;
        c.setAttribute("aria-checked", String(ligada));
        try { await acao(ligada); } catch (e) { avisar(e.message); }
      }});
    return c;
  }

  function numeros(grupo, valores, campos) {
    const entradas = campos.map(([nome, texto]) => [nome, texto, campo(texto, {class: "entrada numero", placeholder: "", inputmode: "decimal"})]);
    entradas.forEach(([nome, , e]) => e.value = String(valores[nome]).replace(".", ","));
    return [el("div", {class: "lista"}, entradas.map(([, texto, e]) => item(texto, "", e))),
      async () => api.salvar_numeros(grupo, Object.fromEntries(entradas.map(([nome, , e]) => [nome, e.value])))];
  }

  const ABAS = {
    "Geral": async () => {
      const c = Kronos.conexao;
      const textos = {conectado: `Conectado pela sua assinatura${c.plano ? " " + c.plano[0].toUpperCase() + c.plano.slice(1) : ""}. Verificado às ${c.hora}.`,
        verificando: "Verificando…", sem_login: "Falta entrar com a sua conta Claude. O login abre em um terminal; depois, verifique de novo.",
        erro: c.detalhe || "Não foi possível verificar."};
      return [
        el("div", {class: "lista"},
          solto("Modo econômico", "Desliga as animações, atualiza o andamento com menos frequência e, após 5 minutos sem uso, fecha o processo do Claude. A mensagem seguinte reenvia o texto da conversa e demora um pouco mais.",
            chave("Modo econômico", Kronos.prefs.economico, v => Kronos.preferir("economico", v))),
          solto("Claude", textos[c.situacao], c.situacao === "sem_login" && botao("Entrar", () => api.entrar(), true),
            botao("Verificar", () => api.verificar_conexao())),
          solto("Onde o agente roda", "Neste computador. O modo nuvem ainda não está disponível.", el("em", {}, "Local")),
          solto("Parada de emergência", "Ctrl+Alt+P, o botão Parar do painel flutuante ou o mouse no canto superior esquerdo da tela.", el("em", {}, "Sempre ativa"))),
        el("h3", {}, "Atalhos"),
        el("div", {class: "lista"}, [["Nova conversa", "Ctrl+N"], ["Buscar conversas", "Ctrl+K"], ["Menu lateral", "Ctrl+B"],
          ["Atividade do agente", "Ctrl+J"], ["Quebrar linha na mensagem", "Shift+Enter"]].map(([a, b]) => item(a, "", el("em", {}, atalhoVisivel(b)))))];
    },

    "Aplicativos": async () => {
      const {aplicativos} = await api.permissoes();
      return [el("p", {}, "O agente abre e controla estes programas sem perguntar, com todas as janelas. Para os demais, ele pede autorização. Terminais, gerenciadores de senhas e configurações do Windows nunca são liberados."),
        el("div", {class: "formulario"}, botao("Adicionar aplicativo", escolherAplicativo, true)),
        lista(aplicativos.map(a => item(a.nome, a.programas, botao("Remover", async () => { await api.remover_aplicativo(a.nome); await mostrar(); }))),
          "Nenhum aplicativo liberado.")];
    },

    "Janelas": async () => {
      const acesso = {programa: "Programa todo", sempre: "Sempre", conversa: "Nesta conversa", nao: ""};
      const alvo = el("div");
      let antes = "";
      const atualizar = async () => {
        const linhas = await api.janelas(), agora = JSON.stringify(linhas);
        if (agora === antes || !alvo.isConnected && antes) return;
        antes = agora;
        const agir = f => async () => { await f(); await atualizar(); };
        alvo.replaceChildren(lista(linhas.map(j => item((j.perfil ? `${j.perfil}: ` : "") + j.titulo,
          j.fechada ? `${j.programa}, fechada agora` : `${j.programa}${j.minimizada ? ", minimizada" : ""}, PID ${j.pid}, HWND ${j.hwnd}`,
          acesso[j.acesso] && el("em", {}, acesso[j.acesso]),
          j.acesso === "nao" && botao("Nesta conversa", agir(() => api.permitir_janela(j.id, false))),
          (j.acesso === "nao" || j.acesso === "conversa") && j.tem_perfil && botao("Sempre", agir(() => api.permitir_janela(j.id, true))),
          (j.acesso === "conversa" || j.acesso === "sempre") && botao("Remover", agir(() => api.remover_janela(j.id))))), "Nenhuma janela aberta."));
      };
      await atualizar();
      relogio = setInterval(() => document.body.classList.contains("minimizada") || atualizar().catch(() => {}), 2500);
      return [el("p", {}, "Libere só algumas janelas de um programa, como certos perfis do navegador. “Nesta conversa” vale para a janela; “Sempre” vale para o perfil, mesmo depois de fechar e abrir. Para tirar o acesso ao programa todo, use a aba Aplicativos."), alvo];
    },

    "Sites": async () => {
      const {sites} = await api.permissoes();
      const site = campo("exemplo.com");
      const definir = permitir => async () => { await api.definir_site(site.value, permitir); await mostrar(); };
      return [el("p", {}, "Permitido: o agente pode usar também no seu navegador pessoal, com a sua conta. Bloqueado: não abre em nenhum navegador. Os demais ele abre só no navegador próprio, sem os seus logins. Nos sites da Meta, que restringem o acesso automatizado, ele sempre pede a sua autorização antes do primeiro uso."),
        el("div", {class: "formulario"}, site, botao("Permitir", definir(true), true), botao("Bloquear", definir(false))),
        lista(sites.map(s => item(s.site, "", el("em", {}, s.situacao === "bloqueado" ? "Bloqueado" : "Permitido"),
          s.situacao === "bloqueado" && botao("Permitir", async () => { await api.definir_site(s.site, true); await mostrar(); }), remover("sites", s.site))), "Nenhum site definido.")];
    },

    "Pastas": async () => {
      const {pastas} = await api.permissoes();
      return [el("p", {}, "O agente lê, salva, organiza e envia arquivos destas pastas e subpastas. Pastas do sistema, de programas e do próprio agente nunca são liberadas."),
        el("div", {class: "formulario"}, botao("Adicionar pasta", async () => { if (await api.adicionar_pasta()) await mostrar(); }, true)),
        lista(pastas.map(p => item(p.caminho, p.sempre ? "" : "Só nesta conversa", remover("pastas", p.caminho))), "Nenhuma pasta liberada.")];
    },

    "Ações": async () => {
      const {botoes} = await api.permissoes();
      return [el("p", {}, "Botões sensíveis que você já autorizou com “Sempre” ou “Nesta conversa”. Publicar, excluir, comprar e pagar são perguntados todas as vezes e não entram aqui."),
        lista(botoes.map(b => item(b.nome, "", remover("botoes", b.chave))), "Nenhuma ação autorizada até agora.")];
    },

    "Limites e espaço": async () => {
      const p = await api.permissoes();
      const [a, salvarA] = numeros("limites", p.limites, [["acoes", "Ações por tarefa"], ["minutos", "Minutos por tarefa"]]);
      const [b, salvarB] = numeros("limpeza", p.limpeza, [["dias_registros", "Apagar registros de texto após (dias)"], ["max_mb", "Espaço máximo dos registros (MB)"]]);
      const mb = n => `${String(n).replace(".", ",")} MB`;
      const escolha = (rotulo, opcoes, valor) => el("select", {class: "entrada", "aria-label": rotulo, onchange: guardarCapturas},
        opcoes.map(([v, t]) => el("option", {value: v, selected: String(valor) === v}, t)));
      const modo = escolha("Guardar capturas", [["problemas", "Só de tarefas com problema"], ["todas", "De todas as tarefas"], ["nao", "Não guardar"]], p.limpeza.capturas);
      const prazo = escolha("Apagar capturas após", [["1", "24 horas"], ["7", "7 dias"], ["30", "30 dias"]], p.limpeza.dias_capturas);
      async function guardarCapturas() {
        prazo.disabled = modo.value === "nao";
        try { await api.definir_capturas(modo.value, Number(prazo.value)); avisar("Preferência de capturas salva."); } catch (e) { avisar(e.message); }
      }
      prazo.disabled = modo.value === "nao";
      const uso = el("div");
      let execucoes = 0;
      const medir = async () => {
        const linhas = await api.espaco(), total = linhas.reduce((s, e) => s + e.mb, 0);
        execucoes = linhas.filter(e => e.id === "capturas" || e.id === "registros").reduce((s, e) => s + e.mb, 0);
        uso.replaceChildren(lista([...linhas.map(e => item(e.nome, e.detalhe, el("em", {}, mb(e.mb)))),
          item("Total", "Sem contar o próprio programa e o ambiente Python", el("em", {}, mb(Math.round(total * 10) / 10)))], ""));
      };
      await medir();
      const apagar = async () => {
        const quanto = Math.round(execucoes * 10) / 10;
        if (!await confirmar("Apagar todos os registros de execução?", `Os registros de texto e as capturas de tela de todas as execuções (${quanto ? mb(quanto) : "menos de 0,1 MB"}) serão apagados. Conversas, anexos, skills e configurações continuam. Não é possível desfazer.`, "Apagar registros")) return;
        const liberado = await api.apagar_registros(); await medir(); avisar(`${mb(liberado)} liberados.`);
      };
      return [el("p", {}, "Ao atingir um limite, o agente pergunta se pode continuar; sem resposta, para. O tempo em pausa e o das perguntas não contam."),
        a, el("div", {class: "formulario", style: "margin-top:18px"}, botao("Salvar", async () => { await salvarA(); avisar("Limites salvos."); }, true)),
        el("h3", {}, "Capturas de tela das execuções"),
        el("p", {}, "Imagens da tela que o agente tira enquanto trabalha, guardadas só para entender um problema depois. As imagens que você anexa às conversas não entram aqui."),
        el("div", {class: "lista"}, item("Guardar capturas", "Com problema: as de tarefas que terminam bem são apagadas", modo),
          item("Apagar capturas guardadas após", "", prazo)),
        el("h3", {}, "Registros de texto"), b,
        el("div", {class: "formulario", style: "margin-top:18px"}, botao("Salvar", async () => { await salvarB(); avisar("Limpeza salva."); }, true)),
        el("h3", {}, "Espaço usado"), uso,
        el("div", {class: "formulario", style: "margin-top:18px"},
          botao("Limpar agora", async () => { const n = await api.limpar_agora(); await medir(); avisar(`${mb(n)} liberados pelas regras acima.`); }),
          botao("Apagar todos os registros", apagar),
          botao("Abrir registros", () => api.abrir_registros()))];
    },

    "Meta Ads": async () => {
      const p = await api.permissoes();
      const token = campo("Token de acesso", {type: "password"}), valor = campo("act_1234567890 ou dominio.com");
      const retorno = el("p", {class: "retorno", role: "status"});
      const [n, salvar] = numeros("meta", p.meta, [["orcamento_campanha", "Máximo por dia em cada campanha"],
        ["orcamento_dia", "Máximo somado do que for criado em um dia"], ["bid_maximo", "Bid máximo"]]);
      const acrescentar = grupo => async () => { await api.adicionar_meta(grupo, valor.value); await mostrar(); };
      const linhas = ["contas", "dominios"].flatMap(g => Object.keys(p.meta[g]).map(c => item(c, g === "contas" ? "Conta de anúncios" : "Domínio de destino",
        botao("Remover", async () => { await api.remover_meta(g, c); await mostrar(); }))));
      return [el("p", {}, "Usado só no modo API da Meta; o Controle visual não precisa de nada daqui. Cria campanhas pela Marketing API oficial, só nas contas abaixo e sempre pausadas. O agente não ativa, não edita e não exclui anúncios. O token fica no Gerenciador de Credenciais do Windows e não é mostrado ao modelo."),
        el("div", {class: "formulario"}, token, botao("Guardar", async () => { const t = token.value; token.value = ""; await api.guardar_token(t); await mostrar(); avisar("Token guardado."); }, true),
          p.token && botao("Apagar token", async () => { await api.apagar_token(); await mostrar(); })),
        el("div", {class: "formulario"}, valor, botao("Adicionar conta", acrescentar("contas")), botao("Adicionar domínio", acrescentar("dominios"))),
        lista(linhas, "Nenhuma conta ou domínio autorizado."),
        el("h3", {}, "Limites, na moeda da conta"), n,
        el("div", {class: "formulario", style: "margin-top:18px"}, botao("Salvar limites", async () => { await salvar(); avisar("Limites salvos."); }, true),
          botao("Testar conexão", async () => {
            retorno.textContent = "Consultando a Meta…";
            try { retorno.textContent = await api.testar_meta(); } catch (e) { retorno.textContent = e.message; }
          })),
        retorno];
    },
  };

  async function escolherAplicativo() {
    const opcoes = await api.opcoes_aplicativos();
    const busca = campo("Buscar programa"), alvo = el("div", {class: "opcoes"});
    const d = $("dialogo");
    const filtrar = () => {
      const t = busca.value.trim().toLowerCase();
      alvo.replaceChildren(...opcoes.filter(o => o.nome.toLowerCase().includes(t)).map(o => el("button", {type: "button", onclick: async () => {
        d.close();
        try {
          const aviso = await api.adicionar_aplicativo(o.id, false);
          if (aviso) {
            if (!await confirmar("Liberar o navegador pessoal?", aviso, "Permitir")) return;
            await api.adicionar_aplicativo(o.id, true);
          }
          await mostrar();
        } catch (e) { avisar(e.message); }
      }}, o.nome, el("small", {}, o.origem))));
    };
    busca.addEventListener("input", filtrar);
    filtrar();
    d.oncancel = null;
    d.replaceChildren(el("h2", {}, "Adicionar aplicativo"), busca, alvo);
    d.showModal();
  }

  async function mostrar(nome = aberta) {
    clearInterval(relogio);
    const trocou = nome !== aberta;
    aberta = nome;
    for (const b of $("abas").children) b.setAttribute("aria-selected", String(b.textContent === nome));
    if (trocou) $("aba").replaceChildren();
    let conteudo;
    try { conteudo = await ABAS[nome](); } catch (e) { conteudo = [el("p", {}, e.message)]; }
    if (aberta !== nome) return clearInterval(relogio);
    $("aba").replaceChildren(...conteudo);
    if (trocou) $("aba").scrollTop = 0;
  }

  return {
    abrir(nome = "Geral") {
      if (!$("abas").children.length) $("abas").append(...Object.keys(ABAS).map(n => el("button", {type: "button", role: "tab", onclick: () => mostrar(n)}, n)));
      $("configuracoes").hidden = false;
      document.body.classList.add("em-ajustes");
      return mostrar(nome);
    },
    fechar() { clearInterval(relogio); aberta = ""; $("configuracoes").hidden = true; document.body.classList.toggle("em-ajustes", !$("skills").hidden); $("entrada").focus(); },
    get aberta() { return aberta; },
    atualizar() { if (aberta === "Geral") mostrar(); },
  };
})();
