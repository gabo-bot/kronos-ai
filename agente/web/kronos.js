/* Kronos AI: conversa, histórico e atividade. O estado verdadeiro fica no Python. */
"use strict";

const api = new Proxy({}, {get: (_, nome) => (...args) => window.pywebview.api[nome](...args)});

function avisar(texto) {
  const a = el("div", {}, texto);
  document.getElementById("avisos").append(a);
  setTimeout(() => a.remove(), 3500 + texto.length * 35);
}

/* Só um diálogo por vez. Uma pergunta do agente toma o lugar de qualquer outro. */
function confirmar(titulo, texto, sim) {
  const d = document.getElementById("dialogo");
  return new Promise(resolver => {
    const fim = r => { d.close(); resolver(r); };
    d.oncancel = e => { e.preventDefault(); fim(false); };
    d.replaceChildren(el("h2", {}, titulo), el("div", {class: "dentro"}, texto), el("div", {class: "acoes"},
      el("button", {type: "button", class: "botao", autofocus: true, onclick: () => fim(false)}, "Cancelar"), el("span", {class: "espaco"}),
      el("button", {type: "button", class: "botao forte", onclick: () => fim(true)}, sim)));
    d.showModal();
  });
}

const Kronos = (() => {
  const $ = id => document.getElementById(id);
  const corpo = document.body;
  const k = {prefs: {}, conexao: {situacao: "verificando"}, ocupado: false};
  let modelos = [], modelo = "", execucao = "visual", velocidade = "equilibrado", atual = "", anexos = [], pergunta = "", pausada = false, minimizada = false;
  let escrevendo = null, parcial = "", desenhar = 0, atividadeTexto = "", menuAberto = null;

  const tentar = f => async (...a) => { try { return await f(...a); } catch (e) { avisar(e.message); } };

  /* --- conversa --- */

  const pertoDoFim = () => { const r = $("rolagem"); return r.scrollHeight - r.scrollTop - r.clientHeight < 90; };
  const irAoFim = () => { $("rolagem").scrollTop = $("rolagem").scrollHeight; };

  function acrescentar(no) {
    const seguir = pertoDoFim();
    corpo.classList.remove("vazia");
    $("mensagens").append(no);
    if (seguir) irAoFim();  // não puxa a rolagem de quem está lendo o começo
    return no;
  }

  function mensagem(m) {
    if (m.de === "usuario") {
      return el("div", {class: "msg usuario"},
        m.anexos?.length > 0 && el("div", {class: "miniaturas"}, m.anexos.map(verAnexo)),
        el("div", {class: "texto"}, m.texto),
        m.skills?.length > 0 && linhaSkills(m.skills));
    }
    if (m.de === "agente") {
      const md = el("div", {class: "msg md"});
      Markdown.desenhar(md, m.texto);
      return md;
    }
    return el("div", {class: "msg alerta"}, m.texto);
  }

  function linhaSkills(nomes) {
    const l = el("div", {class: "skills-usadas", title: "Skills usadas"}, icone("skill"), el("span", {}, nomes.join(", ")));
    l.nomes = [...nomes];
    return l;
  }

  /** O agente começou a usar uma skill: aparece embaixo da mensagem que a motivou. */
  function usouSkill(nome) {
    const m = [...document.querySelectorAll(".msg.usuario")].at(-1), l = m?.querySelector(".skills-usadas");
    if (!m) return;
    const seguir = pertoDoFim();
    if (!l) m.append(linhaSkills([nome]));
    else if (!l.nomes.includes(nome)) l.replaceWith(linhaSkills([...l.nomes, nome]));
    if (seguir) irAoFim();
  }

  const verAnexo = a => el("button", {type: "button", class: "ver", title: a.caminho, "aria-label": `Ver ${a.nome}`, onclick: () => abrirVisor(a.chave)},
    a.imagem ? el("img", {src: a.imagem, alt: a.nome}) : el("span", {class: "chip"}, icone("arquivo"), el("span", {}, a.nome)));

  const abrirVisor = tentar(async chave => {
    const a = await api.ver_anexo(chave), d = $("visor");
    const fechar = () => d.close();
    const acao = (nome, f) => el("button", {type: "button", class: "botao", onclick: tentar(f)}, nome);
    let imagem = null;
    if (a.imagem) {
      imagem = el("div", {class: "imagem", tabindex: "0"}, el("img", {src: a.imagem, alt: a.nome, title: "Clique para alternar entre o tamanho da janela e o real"}));
      imagem.firstChild.addEventListener("click", () => imagem.classList.toggle("real"));
    }
    d.replaceChildren(el("header", {}, el("h2", {title: a.caminho}, a.nome),
      a.abrir && acao("Abrir", () => api.abrir_anexo(chave)), acao("Mostrar na pasta", () => api.mostrar_na_pasta(chave)),
      el("button", {type: "button", class: "icone", title: "Fechar (Esc)", "aria-label": "Fechar", autofocus: true, onclick: fechar}, icone("fechar"))),
      ...[a.aviso && el("p", {}, a.aviso), imagem || a.texto && el("pre", {tabindex: "0"}, a.texto)].filter(Boolean));
    d.onclick = e => { if (e.target === d) fechar(); };  // fora do conteúdo
    d.onclose = () => d.replaceChildren();  // não guarda a imagem grande na memória
    if (!d.open) d.showModal();
  });

  function mostrarConversa(c) {
    atual = c.id;
    escrevendo = null;
    $("mensagens").replaceChildren(...c.mensagens.map(mensagem));
    corpo.classList.toggle("vazia", !c.mensagens.length);
    $("titulo").textContent = c.titulo;
    limparAnexos();
    Skills.daConversa(c.skills || []);
    limparAtividade();
    irAoFim();
    marcarAtual();
  }

  function aoVivo(texto) {
    if (!escrevendo) { escrevendo = acrescentar(el("div", {class: "msg md"})); parcial = ""; }
    parcial += texto;
    if (desenhar) return;
    desenhar = setTimeout(() => {
      desenhar = 0;
      if (!escrevendo) return;
      const seguir = pertoDoFim();
      Markdown.desenhar(escrevendo, parcial);
      if (seguir) irAoFim();
    }, k.prefs.economico ? 220 : 70);
  }

  function falaCompleta(texto) {
    const seguir = pertoDoFim();
    if (escrevendo) { Markdown.desenhar(escrevendo, texto); escrevendo = null; }
    else acrescentar(mensagem({de: "agente", texto}));
    if (seguir) irAoFim();
  }

  /* --- histórico --- */

  const marcarAtual = () => document.querySelectorAll(".conversa").forEach(c => {
    c.classList.toggle("atual", c.dataset.id === atual);
    c.firstChild.setAttribute("aria-current", String(c.dataset.id === atual));
  });

  let pedidoBusca = 0;
  async function listarConversas(prontas) {
    const pedido = ++pedidoBusca, termo = $("busca").value.trim();
    const linhas = prontas || await api.conversas(termo);
    if (pedido !== pedidoBusca) return;  // já há uma busca mais nova
    let grupo = "";
    $("conversas").replaceChildren(...linhas.flatMap(c => {
      const titulo = c.grupo !== grupo && el("h3", {}, grupo = c.grupo);
      return [titulo, el("div", {class: "conversa", "data-id": c.id},
        el("button", {type: "button", title: c.titulo, onclick: () => abrir(c.id)}, el("span", {}, c.titulo), c.trecho && el("small", {}, c.trecho)),
        el("button", {type: "button", class: "icone", title: "Excluir conversa", "aria-label": `Excluir ${c.titulo}`, onclick: () => excluir(c)}, icone("excluir")))].filter(Boolean);
    }));
    if (!linhas.length) $("conversas").append(el("p", {}, termo ? "Nenhuma conversa encontrada." : "Suas conversas aparecem aqui."));
    marcarAtual();
  }

  const livre = () => { if (k.ocupado) avisar("Espere a tarefa terminar ou interrompa antes."); return !k.ocupado; };

  const abrir = tentar(async id => {
    if (!livre() || !await Skills.fechar()) return;
    Ajustes.fechar();
    if (id !== atual) mostrarConversa(await api.abrir(id));
  });

  const nova = tentar(async () => {
    if (!livre() || !await Skills.fechar()) return;
    Ajustes.fechar();
    await api.nova();
    mostrarConversa({id: "", titulo: "", mensagens: []});
    $("entrada").focus();
  });

  const excluir = tentar(async c => {
    if (c.id === atual && !livre()) return;
    if (!await confirmar("Excluir esta conversa?", `“${c.titulo}” será apagada deste computador. Não é possível desfazer.`, "Excluir")) return;
    if (await api.excluir(c.id)) mostrarConversa({id: "", titulo: "", mensagens: []});
    await listarConversas();
  });

  /* --- envio --- */

  function ajustarCampo() {
    const e = $("entrada");
    e.style.height = "auto";
    e.style.height = e.scrollHeight + "px";
    $("enviar").disabled = !e.value.trim() && !anexos.length;
  }

  const enviar = tentar(async () => {
    const texto = $("entrada").value;
    if (k.ocupado || !texto.trim() && !anexos.length) return;
    ocupar(true);
    let m;
    try {
      m = await api.enviar(texto, anexos.map(a => a.id));
    } catch (e) {
      ocupar(false);
      throw e;
    }
    $("entrada").value = "";
    limparAnexos();
    acrescentar(mensagem(m));
    irAoFim();
    $("titulo").textContent ||= m.texto.slice(0, 60);
    registrar({tipo: "tarefa", texto: m.texto.slice(0, 120), hora: new Date().toTimeString().slice(0, 8)});
  });

  function ocupar(sim) {
    k.ocupado = sim;
    pausada = false;
    atividadeTexto = "Pensando";
    $("estado").hidden = $("pausar").hidden = $("parar").hidden = !sim;
    $("enviar").hidden = sim;
    for (const id of ["nova", "anexar", "modelo", "modo", "execucao", "velocidade"]) $(id).disabled = sim;
    $("parar").disabled = false;
    $("estado-tempo").textContent = "";
    if (sim) { $("etapas").replaceChildren(); $("n-etapas").textContent = "–"; $("n-acoes").textContent = "0"; $("n-tempo").textContent = "0:00"; medirAnel(0, 0); }
    mostrarEstado();
    ajustarCampo();
  }

  function mostrarEstado() {
    $("estado-texto").textContent = pausada ? "Pausado. Você pode usar o computador." : atividadeTexto;
    $("compor").classList.toggle("pausado", pausada);
    $("pausar").replaceChildren(icone(pausada ? "continuar" : "pausar"), el("span", {}, pausada ? "Continuar" : "Pausar"));
  }

  function medirAnel(feitas, total) {
    const m = document.querySelector(".mini");
    m.classList.toggle("medido", total > 0);
    m.querySelector(".arco").style.strokeDasharray = total ? `${100 * feitas / total} 100` : "";
  }

  /* --- anexos --- */

  function limparAnexos() { anexos = []; mostrarAnexos(); }

  function mostrarAnexos() {
    $("anexos").hidden = !anexos.length;
    $("anexos").replaceChildren(...anexos.map(a => el("div", {class: "anexo", title: a.caminho},
      verAnexo(a),
      el("button", {type: "button", class: "remover", "aria-label": `Remover ${a.nome}`, onclick: tentar(async () => {
        await api.remover_anexo(a.id);
        anexos = anexos.filter(x => x.id !== a.id);
        mostrarAnexos();
      })}, icone("fechar")))));
    ajustarCampo();
  }

  function receberAnexos({novos, erros}) {
    anexos.push(...novos);
    mostrarAnexos();
    if (erros.length) avisar(erros.join("\n"));
    $("entrada").focus();
  }

  const lerArquivo = f => new Promise((certo, errado) => {
    const l = new FileReader();
    l.onload = () => certo(l.result);
    l.onerror = () => errado(new Error("Não foi possível ler o que foi colado."));
    l.readAsDataURL(f);
  });

  const colar = tentar(async arquivos => {
    if (!livre()) return;
    for (const f of arquivos) {
      if (f.size > 25 * 1048576) avisar(`${f.name}: passa de 25 MB. Arraste o arquivo até aqui ou use o botão +.`);
      else await tentar(async () => receberAnexos(await api.colar(await lerArquivo(f), f.name)))();
    }
  });

  const capturar = tentar(async (tipo, janela = 0) => {
    if (livre()) receberAnexos(await api.capturar(tipo, janela));
  });

  const escolherJanela = tentar(async () => {
    const janelas = await api.janelas_para_captura(), d = $("dialogo");
    if (!janelas.length) return avisar("Nenhuma janela aberta para capturar.");
    const fechar = () => d.close();
    d.oncancel = null;
    d.replaceChildren(el("h2", {}, "Capturar qual janela?"), el("div", {class: "opcoes janelas"}, janelas.map(j =>
      el("button", {type: "button", title: j.titulo, onclick: () => { fechar(); capturar("janela", j.id); }},
        el("span", {}, j.titulo), el("small", {}, j.programa + (j.minimizada ? ", minimizada" : ""))))),
      el("div", {class: "acoes"}, el("button", {type: "button", class: "botao", onclick: fechar}, "Cancelar")));
    d.showModal();
  });

  /* --- atividade --- */

  const MAX_LINHAS = 300;
  function limparAtividade() {
    $("acoes").replaceChildren(el("li", {class: "nada"}, "As ações do agente aparecem aqui durante a tarefa."));
    $("etapas").replaceChildren();
    $("n-acoes").textContent = "0"; $("n-tempo").textContent = "0:00"; $("n-etapas").textContent = "–";
  }

  function registrar(a) {
    const u = $("acoes"), seguir = u.scrollHeight - u.scrollTop - u.clientHeight < 60;
    u.querySelector(".nada")?.remove();
    u.append(el("li", {class: a.tipo}, el("time", {}, a.hora), el("span", {}, a.texto)));
    while (u.children.length > MAX_LINHAS) u.firstChild.remove();
    if (seguir) u.scrollTop = u.scrollHeight;
  }

  function andamento(a) {
    if (!k.ocupado) return;
    const s = Math.floor(a.segundos), tempo = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
    $("estado-tempo").textContent = tempo;
    $("n-tempo").textContent = tempo;
    $("n-acoes").textContent = `${a.acoes}`;
    $("n-acoes").title = `Limite: ${a.limite}`;
    $("n-etapas").textContent = a.total ? `${a.feitas}/${a.total}` : "–";
    medirAnel(a.feitas, a.total);
    const agora = a.etapas.findIndex(e => e[1] === "pendente"), novo = JSON.stringify(a.etapas);
    if ($("etapas").dataset.estado !== novo) {
      $("etapas").dataset.estado = novo;
      $("etapas").replaceChildren(...a.etapas.map(([t, s], i) => el("li", {class: s === "concluída" ? "feita" : s === "impedida" ? "impedida" : i === agora ? "agora" : ""}, t)));
    }
    if (a.pausada !== pausada) { pausada = a.pausada; mostrarEstado(); }
  }

  /* --- pergunta do agente --- */

  function perguntar(p) {
    const d = $("dialogo");
    $("visor").close();
    fecharMenu();
    pergunta = p.id;
    const responder = o => { if (pergunta === p.id) { pergunta = ""; d.close(); api.responder(p.id, o); } };
    const sins = p.opcoes.map(o => el("button", {type: "button", class: "botao forte", disabled: true, onclick: () => responder(o)}, o));
    d.oncancel = e => { e.preventDefault(); responder(""); };
    d.replaceChildren(el("h2", {}, "O agente pede a sua autorização"), el("div", {class: "dentro"}, p.texto),
      el("div", {class: "acoes"}, el("button", {type: "button", class: "botao", autofocus: true, onclick: () => responder("")}, "Não"), el("span", {class: "espaco"}), sins));
    if (!d.open) d.showModal();
    // Evita aceitar sem ler, com um clique ou tecla que já estava a caminho.
    setTimeout(() => sins.forEach(b => b.disabled = false), 700);
  }

  /* --- menus --- */

  function abrirMenu(botao, itens) {
    if (menuAberto?.botao === botao) return fecharMenu();
    fecharMenu();
    const m = el("div", {class: "menu", role: "menu"}, itens);
    corpo.append(m);
    const r = botao.getBoundingClientRect();
    m.style.left = Math.min(r.left, innerWidth - m.offsetWidth - 12) + "px";
    m.style.bottom = innerHeight - r.top + 8 + "px";
    botao.setAttribute("aria-expanded", "true");
    menuAberto = {botao, m};
    (m.querySelector("[aria-checked=true]") || m.querySelector("button"))?.focus();
  }

  function fecharMenu(focar) {
    if (!menuAberto) return;
    menuAberto.m.remove();
    menuAberto.botao.setAttribute("aria-expanded", "false");
    if (focar) menuAberto.botao.focus();
    menuAberto = null;
  }

  const EXECUCAO = {
    visual: ["mouse", "Controle visual", "Mouse, teclado e navegação, nos aplicativos e sites que você autorizar."],
    api: ["api", "API da Meta", "Só anúncios, pela API oficial e sem usar a tela. Exige token em Configurações > Meta Ads."]};
  const VELOCIDADE = {
    preciso: ["Preciso", "Análise cuidadosa e conferência em cada etapa."],
    equilibrado: ["Equilibrado", "Agrupa os passos previsíveis e confere os momentos importantes."],
    turbo: ["Turbo", "O mais rápido. Se algo sair do esperado, volta sozinho à análise cuidadosa."]};
  function mostrarVelocidade() { $("velocidade").children[1].textContent = VELOCIDADE[velocidade][0]; }
  function mostrarExecucao() {
    const [simbolo, nome] = EXECUCAO[execucao];
    $("execucao").replaceChildren(icone(simbolo), el("span", {}, nome), $("execucao").lastElementChild);
    $("execucao").dataset.modo = execucao;
  }

  const nomeModelo = () => modelos.find(m => m.id === modelo)?.nome || modelo.replace(/^claude-/, "").replace(/-/g, " ");
  const opcao = (marcada, desativada, acao, simbolo, titulo, detalhe) => el("button", {type: "button", role: "menuitemradio",
    class: simbolo ? "" : "simples", "aria-checked": String(marcada), disabled: desativada, onclick: () => { fecharMenu(true); acao(); }},
    simbolo && icone(simbolo), el("span", {}, el("b", {}, titulo), detalhe && el("small", {}, detalhe)), marcada && icone("certo"));

  const item = (simbolo, titulo, acao) => el("button", {type: "button", role: "menuitem", onclick: () => { fecharMenu(true); acao(); }},
    icone(simbolo), el("span", {}, titulo));

  /* --- conexão e preferências --- */

  function conexao(c) {
    k.conexao = c;
    $("conexao").dataset.situacao = c.situacao;
    $("conexao-texto").textContent = {conectado: "Claude conectado", verificando: "Verificando o Claude", sem_login: "Entrar com o Claude", erro: "Claude sem conexão"}[c.situacao];
    $("conexao").title = c.detalhe || $("conexao-texto").textContent;
    Ajustes.atualizar();
  }

  // Um passo por segundo. Como animação CSS, o mesmo movimento custava 3% da CPU com a janela parada.
  function moverPonteiro() {
    if (corpo.classList.contains("vazia") && !corpo.classList.contains("parado"))
      $("ponteiro").setAttribute("transform", `rotate(${new Date().getSeconds() * 6})`);
  }

  function aplicar() {
    corpo.classList.toggle("recolhida", !k.prefs.lateral);
    corpo.classList.toggle("com-painel", k.prefs.painel);
    corpo.classList.toggle("parado", k.prefs.economico || minimizada);
    $("recolher").title = atalhoVisivel(`${k.prefs.lateral ? "Recolher" : "Abrir"} menu (Ctrl+B)`);
    $("recolher").setAttribute("aria-label", k.prefs.lateral ? "Recolher menu" : "Abrir menu");
    $("abrir-painel").setAttribute("aria-expanded", String(k.prefs.painel));
    moverPonteiro();
  }

  k.preferir = (nome, valor) => { k.prefs[nome] = valor; aplicar(); return api.preferir(nome, valor); };
  const alternar = nome => tentar(() => k.preferir(nome, !k.prefs[nome]))();

  /* --- eventos do Python --- */

  const EVENTOS = {
    parcial: aoVivo,
    agente: falaCompleta,
    alerta: t => acrescentar(mensagem({de: "alerta", texto: t})),
    atividade(a) {
      registrar(a);
      if (a.tipo === "bloqueio") acrescentar(mensagem({de: "alerta", texto: a.texto}));
      if (a.tipo !== "limpeza") { atividadeTexto = a.texto.slice(0, 90); mostrarEstado(); }
    },
    skill: usouSkill,
    andamento,
    pronto(p) {
      clearTimeout(desenhar);
      desenhar = 0;
      if (escrevendo && parcial) Markdown.desenhar(escrevendo, parcial);  // interrompida no meio
      escrevendo = null;
      ocupar(false);
      atual = p.conversa;
      $("titulo").textContent = p.titulo;
      const seguir = pertoDoFim();
      acrescentar(el("button", {type: "button", class: "resumo", title: "Ver atividade", onclick: () => k.prefs.painel || alternar("painel")},
        `${p.situacao}${p.medidas ? " em " + p.medidas : ""}`));
      if (seguir) irAoFim();
      listarConversas();
      if (Ajustes.aberta === "" && !Skills.aberta) $("entrada").focus();
    },
    pergunta: perguntar,
    pergunta_fim(id) { if (pergunta === id) { pergunta = ""; $("dialogo").close(); } },
    anexados: receberAnexos,
    conexao,
    modelos(lista) { modelos = lista; $("modelo").firstChild.textContent = nomeModelo(); },
    janela(j) { minimizada = j.minimizada; corpo.classList.toggle("minimizada", minimizada); aplicar(); },
    encerrando: () => avisar("Encerrando…"),
  };
  k.receber = lote => { for (const {tipo, dados} of lote) { try { EVENTOS[tipo]?.(dados); } catch (e) { console.error(tipo, e); } } };

  /* --- ligações --- */

  function ligar() {
    const clique = (id, f) => $(id).addEventListener("click", f);
    clique("nova", nova);
    clique("recolher", () => alternar("lateral"));
    clique("abrir-painel", () => alternar("painel"));
    clique("fechar-painel", () => alternar("painel"));
    clique("abrir-skills", () => Skills.abrir());
    clique("fechar-skills", () => Skills.fechar());
    clique("voltar-skills", () => Skills.voltar());
    clique("ajustes", () => Ajustes.abrir());
    clique("conexao", () => Ajustes.abrir());
    clique("fechar-ajustes", () => Ajustes.fechar());
    clique("registros", tentar(() => api.abrir_registros()));
    const escolher = soImagens => tentar(async () => receberAnexos(await api.escolher_arquivos(soImagens)));
    clique("anexar", () => abrirMenu($("anexar"), [
      item("imagem", "Anexar imagens", escolher(true)),
      item("arquivo", "Anexar arquivos", escolher(false)),
      el("hr", {}),
      item("local", "Capturar tela inteira", () => capturar("tela")),
      item("janela", "Capturar janela específica", escolherJanela),
      item("regiao", "Capturar região da tela", () => capturar("regiao")),
      el("hr", {}),
      item("skill", "Usar skills", Skills.seletor)]));
    clique("parar", tentar(() => { $("parar").disabled = true; atividadeTexto = "Parando"; mostrarEstado(); return api.parar(); }));
    clique("pausar", tentar(() => pausada ? api.continuar() : api.pausar()));
    clique("rotulo-busca", () => { if (!k.prefs.lateral) alternar("lateral"); });
    clique("execucao", () => abrirMenu($("execucao"), Object.entries(EXECUCAO).map(([id, [simbolo, nome, detalhe]]) =>
      opcao(id === execucao, false, tentar(async () => { await api.escolher_execucao(id); execucao = id; mostrarExecucao(); }), simbolo, nome, detalhe))));
    clique("velocidade", () => abrirMenu($("velocidade"), Object.entries(VELOCIDADE).map(([id, [nome, detalhe]]) =>
      opcao(id === velocidade, false, tentar(async () => { await api.escolher_velocidade(id); velocidade = id; mostrarVelocidade(); }), "ritmo", nome, detalhe))));
    clique("modo", () => abrirMenu($("modo"), [
      opcao(true, false, () => {}, "local", "Local", "O agente usa este computador."),
      opcao(false, true, () => {}, "nuvem", "Nuvem", "Ainda indisponível.")]));
    clique("modelo", () => abrirMenu($("modelo"), modelos.length
      ? modelos.map(m => opcao(m.id === modelo, false, tentar(async () => {
        await api.trocar_modelo(m.id);
        modelo = m.id;
        $("modelo").firstChild.textContent = nomeModelo();
      }), "", m.nome, m.descricao))
      : [opcao(true, true, () => {}, "", nomeModelo(), "Os outros modelos aparecem quando o Claude estiver conectado.")]));

    $("caixa").addEventListener("submit", e => { e.preventDefault(); enviar(); });
    $("caixa").addEventListener("click", e => { if (e.target === $("caixa") || e.target.classList.contains("barra")) $("entrada").focus(); });
    $("entrada").addEventListener("input", ajustarCampo);
    $("entrada").addEventListener("keydown", e => {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); enviar(); }
    });
    let espera;
    $("busca").addEventListener("input", () => { clearTimeout(espera); espera = setTimeout(tentar(() => listarConversas()), 160); });
    $("busca").addEventListener("keydown", e => { if (e.key === "Escape") { e.target.value = ""; listarConversas(); $("entrada").focus(); } });

    document.addEventListener("paste", e => {
      const arquivos = [...e.clipboardData.files];
      if (arquivos.length && !$("dialogo").open && !$("visor").open && $("configuracoes").hidden && !Skills.aberta) { e.preventDefault(); colar(arquivos); }
    });

    // Arrastar e soltar: o caminho dos arquivos chega pelo Python, no evento "anexados".
    let dentro = 0;
    const deArquivo = e => e.dataTransfer?.types.includes("Files");
    addEventListener("dragenter", e => { e.preventDefault(); if (deArquivo(e) && !k.ocupado) { dentro++; $("soltar").hidden = false; } });
    addEventListener("dragover", e => { e.preventDefault(); e.dataTransfer.dropEffect = deArquivo(e) && !k.ocupado ? "copy" : "none"; });
    addEventListener("dragleave", () => { dentro = Math.max(0, dentro - 1); if (!dentro) $("soltar").hidden = true; });
    addEventListener("drop", e => { e.preventDefault(); dentro = 0; $("soltar").hidden = true; });

    document.addEventListener("click", e => {
      const a = e.target.closest?.("a[href]");
      if (a) { e.preventDefault(); api.abrir_link(a.href); }
      if (menuAberto && !menuAberto.m.contains(e.target) && !menuAberto.botao.contains(e.target)) fecharMenu();
    });
    document.addEventListener("auxclick", e => e.target.closest?.("a[href]") && e.preventDefault());
    document.addEventListener("keydown", e => {
      if (menuAberto) {
        const b = [...menuAberto.m.querySelectorAll("button:not(:disabled)")], i = b.indexOf(document.activeElement);
        if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); b.at((i + (e.key === "ArrowDown" ? 1 : -1)) % b.length)?.focus(); }
        else if (e.key === "Escape" || e.key === "Tab") fecharMenu(true);
        return;
      }
      if ($("dialogo").open || $("visor").open) return;
      if (e.key === "Escape" && !$("configuracoes").hidden) return Ajustes.fechar();
      if (e.key === "Escape" && Skills.aberta) return Skills.editando ? Skills.voltar() : Skills.fechar();
      const atalho = (MAC ? e.metaKey : e.ctrlKey) && !e.altKey && !e.shiftKey && {n: nova, b: () => alternar("lateral"), j: () => alternar("painel"),
        k: async () => { if (!k.prefs.lateral) await alternar("lateral"); $("busca").focus(); }}[e.key.toLowerCase()];
      if (atalho) { e.preventDefault(); atalho(); }
    });
  }

  function desenharMostrador() {
    for (let i = 0; i < 60; i++) {
      const a = i * Math.PI / 30, l = document.createElementNS("http://www.w3.org/2000/svg", "line"), r = i % 5 ? 93 : 89;
      for (const [n, v] of Object.entries({x1: Math.sin(a) * r, y1: -Math.cos(a) * r, x2: Math.sin(a) * 97, y2: -Math.cos(a) * 97})) l.setAttribute(n, v.toFixed(2));
      if (i % 5 === 0) l.setAttribute("class", "hora");
      $("mostrador").append(l);
    }
    const h = new Date().getHours();
    $("saudacao").textContent = h >= 5 && h < 12 ? "Bom dia" : h >= 12 && h < 18 ? "Boa tarde" : "Boa noite";
  }

  async function comecar() {
    const d = await api.iniciar();
    for (const e of document.querySelectorAll("[title*=Ctrl]")) e.title = atalhoVisivel(e.title);
    k.prefs = d.preferencias;
    modelo = d.modelo;
    execucao = d.execucao;
    mostrarExecucao();
    velocidade = d.velocidade;
    mostrarVelocidade();
    $("modelo").firstChild.textContent = nomeModelo();
    aplicar();
    Skills.iniciar(d.skills);
    mostrarConversa(d.atual);
    listarConversas(d.conversas);
    if (d.ocupado) ocupar(true);
    if (d.pergunta) perguntar(d.pergunta);
    corpo.dataset.pronta = "sim";
    $("entrada").focus();
  }

  corpo.classList.add("vazia");
  desenharMostrador();
  moverPonteiro();
  setInterval(moverPonteiro, 1000);
  ligar();
  if (window.pywebview?.api?.iniciar) comecar();
  else addEventListener("pywebviewready", comecar, {once: true});
  return k;
})();
window.Kronos = Kronos;
