// Perfil del legislador: pestaña «¿Qué propuso?». Los números salen de proyectos.json (pipeline: proyectos.py); acá
// solo se dibujan y se filtra la lista. SILpy no distingue autor de cofirmante: todos son «firmantes».
// Estado en el #hash (compartido con «¿Cómo votó?»: periodo y sub): part (incluir alcance particular), pgran y los
// filtros de la lista (pq, ptipo, pfirma, pestado, palc, panio).
import { el } from "../lib/dom.js";
import { enlace } from "../lib/estado.js";
import { fecha, numero, partidoClase, partidoNombre } from "../lib/formato.js";
import { avatar, chipPartido, chipResultado, coincide, enlaceLegislador, listaPaginada, tituloSilpy } from "../lib/componentes.js";
import { conectar } from "../lib/tooltip.js";
import { anchoTexto, escala } from "../lib/graficos.js";
import { segmentado } from "./perfil-analisis.js";

export const DEFECTOS_PROYECTOS = { part: "", pgran: "mes", pq: "", ptipo: "", pfirma: "", pestado: "", palc: "", panio: "" };

export const TIPOS = [["ley", "Proyecto de ley", "t-ley"], ["declaracion", "Proyecto de declaración", "t-decl"], ["resolucion", "Proyecto de resolución", "t-res"],
  ["otro", "Otra iniciativa (juicio político, interpelación…)", "t-otro"]];
const NOMBRE_TIPO = Object.fromEntries(TIPOS.map(([k, n]) => [k, n]));
export const ESTADOS = {
  promulgado: ["Promulgado", "pos"], sancionado: ["Sancionado", "pos"], aprobado: ["Aprobado", "pos"],
  media_sancion: ["Media sanción", "neutro"], en_tramite: ["En trámite", "neutro"],
  objetado: ["Vetado", "neg"], rechazado: ["Rechazado", "neg"], archivado: ["Archivado", "neutro"], retirado: ["Retirado", "neutro"],
};
const ETAPAS = [["presentado", "Presentados"], ["dictamen", "Con dictamen"], ["media_sancion", "Media sanción"], ["sancionado", "Sancionados"], ["promulgado", "Promulgados"]];
export const MOTIVOS = { pension: "Pensión graciable", inmueble: "Inmueble", denominacion: "Denominación", interes: "Declaración de interés", honores: "Honores" };
const MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
const MESES_LARGOS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"];
const pct = (x) => (x === null || x === undefined ? "—" : `${numero(Math.round(x))} %`);

function etiquetaTramo(t, g, larga = false) {
  if (g === "anio") return t;
  if (g === "mes") return larga ? `${MESES_LARGOS[Number(t.slice(5, 7)) - 1]} de ${t.slice(0, 4)}` : `${MESES[Number(t.slice(5, 7)) - 1]} ${t.slice(2, 4)}`;
  return larga ? `semana del ${fecha(t)}` : `${t.slice(8, 10)}/${t.slice(5, 7)}`;
}

export const chipEstado = (estado) => {
  const [t, tono] = ESTADOS[estado] || [estado, "neutro"];
  return el("span", { class: ["chip", "chip-resultado", `tono-${tono}`] }, t);
};

const chipFirma = (n) => el("span", { class: ["chip", "chip-firma"], title: n > 1 ? `Lo firmaron ${n} legisladores` : "Lo firmó solo" },
  n > 1 ? `Con ${numero(n - 1)} más` : "Solo");

const enlaceVot = (v) => enlace("votacion.html", { camara: v.camara, id: v.id });
const urlSilpy = (id) => `https://silpy.congreso.gov.py/web/expediente/${id}`;

export function textoBusqueda(p) {
  return " " + [p.titulo, p.numero, p.subtipo || NOMBRE_TIPO[p.tipo], ESTADOS[p.estado]?.[0], MOTIVOS[p.motivo]].filter(Boolean).join(" ")
    .normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
}

// ---------- Lista: resumen ----------
function tarjeta(nombre, valor, notas, clase = "t-ley") {
  return el("div", { class: ["tarjeta-voto", "tarjeta-proyecto", clase] },
    el("p", { class: "tarjeta-voto__nombre" }, nombre),
    el("p", { class: "tarjeta-voto__n" }, valor),
    notas.filter(Boolean).map((n) => el("p", { class: "tarjeta-voto__pct" }, n)));
}

