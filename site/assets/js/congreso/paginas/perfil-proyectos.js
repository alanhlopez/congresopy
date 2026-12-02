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

export const DEFECTOS_PROYECTOS = { part: "", pgran: "mes", pq: "", ptipo: "", pfirma: "", pestado: "", palc: "", panio: "", ppag: "" };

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
  let pagina = Number(e.ppag) || 1;
  const filtrar = () => {
    const f = Object.fromEntries(Object.entries(campos).map(([k, c]) => [k, c.value.trim()]));
    const per = ctx.periodo;
    const enPer = P.proyectos.filter((p) => p.fecha >= per.desde && p.fecha <= per.hasta);
    const xs = enPer.filter((p) => (!f.ptipo || p.tipo === f.ptipo) && (!f.pestado || p.estado === f.pestado)
      && (!f.palc || p.alcance === f.palc) && (!f.panio || p.fecha.startsWith(f.panio))
      && (!f.pfirma || (f.pfirma === "solo") === (p.firmantes === 1))
      && (!f.pq || coincide(p._busqueda ??= textoBusqueda(p), f.pq)));
    conteo.textContent = `${numero(xs.length)} de ${numero(enPer.length)} proyectos del período`;
    listaPaginada(lista, xs, (p) => filaProyecto(p), { paso: 25, pagina, vacio: "Ningún proyecto coincide con esos filtros.",
      alCambiarPagina: (n) => { pagina = n; guardar({ ppag: n > 1 ? String(n) : "" }); filtrar(); } });
    return f;
  };
  // Con otros filtros, de vuelta a la página 1
  for (const [k, c] of Object.entries(campos)) c.addEventListener(k === "pq" ? "input" : "change", () => { pagina = 1; guardar({ ...filtrar(), ppag: "" }); });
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

// ---------- Análisis ----------
function graficoTiempo(s, g, ancho, part) {
  const ml = 34, mr = 8, mt = 10, mb = 26;
  const alto = ancho < 560 ? 210 : 250;
  const val = (k, i) => s[`${k}_g`][i] + (part ? s[`${k}_p`][i] : 0);
  const totales = s.tramos.map((_, i) => TIPOS.reduce((a, [k]) => a + val(k, i), 0));
  const max = Math.max(1, ...totales);
  const x = escala(0, s.tramos.length, ml, ancho - mr);
  const y = escala(0, max, alto - mb, mt);
  const banda = (ancho - ml - mr) / s.tramos.length;
  const svg = el("svg:svg", { class: "barras-tiempo", viewBox: `0 0 ${ancho} ${alto}`, width: ancho, height: alto, role: "group",
    "aria-label": "Proyectos presentados por tramo, apilados por tipo" });
  const eje = el("svg:g", { class: "eje", "aria-hidden": "true" });
  const paso = max > 40 ? Math.ceil(max / 40) * 10 : max > 10 ? 5 : max > 4 ? 2 : 1;
  for (let v = 0; v <= max; v += paso) {
    eje.append(el("svg:line", { x1: ml, x2: ancho - mr, y1: y(v), y2: y(v), class: "eje__guia" }),
      el("svg:text", { x: ml - 5, y: y(v) + 4, "text-anchor": "end", class: "eje__texto" }, numero(v)));
  }
  const cada = Math.max(1, Math.ceil(anchoTexto("may 26", 11) / banda));
  s.tramos.forEach((t, i) => { if (i % cada === 0) eje.append(el("svg:text", { x: x(i) + banda / 2, y: alto - mb + 15, "text-anchor": "middle", class: "eje__texto" }, etiquetaTramo(t, g))); });
  svg.append(eje);
  const w = Math.max(2, banda * 0.72);
  s.tramos.forEach((t, i) => {
    const grupo = el("svg:g", { class: "barra-tramo", role: "img", tabindex: totales[i] ? "0" : null });
    let base = 0;
    for (const [k, , clase] of TIPOS) {
      const n = val(k, i);
      if (!n) continue;
      grupo.append(el("svg:rect", { x: (x(i) + (banda - w) / 2).toFixed(1), y: y(base + n).toFixed(1), width: w.toFixed(1),
        height: Math.max(0.5, y(base) - y(base + n)).toFixed(1), class: ["seg-barra", clase] }));
      base += n;
    }
    const lineas = TIPOS.filter(([k]) => val(k, i)).map(([k, n]) => `${n}: ${numero(val(k, i))}`);
    grupo.setAttribute("aria-label", `${etiquetaTramo(t, g, true)}: ${totales[i] ? lineas.join(", ") : "ningún proyecto"}`);
    conectar(grupo, { contenido: () => [el("strong", {}, etiquetaTramo(t, g, true)),
      totales[i] ? lineas.map((l) => el("p", { class: "tooltip__linea" }, l)) : el("p", { class: "tooltip__linea" }, "Ningún proyecto")] });
    svg.append(grupo);
  });
  return svg;
}

