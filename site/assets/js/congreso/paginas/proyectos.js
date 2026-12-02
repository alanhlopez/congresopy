// Proyectos: listado de cada cámara con el embudo arriba. Los números del resumen salen de proyectos.json
// (pipeline: proyectos.py); la lista se filtra acá. Estado en el #hash: camara, periodo, part, q, tipo, estado, alc,
// anio, autor, partido.
import { camara, camaraValida, proyectosCamara } from "../lib/datos.js";
import { el, mostrarError, $ } from "../lib/dom.js";
import { alCambiarHash, escribirEstado, leerEstado } from "../lib/estado.js";
import { apellidoNombre, fecha, numero, partidoNombre } from "../lib/formato.js";
import { avatar, coincide, listaPaginada } from "../lib/componentes.js";
import { segmentado } from "./perfil-analisis.js";
import { ESTADOS, TIPOS, embudoBarras, filaProyecto, textoBusqueda } from "./perfil-proyectos.js";

const DEFECTOS = { camara: "senado", periodo: "mandato", part: "", q: "", tipo: "", estado: "", alc: "", anio: "", autor: "", partido: "", pag: "" };
const campos = { q: $("#f-q"), tipo: $("#f-tipo"), estado: $("#f-estado"), alc: $("#f-alc"), anio: $("#f-anio"), autor: $("#f-autor"), partido: $("#f-partido") };
let cargada = "";

campos.estado.append(...Object.entries(ESTADOS).map(([k, [t]]) => el("option", { value: k }, t)));

function firmantes(p, d) {
  const ls = p.firmantes.map((id) => d.porId.get(id) || { id, nombre: "?", partido: "" });
  const nombres = ls.map((l) => l.nombre_corto || l.nombre).join(", ");
  return el("span", { class: "firmantes", title: nombres },
    el("span", { class: "firmantes__fotos", "aria-hidden": "true" }, ls.slice(0, 3).map((l) => avatar(l))),
    el("span", { class: "firmantes__texto" }, ls.length === 1 ? (ls[0].nombre_corto || ls[0].nombre) : `${numero(ls.length)} firmantes`),
    el("span", { class: "sr" }, `: ${nombres}`));
}

function resumen(per, part, info) {
  const r = per[part ? "todos" : "general"];
  const e = r.embudo;
  const uni = r.unicameral;
  const porTipo = TIPOS.filter(([k]) => r.por_tipo[k]).map(([k, n]) => `${numero(r.por_tipo[k])} ${k === "otro" ? (r.por_tipo[k] === 1 ? "otra iniciativa" : "otras iniciativas") : n.replace("Proyecto ", "")}`);
  const tarjeta = (nombre, valor, notas, clase) => el("div", { class: ["tarjeta-voto", "tarjeta-proyecto", clase] },
    el("p", { class: "tarjeta-voto__nombre" }, nombre), el("p", { class: "tarjeta-voto__n" }, valor),
    notas.filter(Boolean).map((n) => el("p", { class: "tarjeta-voto__pct" }, n)));
  return [
    el("p", { class: "nota" }, part
      ? `Incluye los de alcance particular: ${numero(per.todos.presentados)} proyectos.`
      : `Cuenta solo los ${numero(r.presentados)} de alcance general, de ${numero(per.todos.presentados)} presentados. Las pensiones, declaraciones de interés, inmuebles, denominaciones y honores quedan afuera.`),
    el("div", { class: "tarjetas-voto" },
      tarjeta("Presentados", numero(r.presentados), [`${numero(r.solo)} con una sola firma · ${numero(r.con_otros)} con varias`, porTipo.join(" · ")], "t-ley"),
      tarjeta("Con votación nominal", numero(r.con_votacion), ["La mayoría de los proyectos se votan a mano alzada; solo las votaciones nominales registran el voto de cada legislador."], "t-decl"),
      e.etapas.presentado ? tarjeta("Proyectos de ley sancionados", numero(e.etapas.sancionado), [`de ${numero(e.etapas.presentado)} presentados en la ${info.nombreLargo}`], "t-res") : null),
    e.etapas.presentado ? el("section", { class: "tarjeta", "aria-labelledby": "t-embudo" },
      el("div", { class: "tarjeta__cabecera" }, el("div", {}, el("h2", { id: "t-embudo" }, "Qué pasó con los proyectos de ley"),
        el("p", { class: "tarjeta__descripcion" }, `Proyectos de ley que ingresaron por la ${info.nombreLargo} en el período, según la etapa más avanzada a la que llegaron.`))),
      el("div", { class: "tarjeta__cuerpo" }, embudoBarras(e))) : null,
    el("p", { class: "nota" }, `Declaraciones, resoluciones y otras iniciativas: ${numero(uni.aprobado)} aprobadas · ${numero(uni.en_tramite)} en trámite · ${numero(uni.archivado)} archivadas · ${numero(uni.retirado)} retiradas.`),
  ];
}