export function embudoBarras(emb) {
  const n = emb.etapas.presentado;
  return el("div", { class: "embudo" },
    el("ol", { class: "embudo__etapas" }, ETAPAS.map(([k, nombre]) => {
      const x = emb.etapas[k];
      return el("li", { class: "embudo__fila" },
        el("span", { class: "embudo__nombre" }, nombre),
        el("span", { class: "medidor embudo__barra t-ley", "aria-hidden": "true" }, el("span", { vars: { "--w": `${n ? (100 * x) / n : 0}%` } })),
        el("span", { class: "embudo__dato" }, el("strong", {}, numero(x)), el("span", { class: "nota" }, ` ${pct(n ? (100 * x) / n : null)}`)));
    })),
    el("p", { class: "embudo__aparte" }, "Aparte: ",
      [["objetados", "vetados"], ["rechazados", "rechazados"], ["archivados", "archivados"], ["retirados", "retirados"], ["en_tramite", "en trámite"]]
        .map(([k, t]) => `${numero(emb[k])} ${t}`).join(" · ")));
}

function resumen(P, per, part, nombreCamara) {
  const r = per[part ? "todos" : "general"];
  const total = per.todos.presentados;
  const aviso = el("p", { class: "nota" }, part
    ? `Incluye los ${numero(total - per.general.presentados)} de alcance particular (pensiones, declaraciones de interés, inmuebles, denominaciones y honores).`
    : `Cuenta solo los ${numero(r.presentados)} de alcance general, de ${numero(total)} presentados. Las pensiones, declaraciones de interés, inmuebles, denominaciones y honores quedan afuera.`);
  const pedidos = r.pedidos_informe
    ? el("p", { class: "aviso-nota" }, `Además firmó ${numero(r.pedidos_informe)} ${r.pedidos_informe === 1 ? "pedido" : "pedidos"} de informe en este período. No entran en esta pestaña: son pedidos de información al Ejecutivo u otros organismos, no proyectos.`)
    : null;
  if (!r.presentados) {
    return el("section", { class: "seccion", "aria-label": "Resumen de sus proyectos en el período" },
      el("p", { class: "vacio" }, total && !part
        ? "No presentó proyectos de alcance general en este período. Activá «Incluir… alcance particular» para ver los demás."
        : "No presentó proyectos en este período."),
      pedidos);
  }
  const e = r.embudo;
  const leyes = e.etapas.presentado;
  const med = r.mediana_camara;
  const porTipo = TIPOS.filter(([k]) => r.por_tipo[k]).map(([k, n]) => `${numero(r.por_tipo[k])} ${k === "otro" ? (r.por_tipo[k] === 1 ? "otra iniciativa" : "otras iniciativas") : n.replace("Proyecto ", "")}`);
  const uni = r.unicameral;
  const nUni = uni.aprobado + uni.archivado + uni.retirado + uni.en_tramite;
  return el("section", { class: "seccion proyectos-resumen", "aria-label": "Resumen de sus proyectos en el período" },
    aviso,
    el("div", { class: "tarjetas-voto" },
      tarjeta("Presentados", numero(r.presentados), [`${numero(r.solo)} solo · ${numero(r.con_otros)} con otros firmantes`, porTipo.join(" · ")]),
      tarjeta("Con votación nominal", numero(r.con_votacion), ["La mayoría de los proyectos se votan a mano alzada; solo las votaciones nominales registran el voto de cada legislador."], "t-decl"),
      leyes ? tarjeta("Llegaron a sanción", pct(r.pct_etapas.sancionado), [
        `${numero(e.etapas.sancionado)} de sus ${numero(leyes)} proyectos de ley`,
        med.sancionado !== null ? `Mediana de la ${nombreCamara}: ${pct(med.sancionado)}` : null], "t-res") : null),
    leyes
      ? el("section", { class: "tarjeta", "aria-labelledby": "t-embudo" },
        el("div", { class: "tarjeta__cabecera" }, el("div", {}, el("h2", { id: "t-embudo" }, "Qué pasó con sus proyectos de ley"),
          el("p", { class: "tarjeta__descripcion" }, "Cada barra cuenta los proyectos que llegaron al menos a esa etapa, sobre el total presentado."))),
        el("div", { class: "tarjeta__cuerpo" }, embudoBarras(e)))
      : el("p", { class: "nota" }, "No presentó proyectos de ley en este período."),
    nUni ? el("p", { class: "nota" }, `Declaraciones, resoluciones y otras iniciativas (sin embudo): ${numero(uni.aprobado)} aprobadas · ${numero(uni.en_tramite)} en trámite · ${numero(uni.archivado)} archivadas · ${numero(uni.retirado)} retiradas.`) : null,
    pedidos);
}