function seccionTiempo(ctx) {
  const { per, e, cambiar, ancho, part } = ctx;
  let g = e.pgran;
  if (!per.series[g]) g = "mes";
  const s = per.series[g];
  return el("section", { class: "tarjeta", "aria-labelledby": "t-ptiempo" },
    el("div", { class: "tarjeta__cabecera" },
      el("div", {}, el("h2", { id: "t-ptiempo" }, "Proyectos en el tiempo"),
        el("p", { class: "tarjeta__descripcion" }, `Por fecha de ingreso${part ? ", incluidos los de alcance particular" : ", solo alcance general"}.`)),
      el("div", { class: "tarjeta__acciones" },
        segmentado("Agrupar por", [["semana", "Semana", !per.series.semana], ["mes", "Mes"], ["anio", "Año"]], g, (v) => cambiar({ pgran: v })))),
    el("div", { class: "tarjeta__cuerpo" },
      el("ul", { class: "leyenda leyenda-votos" }, TIPOS.map(([, n, clase]) => el("li", {}, el("span", { class: ["punto", clase], "aria-hidden": "true" }), n))),
      el("div", { class: "grafico" }, graficoTiempo(s, g, ancho, part))));
}

function seccionEmbudoCamara(ctx) {
  const { r, nombreCamara, P } = ctx;
  const leyes = r.embudo.etapas.presentado;
  const med = r.mediana_camara;
  const cuerpo = !leyes
    ? el("p", { class: "vacio" }, "No presentó proyectos de ley en este período.")
    : el("ul", { class: "embudo-camara" }, ETAPAS.slice(1).map(([k, nombre]) => {
      const suyo = r.pct_etapas[k];
      const m = med[k];
      return el("li", { class: "embudo-camara__fila" },
        el("span", { class: "embudo-camara__nombre" }, nombre),
        el("span", { class: "embudo-camara__pista", "aria-hidden": "true" },
          el("span", { class: "embudo-camara__barra t-ley", vars: { "--w": `${suyo || 0}%` } }),
          m !== null ? el("span", { class: "embudo-camara__mediana", vars: { "--x": `${m}%` } }) : null),
        el("span", { class: "embudo-camara__dato" }, el("strong", {}, pct(suyo)), el("span", { class: "nota" }, ` · mediana ${pct(m)}`)));
    }));
  return el("section", { class: "tarjeta", "aria-labelledby": "t-pembudo" },
    el("div", { class: "tarjeta__cabecera" },
      el("div", {}, el("h2", { id: "t-pembudo" }, "Sus proyectos de ley frente a la cámara"),
        el("p", { class: "tarjeta__descripcion" }, `Porcentaje de sus ${numero(leyes)} proyectos de ley que llegó a cada etapa. La línea marca la mediana de la ${nombreCamara} (${numero(med.legisladores)} legisladores con al menos ${P.criterios.minimo_leyes_mediana} proyectos de ley en el período).`))),
    el("div", { class: "tarjeta__cuerpo" },
      leyes ? el("ul", { class: "leyenda leyenda-votos" },
        el("li", {}, el("span", { class: "punto t-ley", "aria-hidden": "true" }), "Sus proyectos"),
        el("li", {}, el("span", { class: "leyenda-linea leyenda-linea--punteada", "aria-hidden": "true" }), "Mediana de la cámara")) : null,
      cuerpo,
      leyes && leyes < P.criterios.minimo_leyes_mediana ? el("p", { class: "nota" }, `Con ${numero(leyes)} proyectos de ley, cada uno mueve mucho el porcentaje: comparalo con cuidado.`) : null));
}