function selectorPeriodo(P, e) {
  const legislativos = P.periodos.filter((p) => !["mandato", "12m"].includes(p.clave));
  const per = P.periodos.find((p) => p.clave === e.periodo) || P.periodos[0];
  const enLeg = legislativos.some((p) => p.clave === per.clave);
  const select = el("select", { "aria-label": "Período legislativo" },
    legislativos.map((p) => el("option", { value: p.clave, selected: p.clave === per.clave || null }, p.nombre.replace("Período ", ""))));
  select.addEventListener("change", () => guardar({ periodo: select.value }));
  return [segmentado("Período", [["mandato", "Todo el mandato"], ["12m", "Últimos 12 meses"], ["leg", "Período legislativo"]], enLeg ? "leg" : per.clave,
    (v) => guardar({ periodo: v === "leg" ? legislativos.at(-1).clave : v })),
  enLeg ? el("label", { class: "filtro selector-periodo__leg" }, "Período legislativo", select) : null,
  el("p", { class: "nota selector-periodo__rango" }, `Proyectos ingresados del ${fecha(per.desde)} al ${fecha(per.hasta)}`)];
}

async function aplicar() {
  const e = leerEstado(DEFECTOS);
  e.camara = camaraValida(e.camara);
  for (const b of document.querySelectorAll("#selector-camara button")) b.setAttribute("aria-pressed", String(b.dataset.camara === e.camara));
  try {
    const [d, P] = await Promise.all([camara(e.camara), proyectosCamara(e.camara)]);
    if (cargada !== d.clave) {
      const anios = [...new Set(P.proyectos.map((p) => p.fecha.slice(0, 4)))].sort().reverse();
      campos.anio.replaceChildren(el("option", { value: "" }, "Todos los años"), ...anios.map((a) => el("option", { value: a }, a)));
      const ids = [...new Set(P.proyectos.flatMap((p) => p.firmantes))].map((id) => d.porId.get(id)).filter(Boolean)
        .sort((a, b) => apellidoNombre(a.nombre, a.nombre_corto).localeCompare(apellidoNombre(b.nombre, b.nombre_corto), "es"));
      campos.autor.replaceChildren(el("option", { value: "" }, "Cualquiera"), ...ids.map((l) => el("option", { value: String(l.id) }, apellidoNombre(l.nombre, l.nombre_corto))));
      const partidos = [...new Set(ids.map((l) => l.partido).filter(Boolean))].sort();
      campos.partido.replaceChildren(el("option", { value: "" }, "Cualquiera"), ...partidos.map((p) => el("option", { value: p }, `${p} · ${partidoNombre(p)}`)));
      $("#nombre-camara").textContent = d.info.nombreLargo;
      $("#hasta").textContent = fecha(P.hasta);
      cargada = d.clave;
    }
    for (const [k, c] of Object.entries(campos)) if (c.value.trim() !== e[k]) c.value = e[k];   // trim: no borrar el espacio que se está escribiendo
    $("#f-part").checked = e.part === "1";
    const per = P.periodos.find((p) => p.clave === e.periodo) || P.periodos[0];
    $("#selector-periodo").replaceChildren(...selectorPeriodo(P, e).filter(Boolean));
    $("#resumen").replaceChildren(...resumen(per, e.part === "1", d.info).filter(Boolean));
    const partidoDe = (id) => d.porId.get(id)?.partido;
    const enPer = P.proyectos.filter((p) => p.fecha >= per.desde && p.fecha <= per.hasta);
    const xs = enPer.filter((p) => (!e.tipo || p.tipo === e.tipo) && (!e.estado || p.estado === e.estado)
      && (!e.alc || p.alcance === e.alc) && (!e.anio || p.fecha.startsWith(e.anio))
      && (!e.autor || p.firmantes.includes(Number(e.autor)))
      && (!e.partido || p.firmantes.some((id) => partidoDe(id) === e.partido))
      && (!e.q || coincide(p._busqueda ??= textoBusqueda(p), e.q)));
    $("#conteo").textContent = `${numero(xs.length)} de ${numero(enPer.length)} proyectos del período`;
    listaPaginada($("#lista"), xs, (p) => filaProyecto(p, firmantes(p, d)), { paso: 25, pagina: e.pag,
      alCambiarPagina: (n) => guardar({ pag: n > 1 ? String(n) : "" }), vacio: "Ningún proyecto coincide con esos filtros." });
  } catch (err) {
    mostrarError($("#lista"), `No se pudieron cargar los datos: ${err.message}`);
  }
}

/** Guarda filtros y cambios en el #hash y vuelve a dibujar. Salvo que se pida una página, vuelve a la 1. */
function guardar(cambios = {}) {
  const e = { ...leerEstado(DEFECTOS), ...Object.fromEntries(Object.entries(campos).map(([k, c]) => [k, c.value.trim()])),
    part: $("#f-part").checked ? "1" : "", pag: "", ...cambios };
  escribirEstado(e, DEFECTOS);
  return aplicar();
}

$("#filtros").addEventListener("submit", (ev) => ev.preventDefault());
campos.q.addEventListener("input", () => guardar());
for (const k of ["tipo", "estado", "alc", "anio", "autor", "partido"]) campos[k].addEventListener("change", () => guardar());
$("#f-part").addEventListener("change", () => guardar());
for (const b of document.querySelectorAll("#selector-camara button")) {
  b.addEventListener("click", () => guardar({ camara: b.dataset.camara, anio: "", autor: "", partido: "" }));
}
alCambiarHash(aplicar);
aplicar();