// ---------- Lista: tabla ----------
/** Fila de un proyecto; firma = celda de firmantes (en el perfil, «Solo» o «Con N más»). */
export function filaProyecto(p, firma = chipFirma(p.firmantes)) {
  const v = p.votacion;
  return el("li", { class: "fila-votacion fila-proyecto" },
    el("time", { class: "fila-votacion__fecha", datetime: p.fecha }, fecha(p.fecha)),
    el("div", { class: "fila-votacion__asunto" },
      el("a", { href: urlSilpy(p.id), class: "fila-votacion__link", target: "_blank", rel: "noopener" }, p.subtipo || NOMBRE_TIPO[p.tipo],
        el("span", { class: "sep", "aria-hidden": "true" }, "·"), el("span", { class: "fila-votacion__expediente" }, p.numero)),
      tituloSilpy(p.titulo),
      p.alcance === "particular" ? el("span", { class: "chip chip-alcance" }, `Particular · ${MOTIVOS[p.motivo] || p.motivo}`) : null),
    el("div", { class: "fila-proyecto__firma" }, el("span", { class: "sr" }, "Firma: "), firma),
    el("div", { class: "fila-proyecto__estado" }, chipEstado(p.estado),
      p.fecha_estado ? el("span", { class: "nota fila-proyecto__fecha-estado" }, fecha(p.fecha_estado)) : null),
    el("div", { class: "fila-proyecto__votacion" },
      v ? [el("a", { href: enlaceVot(v) }, el("span", { class: "sr" }, "Votación nominal: "), chipResultado(v.resultado)),
        el("span", { class: "nota" }, ` ${fecha(v.fecha)}${p.votaciones > 1 ? ` · ${p.votaciones} votaciones` : ""}`)]
        : el("span", { class: "nota", title: "Sin votación nominal" }, "—")),
    el("a", { class: "fila-votacion__fuente", href: urlSilpy(p.id), target: "_blank", rel: "noopener" }, "SILpy ", el("span", { "aria-hidden": "true" }, "↗"),
      el("span", { class: "sr" }, " (el expediente en SILpy, se abre en otra pestaña)")));
}

