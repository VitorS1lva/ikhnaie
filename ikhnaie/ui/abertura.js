// O medalhão se desenha ao abrir a janela e vai para o lugar dele no menu.
// O desenho vem do próprio medalhao.svg: se a logo mudar, a animação acompanha.
"use strict";

const PINCEL = "cubic-bezier(.45, 0, .2, 1)";

const tracado = (tag, props) => {
  const no = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(props)) no.setAttribute(k, v);
  return no;
};

// Cada "M" começa um traço separado
const separar = (caminho) => caminho.getAttribute("d").split(/(?=M)/).filter(Boolean);

function pincelar(svg, anel, busto) {
  const animacoes = [];
  const animar = (no, quadros, opcoes) => animacoes.push(no.animate(quadros, { fill: "both", easing: PINCEL, ...opcoes }));

  // Os ganchos da grega surgem em volta do círculo, um puxando o outro
  const ganchos = separar(anel);
  ganchos.forEach((d, i) => {
    const gancho = tracado("path", { d, fill: "none", stroke: "currentColor", pathLength: 1, "stroke-dasharray": "1 2",
      "stroke-width": anel.getAttribute("stroke-width"), "stroke-linecap": anel.getAttribute("stroke-linecap") });
    svg.append(gancho);
    // Passa um pouco de 1: a ponta quadrada apareceria antes da hora
    animar(gancho, { strokeDashoffset: [1.08, 0] }, { delay: 350 + (i / ganchos.length) * 1000, duration: 520 });
  });

  // O traço corre pelo contorno e depois engrossa. Recortado pela silhueta, engrossar é preencher
  const recorte = tracado("clipPath", { id: "silhueta" });
  recorte.append(tracado("path", { d: busto.getAttribute("d"), "clip-rule": "evenodd" }));
  const tinta = tracado("g", { transform: busto.getAttribute("transform"), "clip-path": "url(#silhueta)" });
  svg.append(recorte, tinta);
  separar(busto).forEach((d, i) => {
    const pinceis = i ? 1 : 5; // o contorno de fora é muito mais longo que os detalhes
    const traco = tracado("path", { d, fill: "none", stroke: "currentColor", pathLength: pinceis, "stroke-linecap": "round", "stroke-linejoin": "round" });
    tinta.append(traco);
    const delay = i ? 500 + i * 45 : 0;
    animar(traco, { strokeDasharray: ["0 1", "1 0"] }, { delay, duration: i ? 700 : 1500 });
    animar(traco, { strokeWidth: ["6px", "34px", "46px", "190px"], offset: [0, 0.35, 0.7, 1] }, { delay, duration: 1900 - delay, easing: "linear" });
  });
  return animacoes;
}

async function abertura() {
  const raiz = document.documentElement, palco = document.querySelector("#abertura");
  const destino = document.querySelector(".marca .medalhao"), nome = document.querySelector(".marca .nome");
  const animacoes = [];
  let pular = false;
  const fim = () => {
    raiz.classList.remove("abrindo", "chegando");
    palco.remove();
    for (const tipo of ["pointerdown", "keydown"]) removeEventListener(tipo, adiantar, true);
  };
  const adiantar = (e) => {
    // A janela ganha o foco ao abrir: quem estava digitando não quis pular
    if (e?.type === "keydown" && !["Escape", "Enter", " "].includes(e.key)) return;
    pular = true;
    animacoes.forEach((a) => a.finish());
  };
  // Com um endereço, a janela foi aberta para mostrar algo: não faz quem usa esperar
  if (location.hash || matchMedia("(prefers-reduced-motion: reduce)").matches) return fim();
  for (const tipo of ["pointerdown", "keydown"]) addEventListener(tipo, adiantar, true);
  const terminar = async (novas) => {
    animacoes.push(...novas);
    if (pular) adiantar();
    await Promise.all(novas.map((a) => a.finished));
  };
  const limite = setTimeout(fim, 8000); // a animação nunca pode impedir o uso
  try {
    const original = new DOMParser().parseFromString(await (await fetch("/medalhao.svg")).text(), "image/svg+xml").documentElement;
    const svg = tracado("svg", { viewBox: original.getAttribute("viewBox") });
    palco.append(svg);
    await terminar(pincelar(svg, ...original.querySelectorAll("path")));
    raiz.classList.replace("abrindo", "chegando");
    const de = svg.getBoundingClientRect(), para = destino.getBoundingClientRect();
    const x = para.x + para.width / 2 - de.x - de.width / 2, y = para.y + para.height / 2 - de.y - de.height / 2;
    const opcoes = { duration: 620, easing: "cubic-bezier(.7, 0, .15, 1)", fill: "both" };
    await terminar([
      svg.animate({ transform: ["none", `translate(${x}px, ${y}px) scale(${para.width / de.width})`] }, opcoes),
      palco.animate({ backgroundColor: [getComputedStyle(palco).backgroundColor, "transparent"] }, opcoes),
      nome.animate({ opacity: [0, 1], letterSpacing: [".5em", ".2em"] }, { duration: 700, delay: 120, easing: "ease-out", fill: "backwards" }),
    ]);
  } catch (e) {
    console.error(e); // sem a animação, a janela só aparece
  } finally {
    clearTimeout(limite);
    fim();
  }
}
