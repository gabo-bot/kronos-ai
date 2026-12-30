/* Skills: lista, editor e a escolha das que valem na conversa. Os arquivos ficam com o Python. */
"use strict";

const Skills = (() => {
  const $ = id => document.getElementById(id);
  let todas = [], escolhidas = [], termo = "", categoria = "", original = null, ler = null;

  const tentar = f => async (...a) => { try { return await f(...a); } catch (e) { avisar(e.message); } };
  const botao = (texto, acao, forte, simbolo) => el("button", {type: "button", class: "botao" + (forte ? " forte" : ""), onclick: tentar(acao)},
    simbolo && icone(simbolo), texto);
  const simples = t => t.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  const tamanho = n => `cerca de ${Math.max(10, Math.round(n / 3.3 / 10) * 10).toLocaleString("pt-BR")} tokens quando usada`;
  const ordem = new Intl.Collator("pt-BR").compare;
  const categorias = () => [...new Set(todas.map(s => s.categoria).filter(Boolean))].sort(ordem);

  async function recarregar() {
    todas = await api.skills();
    mostrarEscolhidas();
  }

  /* --- lista --- */

  function linha(s) {
    const agir = f => async () => { await f(); await lista(); };
    const acao = (simbolo, nome, f) => el("button", {type: "button", class: "icone", title: nome, "aria-label": `${nome} ${s.nome}`, onclick: tentar(f)}, icone(simbolo));
    const chave = el("button", {type: "button", class: "chave", role: "switch", "aria-label": `Ativar ${s.nome}`, title: s.ativa ? "Ativa" : "Desativada",
      "aria-checked": String(s.ativa), onclick: tentar(agir(() => api.ativar_skill(s.id, !s.ativa)))});
    return el("div", {class: "item skill" + (s.ativa ? "" : " inativa"), "data-id": s.id},
      el("button", {type: "button", class: "abrir", title: "Editar", onclick: tentar(() => editar(s.id))}, el("strong", {}, s.nome), el("small", {}, s.descricao || "Sem descrição")),
      !s.automatica && el("em", {title: "O agente não a usa sozinho"}, "Só manual"),
      el("span", {class: "acoes-skill"},
        acao("copiar", "Duplicar", agir(() => api.duplicar_skill(s.id))),
        acao("exportar", "Exportar", async () => { if (await api.exportar_skill(s.id)) avisar("Skill exportada."); }),
        acao("excluir", "Excluir", async () => {
          if (!await confirmar("Excluir esta skill?", `“${s.nome}” será apagada deste computador. Não é possível desfazer.`, "Excluir")) return;
          await agir(() => api.excluir_skill(s.id))();
        })), chave);
  }

  function filtrar() {
    const alvo = $("lista-skills"), t = simples(termo.trim());
    if (!alvo) return;
    const visiveis = todas.filter(s => (!categoria || s.categoria === categoria) && simples(`${s.nome} ${s.descricao} ${s.categoria}`).includes(t));
    const grupos = Map.groupBy ? Map.groupBy(visiveis, s => s.categoria) : visiveis.reduce((m, s) => m.set(s.categoria, [...(m.get(s.categoria) || []), s]), new Map());
    const nomes = [...grupos.keys()].sort((a, b) => !a - !b || ordem(a, b));
    alvo.replaceChildren(...nomes.flatMap(n => [
      (n || nomes.length > 1) && el("h3", {}, n || "Sem categoria"), el("div", {class: "lista"}, grupos.get(n).map(linha))].filter(Boolean)));
    if (!visiveis.length) alvo.append(todas.length
      ? el("p", {class: "nada"}, "Nenhuma skill encontrada.")
      : el("div", {class: "sem-skills"}, icone("skill"), el("h3", {}, "Ensine o seu jeito de trabalhar"),
        el("p", {}, "Uma skill guarda instruções para um tipo de tarefa, como o formato dos seus relatórios. O agente a usa quando o pedido combinar com a descrição, ou quando você escolher.")));
  }

  async function lista() {
    original = ler = null;
    await recarregar();
    if (categoria && !categorias().includes(categoria)) categoria = "";
    const rolagem = $("skills-corpo").scrollTop;
    const busca = el("input", {class: "entrada", id: "busca-skills", type: "search", placeholder: "Buscar skills", "aria-label": "Buscar skills", autocomplete: "off", spellcheck: "false",
      oninput: e => { termo = e.target.value; filtrar(); }});
    busca.value = termo;
    const filtro = categorias().length > 0 && el("select", {class: "entrada", id: "filtro-skills", "aria-label": "Categoria", onchange: e => { categoria = e.target.value; filtrar(); }},
      el("option", {value: ""}, "Todas as categorias"), categorias().map(c => el("option", {value: c, selected: c === categoria}, c)));
    $("skills-titulo").textContent = "Skills";
    $("voltar-skills").hidden = true;
    $("skills-corpo").replaceChildren(el("div", {class: "formulario"}, busca, filtro, botao("Importar", importar, false, "importar"), botao("Nova skill", () => editor({}), true, "nova")),
      el("div", {id: "lista-skills"}));
    filtrar();
    $("skills-corpo").scrollTop = rolagem;
  }

  async function importar() {
    const s = await api.importar_skill();
    if (s) editor({...s, importada: true});
  }

  /* --- editor --- */

  const editar = async id => editor(await api.abrir_skill(id));

  function editor(s) {
    const campo = (rotulo, no, ajuda) => el("label", {class: "campo"}, el("span", {}, rotulo), no, ajuda && el("small", {}, ajuda));
    const nome = el("input", {class: "entrada", id: "skill-nome", maxlength: "80", autocomplete: "off", placeholder: "Relatório semanal"});
    const grupo = el("input", {class: "entrada", id: "skill-categoria", maxlength: "40", autocomplete: "off", placeholder: "Opcional", list: "categorias-skills"});
    const descricao = el("textarea", {class: "entrada", id: "skill-descricao", maxlength: "1024", rows: "2", placeholder: "Use ao escrever o relatório semanal de vendas ou quando pedirem o resumo da semana."});
    const texto = el("textarea", {id: "skill-instrucoes", maxlength: "50000", "aria-label": "Instruções em Markdown", spellcheck: "false", placeholder: "Escreva como o agente deve fazer este tipo de tarefa."});
    const previa = el("div", {class: "md previa", tabindex: "0", "aria-label": "Visualização"}), conta = el("span", {class: "conta"});
    let automatica = s.automatica !== false, desenho = 0;
    nome.value = s.nome || ""; grupo.value = s.categoria || ""; descricao.value = s.descricao || ""; texto.value = s.instrucoes || "";

    const chave = el("button", {type: "button", class: "chave", id: "skill-automatica", role: "switch", "aria-label": "O agente pode usar sozinho", "aria-checked": String(automatica),
      onclick: () => { automatica = !automatica; chave.setAttribute("aria-checked", String(automatica)); }});
    const desenhar = () => {
      Markdown.desenhar(previa, texto.value.trim() || "*A visualização aparece aqui.*");
      conta.textContent = texto.value.trim() ? tamanho(texto.value.length) : "";
    };
    texto.addEventListener("input", () => { clearTimeout(desenho); desenho = setTimeout(desenhar, 150); });

    // insertText mantém o desfazer (Ctrl+Z) do campo.
    const trocar = (inicio, fim, novo, marcar) => {
      texto.focus();
      texto.setSelectionRange(inicio, fim);
      document.execCommand("insertText", false, novo);
      texto.setSelectionRange(inicio + marcar[0], inicio + marcar[1]);
    };
    const envolver = (sinal, exemplo) => () => {
      const [i, f] = [texto.selectionStart, texto.selectionEnd], dentro = texto.value.slice(i, f) || exemplo;
      trocar(i, f, sinal + dentro + sinal, [sinal.length, sinal.length + dentro.length]);
    };
    const prefixar = prefixo => () => {
      const i = texto.value.lastIndexOf("\n", texto.selectionStart - 1) + 1, f = texto.selectionEnd;
      const novo = texto.value.slice(i, f).split("\n").map((l, n) => prefixo(n) + l).join("\n");
      trocar(i, f, novo, [novo.length, novo.length]);
    };
    const ferramenta = (rotulo, nomeAcessivel, f) => el("button", {type: "button", title: nomeAcessivel, "aria-label": nomeAcessivel, onmousedown: e => e.preventDefault(), onclick: f}, rotulo);
    const caixa = el("div", {class: "editor", "data-ver": "texto"});
    const aba = (id, rotulo) => el("button", {type: "button", class: "aba-editor", "data-aba": id, "aria-pressed": String(id === "texto"), onclick: () => {
      caixa.dataset.ver = id;
      desenhar();
      for (const b of caixa.querySelectorAll(".aba-editor")) b.setAttribute("aria-pressed", String(b.dataset.aba === id));
    }}, rotulo);
    caixa.append(el("div", {class: "barra-editor"},
      ferramenta(el("b", {}, "B"), "Negrito", envolver("**", "texto")), ferramenta("T", "Título", prefixar(() => "## ")),
      ferramenta("•", "Lista", prefixar(() => "- ")), ferramenta("1.", "Lista numerada", prefixar(n => `${n + 1}. `)), ferramenta("{ }", "Código", envolver("`", "código")),
      el("span", {class: "espaco"}), aba("texto", "Escrever"), aba("previa", "Visualizar")), el("div", {class: "lados"}, texto, previa));

    ler = () => ({id: s.id || "", nome: nome.value, categoria: grupo.value, descricao: descricao.value, instrucoes: texto.value, automatica, importada: !!s.importada});
    original = s.importada ? "" : JSON.stringify(ler());
    $("skills-titulo").textContent = s.id ? s.nome : s.importada ? "Conferir skill importada" : "Nova skill";
    $("voltar-skills").hidden = false;
    $("skills-corpo").replaceChildren(
      ...(s.avisos || []).map(a => el("div", {class: "msg alerta"}, a)),
      el("div", {class: "dupla"}, campo("Nome", nome), campo("Categoria", grupo)), el("datalist", {id: "categorias-skills"}, categorias().map(c => el("option", {value: c}))),
      campo("Descrição", descricao, "Diga quando usar. É por este texto que o agente reconhece a hora certa."),
      el("div", {class: "item solto"}, el("div", {}, el("strong", {}, "O agente pode usar sozinho"), el("small", {}, "Desligado, a skill só entra quando você a escolher na conversa.")), chave),
      el("h3", {}, "Instruções"), caixa,
      el("div", {class: "rodape-editor"}, conta, el("span", {class: "espaco"}), botao("Cancelar", voltar), botao(s.importada ? "Importar" : "Salvar", salvar, true)));
    $("skills-corpo").scrollTop = 0;
    desenhar();
    (s.id || s.importada ? texto : nome).focus({preventScroll: true});
    texto.setSelectionRange(0, 0);
  }

  async function salvar() {
    await api.salvar_skill(ler());
    await lista();
  }

  /** Devolve false se o usuário preferir continuar editando. */
  async function largar() {
    if (ler && JSON.stringify(ler()) !== original && !await confirmar("Descartar as alterações?", "O que você escreveu nesta skill ainda não foi salvo.", "Descartar")) return false;
    original = ler = null;
    return true;
  }
  async function voltar() { if (await largar()) await lista(); }

  /* --- na conversa --- */

  function mostrarEscolhidas() {
    escolhidas = escolhidas.filter(id => todas.some(s => s.id === id && s.ativa));
    $("escolhidas").hidden = !escolhidas.length;
    $("escolhidas").replaceChildren(...escolhidas.map(id => {
      const s = todas.find(x => x.id === id);
      return el("span", {class: "skill-escolhida", title: s.descricao}, icone("skill"), el("span", {}, s.nome),
        el("button", {type: "button", "aria-label": `Retirar ${s.nome}`, onclick: tentar(() => escolher(escolhidas.filter(x => x !== id)))}, icone("fechar")));
    }));
  }

  async function escolher(ids) {
    escolhidas = await api.escolher_skills(ids);
    mostrarEscolhidas();
  }

  async function seletor() {
    await recarregar();
    const d = $("dialogo"), ativas = todas.filter(s => s.ativa), marcadas = new Set(escolhidas);
    const fechar = () => d.close();
    d.oncancel = null;
    if (!ativas.length) {
      d.replaceChildren(el("h2", {}, "Usar skills nesta conversa"), el("div", {class: "dentro"}, todas.length ? "Todas as suas skills estão desativadas." : "Você ainda não tem skills."),
        el("div", {class: "acoes"}, botao("Cancelar", fechar), el("span", {class: "espaco"}), botao("Abrir Skills", () => { fechar(); return abrir(); }, true)));
      return d.showModal();
    }
    const alvo = el("div", {class: "opcoes skills"});
    const busca = el("input", {class: "entrada", placeholder: "Buscar skills", "aria-label": "Buscar skills", autocomplete: "off", spellcheck: "false"});
    const desenhar = () => alvo.replaceChildren(...ativas.filter(s => simples(`${s.nome} ${s.descricao} ${s.categoria}`).includes(simples(busca.value.trim()))).map(s => {
      const b = el("button", {type: "button", "aria-pressed": String(marcadas.has(s.id)), onclick: () => {
        marcadas.has(s.id) ? marcadas.delete(s.id) : marcadas.add(s.id);
        b.setAttribute("aria-pressed", String(marcadas.has(s.id)));
      }}, el("span", {}, el("b", {}, s.nome), el("small", {}, s.descricao)), icone("certo"));
      return b;
    }));
    busca.addEventListener("input", desenhar);
    desenhar();
    d.replaceChildren(el("h2", {}, "Usar skills nesta conversa"), busca, alvo, el("div", {class: "acoes"}, botao("Cancelar", fechar), el("span", {class: "espaco"}),
      botao("Usar", async () => { await escolher([...marcadas]); fechar(); $("entrada").focus(); }, true)));
    d.showModal();
  }

  /* --- abrir e fechar --- */

  async function abrir() {
    if (!await largar()) return;
    Ajustes.fechar();
    $("skills").hidden = false;
    document.body.classList.add("em-ajustes");
    $("abrir-skills").setAttribute("aria-current", "page");
    await lista();
    $("busca-skills").focus();
  }

  /** Devolve false se houver algo por salvar e o usuário quiser ficar. */
  async function fechar() {
    if ($("skills").hidden) return true;
    if (!await largar()) return false;
    $("skills").hidden = true;
    $("skills-corpo").replaceChildren();
    document.body.classList.remove("em-ajustes");
    $("abrir-skills").removeAttribute("aria-current");
    $("entrada").focus();
    return true;
  }

  document.addEventListener("keydown", e => {
    if (ler && (MAC ? e.metaKey : e.ctrlKey) && e.key.toLowerCase() === "s" && !$("skills").hidden && !$("dialogo").open) { e.preventDefault(); tentar(salvar)(); }
  });

  return {
    abrir: tentar(abrir), fechar, seletor: tentar(seletor), voltar: tentar(voltar),
    iniciar(lista) { todas = lista; },
    daConversa(ids) { escolhidas = ids; mostrarEscolhidas(); },
    get editando() { return !!ler; },
    get aberta() { return !$("skills").hidden; },
  };
})();