function tablaProyectos(ctx) {
  const { P, e, guardar } = ctx;
  const anios = [...new Set(P.proyectos.map((p) => p.fecha.slice(0, 4)))].sort().reverse();
  const sel = (id, opciones, valor) => el("select", { id }, opciones.map(([v, t]) => el("option", { value: v, selected: v === valor || null }, t)));
  const campos = {
    pq: el("input", { type: "search", id: "p-q", placeholder: "Palabras del título o número de expediente", autocomplete: "off", value: e.pq }),
    ptipo: sel("p-tipo", [["", "Todos los tipos"], ...TIPOS.map(([k, n]) => [k, n])], e.ptipo),
    pfirma: sel("p-firma", [["", "Solo o con otros"], ["solo", "Solo"], ["otros", "Con otros firmantes"]], e.pfirma),
    pestado: sel("p-estado", [["", "Todos los estados"], ...Object.entries(ESTADOS).map(([k, [t]]) => [k, t])], e.pestado),
    palc: sel("p-alc", [["", "Todos"], ["general", "General"], ["particular", "Particular"]], e.palc),
    panio: sel("p-anio", [["", "Todos los años"], ...anios.map((a) => [a, a])], e.panio),
  };
  const conteo = el("p", { class: "tarjeta__descripcion", "aria-live": "polite" });
  const lista = el("div");
  const filtrar = () => {
    const f = Object.fromEntries(Object.entries(campos).map(([k, c]) => [k, c.value.trim()]));
    const per = ctx.periodo;
    const enPer = P.proyectos.filter((p) => p.fecha >= per.desde && p.fecha <= per.hasta);
    const xs = enPer.filter((p) => (!f.ptipo || p.tipo === f.ptipo) && (!f.pestado || p.estado === f.pestado)
      && (!f.palc || p.alcance === f.palc) && (!f.panio || p.fecha.startsWith(f.panio))
      && (!f.pfirma || (f.pfirma === "solo") === (p.firmantes === 1))
      && (!f.pq || coincide(p._busqueda ??= textoBusqueda(p), f.pq)));
    conteo.textContent = `${numero(xs.length)} de ${numero(enPer.length)} proyectos del período`;
    listaPaginada(lista, xs, (p) => filaProyecto(p), { paso: 50, vacio: "Ningún proyecto coincide con esos filtros." });
    return f;
  };
  for (const [k, c] of Object.entries(campos)) c.addEventListener(k === "pq" ? "input" : "change", () => guardar(filtrar()));
  filtrar();
  return el("section", { class: "tarjeta", "aria-labelledby": "t-proyectos" },
    el("div", { class: "tarjeta__cabecera" }, el("div", {}, el("h2", { id: "t-proyectos" }, "Sus proyectos"), conteo)),
    el("div", { class: "tarjeta__filtros" },
      el("form", { class: "filtros", role: "search", on: { submit: (ev) => ev.preventDefault() } },
        el("label", { class: "filtro filtro-ancho" }, "Buscar", campos.pq),
        el("label", { class: "filtro" }, "Tipo", campos.ptipo),
        el("label", { class: "filtro" }, "Firma", campos.pfirma),
        el("label", { class: "filtro" }, "Estado", campos.pestado),
        el("label", { class: "filtro" }, "Alcance", campos.palc),
        el("label", { class: "filtro" }, "Año", campos.panio))),
    el("div", { class: "tarjeta__lista lista-votaciones" },
      el("div", { class: "columnas-votaciones columnas-proyectos", "aria-hidden": "true" },
        el("span", {}, "Fecha"), el("span", {}, "Proyecto"), el("span", {}, "Firma"), el("span", {}, "Estado"), el("span", {}, "Votación nominal"), el("span", {}, "Fuente")),
      lista));
}

// ---------- Panel ----------
function metodologia() {
  return el("details", { class: "tarjeta__metodologia panel-metodologia" }, el("summary", {}, "Fuente, método y límites"),
    el("ul", {},
      el("li", {}, "Fuente: búsqueda avanzada de expedientes de SILpy y la página de cada proyecto de ley (trámite, votaciones y ley), desde el 1 de julio de 2023."),
      el("li", {}, "SILpy no distingue al autor de los cofirmantes: publica la lista de firmantes en orden alfabético. Por eso todos figuran como «firmante», con la cantidad de firmas."),
      el("li", {}, "Alcance particular: pensiones graciables, declaraciones de interés, desafectaciones, expropiaciones o transferencias de inmuebles, denominaciones y honores (premios, homenajes, reconocimientos). Se detecta con reglas sobre el título y puede fallar en casos raros."),
      el("li", {}, "Embudo (solo proyectos de ley), acumulado: cada etapa cuenta los que llegaron al menos hasta ahí. Con dictamen = alguna comisión dictaminó (o lo superó: los tratados sobre tablas pasan sin dictamen); media sanción = aprobado en la cámara de origen; sancionado = aprobado por las dos cámaras (o sanción automática); promulgado = el Ejecutivo lo promulgó. Vetado = hubo objeción del Ejecutivo."),
      el("li", {}, "Declaraciones, resoluciones y otras iniciativas (juicio político, citación e interpelación, resolución bicameral): su estado sale del listado de SILpy (aprobado, en trámite, archivado, retirado). En un juicio político, «aprobado» es que Diputados formuló la acusación."),
      el("li", {}, "Votación nominal: la mayoría de los proyectos se votan a mano alzada y no queda registrado el voto de cada legislador.")));
}

