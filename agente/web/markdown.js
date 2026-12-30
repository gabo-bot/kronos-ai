/* Markdown -> elementos da página. O texto do modelo entra sempre como texto, nunca como HTML:
   o que ele tiver lido em um site não consegue virar código nesta janela. */
"use strict";

function el(marca, props = {}, ...filhos) {
  const e = document.createElement(marca);
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "class") e.className = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  e.append(...filhos.flat().filter(f => f != null && f !== false));
  return e;
}

const MAC = /Mac/.test(navigator.platform);
// Nos atalhos da página, o Mac usa Command. A parada de emergência é Ctrl+Alt+P em todos.
const atalhoVisivel = t => MAC ? t.replace(/Ctrl\+(?!Alt)/g, "\u2318") : t;

function icone(nome, classe) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const u = document.createElementNS("http://www.w3.org/2000/svg", "use");
  u.setAttribute("href", "#i-" + nome);
  if (classe) s.setAttribute("class", classe);
  s.setAttribute("aria-hidden", "true");
  s.append(u);
  return s;
}

const Markdown = (() => {
  const EM_LINHA = /(`+)([\s\S]+?)\1(?!`)|\*\*([\s\S]+?)\*\*|__([\s\S]+?)__|~~([\s\S]+?)~~|\*([^\s*][^*]*?)\*|(?<![\w])_([^\s_][^_]*?)_(?![\w])|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<>()"']*[^\s<>()"'.,;:!?])/;

  function emLinha(texto) {
    const saida = [];
    let m;
    while ((m = EM_LINHA.exec(texto))) {
      if (m.index) saida.push(texto.slice(0, m.index));
      if (m[2] != null) saida.push(el("code", {}, m[2].trim() || m[2]));
      else if (m[3] != null || m[4] != null) saida.push(el("strong", {}, ...emLinha(m[3] ?? m[4])));
      else if (m[5] != null) saida.push(el("s", {}, ...emLinha(m[5])));
      else if (m[6] != null || m[7] != null) saida.push(el("em", {}, ...emLinha(m[6] ?? m[7])));
      else {
        const url = m[9] ?? m[10];
        saida.push(el("a", {href: url, title: url}, m[8] ?? url));
      }
      texto = texto.slice(m.index + m[0].length);
    }
    if (texto) saida.push(texto);
    return saida;
  }

  // Quebras simples dentro do parágrafo são mantidas, como o modelo costuma esperar em um chat.
  const comQuebras = linhas => linhas.flatMap((l, i) => i ? [el("br"), ...emLinha(l)] : emLinha(l));

  function bloco(codigo, lingua) {
    const botao = el("button", {type: "button", onclick: async () => {
      await copiar(codigo);
      botao.lastChild.data = "Copiado";
      setTimeout(() => botao.lastChild.data = "Copiar", 1600);
    }}, icone("copiar"), "Copiar");
    return el("div", {class: "bloco"}, el("div", {}, el("span", {}, lingua || "texto"), botao),
      el("pre", {}, el("code", {}, codigo)));
  }

  const ITEM = /^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/;
  const celulas = l => l.trim().replace(/^\||\|$/g, "").split(/(?<!\\)\|/).map(c => c.trim().replace(/\\\|/g, "|"));

  function lista(linhas) {
    const base = ITEM.exec(linhas[0])[1].length, ordenada = /\d/.test(ITEM.exec(linhas[0])[2]);
    const itens = [];
    for (const l of linhas) {
      const m = ITEM.exec(l);
      if (m && m[1].length < base + 2) itens.push([m[3]]);
      else itens.at(-1).push(l);
    }
    const recuo = ls => Math.min(...ls.filter(l => l.trim()).map(l => l.search(/\S/)));
    return el(ordenada ? "ol" : "ul", ordenada ? {start: parseInt(ITEM.exec(linhas[0])[2])} : {},
      itens.map(([primeira, ...resto]) => {
        const r = resto.some(l => l.trim()) ? recuo(resto) : 0;
        return el("li", {}, ...emLinha(primeira), ...blocos(resto.map(l => l.slice(r))));
      }));
  }

  function blocos(linhas) {
    const saida = [];
    let i = 0;
    const ate = parar => { const c = i; while (i < linhas.length && !parar(linhas[i])) i++; return linhas.slice(c, i); };
    while (i < linhas.length) {
      const l = linhas[i];
      let m;
      if (!l.trim()) i++;
      else if ((m = /^\s*(`{3,}|~{3,})\s*([^\s`]*)/.exec(l))) {
        i++;
        const codigo = ate(x => x.trim().startsWith(m[1]) && !x.trim().slice(m[1].length).trim());
        i++;  // a cerca final; ausente enquanto a resposta é escrita
        saida.push(bloco(codigo.join("\n"), m[2]));
      } else if ((m = /^(#{1,6})\s+(.+?)\s*#*$/.exec(l))) {
        saida.push(el("h" + Math.min(4, m[1].length), {}, ...emLinha(m[2])));
        i++;
      } else if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(l)) {
        saida.push(el("hr"));
        i++;
      } else if (/^\s*>/.test(l)) {
        saida.push(el("blockquote", {class: "md"}, ...blocos(ate(x => !/^\s*>/.test(x)).map(x => x.replace(/^\s*>\s?/, "")))));
      } else if (l.includes("|") && /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/.test(linhas[i + 1] || "")) {
        const cabeca = celulas(l);
        i += 2;
        const corpo = ate(x => !x.includes("|")).map(celulas);
        saida.push(el("div", {class: "tabela"}, el("table", {},
          el("thead", {}, el("tr", {}, cabeca.map(c => el("th", {}, ...emLinha(c))))),
          el("tbody", {}, corpo.map(r => el("tr", {}, cabeca.map((_, n) => el("td", {}, ...emLinha(r[n] || "")))))))));
      } else if (ITEM.test(l)) {
        const c = i++;
        while (i < linhas.length) {
          const x = linhas[i], vazia = !x.trim();
          if (vazia && !(ITEM.test(linhas[i + 1] || "") || /^\s{2,}\S/.test(linhas[i + 1] || ""))) break;
          if (!vazia && !ITEM.test(x) && !/^\s{2,}/.test(x)) break;
          i++;
        }
        saida.push(lista(linhas.slice(c, i)));
      } else {
        const c = i++;
        while (i < linhas.length && linhas[i].trim() && !/^\s*(`{3,}|~{3,}|>|#{1,6}\s)/.test(linhas[i]) && !ITEM.test(linhas[i])) i++;
        saida.push(el("p", {}, ...comQuebras(linhas.slice(c, i))));
      }
    }
    return saida;
  }

  return {desenhar: (alvo, texto) => alvo.replaceChildren(...blocos(texto.replace(/\r\n?/g, "\n").split("\n")))};
})();

async function copiar(texto) {
  try {
    await navigator.clipboard.writeText(texto);
  } catch {  // sem permissão da área de transferência: o caminho antigo
    const t = el("textarea");
    t.value = texto;
    document.body.append(t);
    t.select();
    document.execCommand("copy");
    t.remove();
  }
}