function seccionFirma(ctx) {
  const { r, d } = ctx;
  const fc = r.firma_con;
  const total = r.presentados;
  if (!fc.legisladores.length) {
    return el("section", { class: "tarjeta", "aria-labelledby": "t-pfirma" },
      el("div", { class: "tarjeta__cabecera" }, el("h2", { id: "t-pfirma" }, "Con quién firma")),
      el("div", { class: "tarjeta__cuerpo" }, el("p", { class: "vacio" }, "Todos sus proyectos del período los firmó solo.")));
  }
  return el("section", { class: "tarjeta", "aria-labelledby": "t-pfirma" },
    el("div", { class: "tarjeta__cabecera" },
      el("div", {}, el("h2", { id: "t-pfirma" }, "Con quién firma"),
        el("p", { class: "tarjeta__descripcion" }, `De sus ${numero(total)} proyectos del período, cuántos firmó junto con al menos un legislador de cada partido, y con quiénes firmó más veces.`))),
    el("div", { class: "tarjeta__cuerpo dos-columnas" },
      el("div", {}, el("h3", {}, "Por partido"),
        el("ul", { class: "bloques-sim" }, fc.partidos.map((b) => el("li", { class: "bloques-sim__fila" },
          el("span", { class: "bloques-sim__nombre" }, chipPartido(b.partido), " ", partidoNombre(b.partido).replace(/ \(.*\)$/, "")),
          el("span", { class: "medidor bloques-sim__barra", "aria-hidden": "true" }, el("span", { class: partidoClase(b.partido), vars: { "--w": `${(100 * b.proyectos) / total}%` } })),
          el("span", { class: "bloques-sim__dato" }, el("strong", {}, numero(b.proyectos)), el("span", { class: "nota" }, ` de ${numero(total)}`)))))),
      el("div", {}, el("h3", {}, `Los ${numero(fc.legisladores.length)} con quienes más firmó`),
        el("ol", { class: "top-firma" }, fc.legisladores.map((x) => {
          const o = (x.camara === d.clave && d.porId.get(x.id)) || { id: x.id, nombre: x.nombre, partido: x.partido };
          return el("li", { class: "top-firma__fila" }, avatar(o),
            el("a", { href: enlaceLegislador(o, x.camara || d.clave) }, x.nombre),
            chipPartido(x.partido),
            el("span", { class: "top-firma__dato" }, el("strong", {}, numero(x.proyectos)), el("span", { class: "nota" }, x.proyectos === 1 ? " proyecto" : " proyectos")));
        })))));
}

// ---------- Datos abiertos ----------
function seccionDatos(d, l, P) {
  const base = `datos/congreso/${d.clave}/legisladores/${l.id}/`;
  const archivo = (nombre, desc) => el("li", {}, el("a", { class: "boton", href: base + nombre, download: `${l.id}-${nombre}` }, nombre), " ", el("span", { class: "nota" }, desc));
  return [
    el("section", { class: "tarjeta", "aria-labelledby": "t-pdescargas" },
      el("div", { class: "tarjeta__cabecera" }, el("div", {}, el("h2", { id: "t-pdescargas" }, "Descargas"),
        el("p", { class: "tarjeta__descripcion" }, "Archivos generados por el pipeline del proyecto, iguales para todos: se pueden enlazar directamente."))),
      el("div", { class: "tarjeta__cuerpo" }, el("ul", { class: "descargas" },
        archivo("proyectos.csv", "Una fila por proyecto que firmó (todo el mandato), con su alcance, estado y votación nominal."),
        archivo("proyectos.json", "Lo que muestra esta pestaña: resumen, embudo, series y firmas por período, y la lista.")))),
    el("section", { class: "tarjeta", "aria-labelledby": "t-pdicc" },
      el("div", { class: "tarjeta__cabecera" }, el("h2", { id: "t-pdicc" }, "Columnas de proyectos.csv")),
      el("div", { class: "tarjeta__cuerpo" }, el("dl", { class: "definiciones" },
        Object.entries(P.diccionario?.["proyectos.csv"] || {}).map(([k, v]) => [el("dt", {}, el("code", {}, k)), el("dd", {}, v)])))),
    el("section", { class: "tarjeta", "aria-labelledby": "t-plic" },
      el("div", { class: "tarjeta__cabecera" }, el("h2", { id: "t-plic" }, "Licencia")),
      el("div", { class: "tarjeta__cuerpo" }, el("p", {}, P.licencia))),
  ];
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
    if (sub === "analisis") {
      const ancho = Math.max(280, Math.floor(c.analisis.getBoundingClientRect().width || 600) - 48);
      c.analisis.replaceChildren(seccionTiempo({ ...ctxBase, ancho }), seccionEmbudoCamara(ctxBase), seccionFirma(ctxBase));
    }
    if (sub === "datos" && !c.datos.childElementCount) c.datos.replaceChildren(...seccionDatos(d, l, P));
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