/** Crea la pestaña. Devuelve { nodo, dibujar(e) }; dibujar se llama con el estado del hash cada vez que cambia. */
export function crearPanelProyectos({ d, l, P, cambiar, guardar, SUBS, subpestanas }) {
  const panel = (v) => el("div", { role: "tabpanel", id: `psubpanel-${v}`, "aria-labelledby": `psub-${v}`, class: "panel-pestana" });
  const c = { selector: el("div"), toggle: el("div"), subs: el("div"), lista: panel("lista"), analisis: panel("analisis"), datos: panel("datos") };
  const nodo = [
    el("p", { class: "panel-bajada" }, "Proyectos de ley, de declaración y de resolución, y otras iniciativas como juicios políticos o interpelaciones, que presentó como firmante (SILpy no distingue autor de cofirmante)."),
    c.selector, c.toggle, c.subs, c.lista, c.analisis, c.datos, metodologia()];
  let tabla = null, clavePrevia = null;

  function selector(e, per) {
    const legislativos = P.periodos.filter((p) => !["mandato", "12m"].includes(p.clave));
    const enLeg = legislativos.some((p) => p.clave === per.clave);
    const select = el("select", { id: "p-periodo-leg", "aria-label": "Período legislativo" },
      legislativos.map((p) => el("option", { value: p.clave, selected: p.clave === per.clave || null }, p.nombre.replace("Período ", ""))));
    select.addEventListener("change", () => cambiar({ periodo: select.value, pgran: "mes" }));
    return el("div", { class: "selector-periodo" },
      segmentado("Período", [["mandato", "Todo el mandato"], ["12m", "Últimos 12 meses"], ["leg", "Período legislativo"]], enLeg ? "leg" : per.clave,
        (v) => cambiar({ periodo: v === "leg" ? legislativos.at(-1).clave : v, pgran: "mes" })),
      enLeg && el("label", { class: "filtro selector-periodo__leg" }, "Período legislativo", select),
      el("p", { class: "nota selector-periodo__rango", "aria-live": "polite" }, `Proyectos ingresados del ${fecha(per.desde)} al ${fecha(per.hasta)}`));
  }

  function dibujar(e) {
    const per = P.periodos.find((p) => p.clave === e.periodo) || P.periodos[0];
    const part = e.part === "1";
    c.selector.replaceChildren(selector(e, per));
    const casilla = el("input", { type: "checkbox", id: "p-part", checked: part || null });
    casilla.addEventListener("change", () => cambiar({ part: casilla.checked ? "1" : "" }));
    c.toggle.replaceChildren(el("label", { class: "interruptor" }, casilla, el("span", {}, "Incluir pensiones, declaraciones de interés y otros de alcance particular")));
    c.subs.replaceChildren(subpestanas(e, "p"));
    const sub = SUBS.some(([v]) => v === e.sub) ? e.sub : "lista";
    c.lista.hidden = sub !== "lista";
    c.analisis.hidden = sub !== "analisis";
    c.datos.hidden = sub !== "datos";
    const ctxBase = { P, d, l, e, per, part, cambiar, nombreCamara: d.info.nombreLargo, r: per[part ? "todos" : "general"] };
    if (sub === "lista") {
      const clave = `${per.clave}`;
      if (!tabla || clave !== clavePrevia) { tabla = tablaProyectos({ ...ctxBase, periodo: per, guardar }); clavePrevia = clave; }
      c.lista.replaceChildren(resumen(P, per, part, d.info.nombreLargo), P.proyectos.length ? tabla : "");
    }
  }
  return { nodo, dibujar };
}

/** Línea del encabezado del perfil: proyectos (con las otras iniciativas) y pedidos de informe de todo el mandato. */
export function resumenCabecera(P, irAProyectos) {
  if (!P) return null;
  const m = P.periodos.find((p) => p.clave === "mandato").todos;
  const n = m.presentados, ped = m.pedidos_informe;
  if (!n && !ped) return el("p", { class: "nota perfil-cabecera__proyectos" }, "En el mandato no firmó proyectos ni pedidos de informe.");
  const partes = [];
  if (n) partes.push(`${numero(n)} ${n === 1 ? "proyecto o iniciativa" : "proyectos e iniciativas"}`);
  if (ped) partes.push(`${numero(ped)} ${ped === 1 ? "pedido" : "pedidos"} de informe`);
  const a = el("a", { href: "#", on: { click: (ev) => { ev.preventDefault(); irAProyectos(); } } }, "Ver qué propuso");
  return el("p", { class: "nota perfil-cabecera__proyectos" }, `En el mandato firmó ${partes.join(" y ")}. `, a,
    el("span", { "aria-hidden": "true" }, " →"));
}
