"""Informe en PDF (diapositivas 16:9) de la presencia en votaciones nominales de las dos cámaras.

No forma parte del sitio. Los números salen de las mismas funciones que la página Asistencia
(exportar_sitio.exportar_asistencia) aplicadas a los datos publicados en site/datos/congreso/; para un período más
corto que el mandato se le pasan las votaciones y las cadenas de votos recortadas a ese período. Antes de generar el
PDF se verifica que el cálculo del mandato sea idéntico a asistencia.json y a los conteos de cada perfil.

    .venv/bin/python pipeline/informes/asistencia_pdf.py            # -> salidas/informes/asistencia_AAAA-MM-DD.pdf
    .venv/bin/python pipeline/informes/asistencia_pdf.py --png      # además, una PNG por página (para revisarlas)

Necesita Playwright y Chrome (requirements-dev.txt), como tools/capturas.py.
"""
import argparse
import html
import json
import re
import statistics
import subprocess
import sys
from datetime import date
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402
from exportar_sitio import exportar_asistencia, leer, serializar  # noqa: E402

# ---------------------------------------------------------------- configuración
# (clave, nombre, desde, hasta): fechas ISO; None = desde la primera / hasta la última votación de cada cámara
PERIODOS = [
    ("A", "Todo el mandato 2023–2028", None, None),
    ("B", "Año 2026", "2026-01-01", None),
]
CAMARAS = [("senado", "S"), ("diputados", "D")]
TOP = 5               # puestos de más y menos presencia (con todos los empatados en el último)
SALA_VACIA = 5        # votaciones con más ausentes
FILAS_ANEXO = 14      # filas por diapositiva en el anexo
URL_SITIO = "https://congresopy.vercel.app"

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
DATOS = SITE / "datos" / "congreso"
SALIDA = RAIZ / "salidas" / "informes"

CAM = {
    "senado": {"nombre": "Senado", "largo": "Cámara de Senadores", "en": "el Senado", "miembros": "senadores", "miembro": "senador"},
    "diputados": {"nombre": "Diputados", "largo": "Cámara de Diputados", "en": "Diputados", "miembros": "diputados", "miembro": "diputado"},
}
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
MESES_LARGOS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
                "noviembre", "diciembre"]


# ---------------------------------------------------------------- catálogos del sitio (no se duplican)
def catalogo_partidos():
    """Sigla -> (nombre, clase de color), leído de formato.js."""
    js = (SITE / "assets/js/congreso/lib/formato.js").read_text(encoding="utf-8")
    bloque = re.search(r"const PARTIDOS = \{(.*?)\n\};", js, re.S).group(1)
    return {m[0]: (m[1], m[2]) for m in re.findall(r'(\w+): \["([^"]+)", "([^"]+)"\]', bloque)}


def catalogo_resultados():
    """Resultado de SILpy -> (etiqueta, tono), leído de componentes.js."""
    js = (SITE / "assets/js/congreso/lib/componentes.js").read_text(encoding="utf-8")
    bloque = re.search(r"const RESULTADOS = \{(.*?)\n\};", js, re.S).group(1)
    return {m[0]: (m[1], m[2]) for m in re.findall(r'"([^"]+)": \["([^"]+)", "(\w+)"\]', bloque)}


PARTIDOS = catalogo_partidos()
RESULTADOS = catalogo_resultados()


# ---------------------------------------------------------------- formato
def num(n):
    return f"{n:,}".replace(",", ".")


def pct(x, dec=1):
    return f"{float(x) * 100:.{dec}f}".replace(".", ",") + " %"


def cant(a, b):
    return f"{num(a)} de {num(b)} · {pct(Fraction(a, b) if b else 0)}"


def fecha(iso):
    a, m, d = iso.split("-")
    return f"{d}/{m}/{a}"


def esc(x):
    return html.escape(str(x), quote=True)


def clase_partido(p):
    return PARTIDOS.get(p, ("", "p-otro"))[1]


def nombre_partido(p):
    return PARTIDOS[p][0] if p in PARTIDOS else (f"{p} (sigla en SILpy)" if p else "Sin partido")


# ---------------------------------------------------------------- datos
def cargar(carpeta, cam):
    """Los mismos insumos que exportar_asistencia recibe en exportar_sitio, reconstruidos desde lo publicado."""
    votaciones = json.loads((DATOS / carpeta / "votaciones.json").read_text(encoding="utf-8"))
    votos = json.loads((DATOS / carpeta / "votos.json").read_text(encoding="utf-8"))
    assert votos["orden"] == [v["id"] for v in votaciones], "votos.json y votaciones.json no están en el mismo orden"
    cadenas = votos["legisladores"]
    L = {str(int(r["id_legislador"])): r for r in leer(config.silver_dir(cam) / "legisladores.csv")}
    publicados = {str(l["id"]): l for l in json.loads((DATOS / carpeta / "legisladores.json").read_text(encoding="utf-8"))}
    return votaciones, cadenas, L, publicados


def recortar(votaciones, cadenas, desde, hasta):
    idx = [k for k, v in enumerate(votaciones) if (not desde or v["fecha"] >= desde) and (not hasta or v["fecha"] <= hasta)]
    return [votaciones[k] for k in idx], {lid: "".join(c[k] for k in idx) for lid, c in cadenas.items()}


def verificar(carpeta, votaciones, cadenas, L, publicados):
    """El cálculo del mandato tiene que dar exactamente lo publicado en asistencia.json, legisladores.json y en
    el analisis.json de cada perfil. Devuelve la lista de diferencias (vacía si todo coincide)."""
    errores = []
    calculado = json.loads(serializar(exportar_asistencia(votaciones, cadenas, L)))
    publicado = json.loads((DATOS / carpeta / "asistencia.json").read_text(encoding="utf-8"))
    if calculado != publicado:
        for k in publicado:
            if calculado.get(k) != publicado[k]:
                errores.append(f"{carpeta}/asistencia.json: «{k}» no coincide")
    X = "X"
    for lid, cad in cadenas.items():
        l = publicados.get(lid)
        posibles = sum(c != "-" for c in cad)
        ausente = cad.count(X)
        if l is None:
            errores.append(f"{carpeta}: {lid} no está en legisladores.json")
            continue
        if l["votaciones"] != posibles or l["conteo"]["ausente"] != ausente:
            errores.append(f"{carpeta}/legisladores.json: {lid} {l['votaciones']}/{l['conteo']['ausente']} != {posibles}/{ausente}")
        perfil = DATOS / carpeta / "legisladores" / lid / "analisis.json"
        if perfil.exists():
            c = json.loads(perfil.read_text(encoding="utf-8"))["por_periodo"]["mandato"]["conteo"]
            if c["posibles"] != posibles or c["X"] != ausente or c.get("V", 0) != cad.count("V"):
                errores.append(f"{carpeta}/legisladores/{lid}/analisis.json: conteo distinto")
    return errores


def calcular(votaciones, cadenas, L, publicados, desde, hasta):
    vs, cads = recortar(votaciones, cadenas, desde, hasta)
    a = exportar_asistencia(vs, cads, L)
    minimo = a["criterios"]["minimo_posibles"]
    filas = []   # todos los que estuvieron en el cargo en el período
    for r in a["legisladores"] + a["sin_datos"]:
        lid = str(r["id"])
        cad = cads[lid]
        l = publicados[lid]
        filas.append({"id": r["id"], "nombre": l["nombre"], "nombre_corto": l["nombre_corto"], "partido": l["partido"],
                      "foto": l.get("foto"), "en_ejercicio": (L.get(lid, {}).get("estado") == "activos"),
                      "posibles": r["posibles"], "presentes": r["presentes"], "ausentes": cad.count("X"),
                      "no_vota": cad.count("V"), "ranking": r["posibles"] >= minimo,
                      "presencia": Fraction(r["presentes"], r["posibles"]) if r["posibles"] else None})
    for f in filas:
        assert f["presentes"] + f["ausentes"] == f["posibles"]
    filas = [f for f in filas if f["posibles"]]
    rank = [f for f in filas if f["ranking"]]
    pres = [f["presencia"] for f in rank]
    votos = sum(f["posibles"] for f in filas)
    ausencias = sum(f["ausentes"] for f in filas)
    assert votos == sum(v["totales"]["total"] for v in vs), "votos individuales != suma de totales"
    assert ausencias == sum(v["totales"].get("ausente", 0) for v in vs), "ausencias != suma de totales"
    assert a["indicadores"]["bajo_50"] == sum(p < Fraction(1, 2) for p in pres)

    def puestos(orden):
        xs = sorted(rank, key=orden)
        if len(xs) <= TOP:
            return xs
        corte = xs[TOP - 1]["presencia"]
        return [f for k, f in enumerate(xs) if k < TOP or f["presencia"] == corte]

    partidos = []
    por_id = {f["id"]: f for f in rank}
    for g in a["partidos"]:
        xs = [por_id[i] for i in g["ids"]]
        partidos.append({"partido": g["partido"], "otros": g.get("otros"), "n": g["n"], "mediana": g["mediana"],
                         "min": min(f["presencia"] for f in xs), "max": max(f["presencia"] for f in xs),
                         "ausentes": sum(f["ausentes"] for f in xs), "posibles": sum(f["posibles"] for f in xs)})
    por_id_v = {v["id"]: v for v in vs}
    sala = [dict(por_id_v[x["id"]], ausentes=x["ausentes"], total=x["total"]) for x in a["sala_vacia"]["votaciones"][:SALA_VACIA]]
    return {
        "desde": a["periodo"]["desde"], "hasta": a["periodo"]["hasta"], "votaciones": a["periodo"]["votaciones"],
        "minimo": minimo, "votos": votos, "ausencias": ausencias, "mediana": a["indicadores"]["mediana"],
        "n_rank": len(rank), "bajo_50": a["indicadores"]["bajo_50"], "bajo_75": sum(p < Fraction(3, 4) for p in pres),
        "menor": puestos(lambda f: (f["presencia"], -f["posibles"], f["id"])),
        "mayor": puestos(lambda f: (-f["presencia"], -f["posibles"], f["id"])),
        "min": min(pres), "max": max(pres), "partidos": partidos, "mensual": a["mensual"]["camara"], "sala": sala,
        "anexo": sorted([f for f in filas if f["en_ejercicio"]], key=lambda f: (f["presencia"], -f["posibles"], f["nombre"])),
    }


# ---------------------------------------------------------------- piezas
def avatar(f, lado=44):
    ini = "".join(p[0] for p in f["nombre_corto"].split()[:2]).upper()
    img = f'<img class="avatar__foto" src="{esc((DATOS / f["foto"]).as_uri())}" alt="">' if f.get("foto") else ""
    return (f'<span class="avatar {clase_partido(f["partido"])}{" avatar--foto" if img else ""}" '
            f'style="width:{lado}px;height:{lado}px">{esc(ini)}{img}</span>')


def chip_partido(p):
    return f'<span class="chip chip-partido {clase_partido(p)}">{esc(p or "s/p")}</span>'


def chip_resultado(r):
    etiqueta, tono = RESULTADOS.get(r, (r.capitalize() if r else "Sin resultado publicado", "neutro"))
    return f'<span class="chip chip-resultado tono-{tono}">{esc(etiqueta)}</span>'


def nombre_mes(m, largo=False):
    a, mm = m.split("-")
    return f"{(MESES_LARGOS if largo else MESES)[int(mm) - 1]} {a if largo else a[2:]}"


def grafico_mensual(meses):
    """Dos franjas con los mismos meses: arriba la presencia de la cámara (línea, 0–100 %), abajo las votaciones
    nominales de cada mes (barras con su número)."""
    W, izq, der = 1160, 56, 20
    arr, alto_p, sep, alto_v, aba = 24, 250, 34, 90, 30
    H = arr + alto_p + sep + alto_v + aba
    ancho = W - izq - der
    n = len(meses)
    paso = ancho / n
    vmax = max(m["votaciones"] for m in meses) or 1
    y_p = lambda p: arr + alto_p * (1 - p)
    base_v = arr + alto_p + sep + alto_v
    partes = []
    for t in (0, 0.25, 0.5, 0.75, 1):
        y = y_p(t)
        partes.append(f'<line x1="{izq}" x2="{W - der}" y1="{y:.1f}" y2="{y:.1f}" class="g-reja"/>'
                      f'<text x="{izq - 8}" y="{y + 5:.1f}" class="g-eje" text-anchor="end">{int(t * 100)} %</text>')
    partes.append(f'<text x="{izq - 8}" y="{base_v - alto_v + 4}" class="g-eje" text-anchor="end">vot.</text>'
                  f'<line x1="{izq}" x2="{W - der}" y1="{base_v}" y2="{base_v}" class="g-reja"/>')
    etiq_cada = 1 if n <= 14 else 3
    for i, m in enumerate(meses):
        x = izq + i * paso
        h = (alto_v - 18) * m["votaciones"] / vmax
        partes.append(f'<rect x="{x + paso * 0.15:.1f}" y="{base_v - h:.1f}" width="{paso * 0.7:.1f}" height="{h:.1f}" class="g-barra"/>')
        if m["votaciones"]:
            partes.append(f'<text x="{x + paso / 2:.1f}" y="{base_v - h - 4:.1f}" class="g-n" text-anchor="middle">{m["votaciones"]}</text>')
        if i % etiq_cada == 0:
            partes.append(f'<text x="{x + paso / 2:.1f}" y="{base_v + 22}" class="g-eje" text-anchor="middle">{nombre_mes(m["mes"])}</text>')
    con = [(izq + i * paso + paso / 2, m) for i, m in enumerate(meses) if m["presencia"] is not None]
    partes.append('<polyline class="g-linea" points="' + " ".join(f"{x:.1f},{y_p(m['presencia']):.1f}" for x, m in con) + '"/>')
    partes += [f'<circle cx="{x:.1f}" cy="{y_p(m["presencia"]):.1f}" r="{3.5 if n > 14 else 5}" class="g-punto"/>' for x, m in con]
    if n <= 14:
        partes += [f'<text x="{x:.1f}" y="{y_p(m["presencia"]) - 12:.1f}" class="g-valor" text-anchor="middle">{pct(m["presencia"], 0)}</text>'
                   for x, m in con]
    return f'<svg viewBox="0 0 {W} {H}" width="{W}" height="{H}" class="grafico" role="img">{"".join(partes)}</svg>'


def barra_rango(g):
    """Rango mín.–máx. y mediana de un partido en una escala de 0 a 100 %."""
    W, H = 300, 26
    x = lambda p: 6 + (W - 12) * float(p)
    c = clase_partido(g["partido"]) if g["partido"] else "p-otro"
    return (f'<svg viewBox="0 0 {W} {H}" width="{W}" height="{H}" class="rango {c}">'
            f'<line x1="{x(0)}" x2="{x(1)}" y1="13" y2="13" class="rango__pista"/>'
            + "".join(f'<line x1="{x(t)}" x2="{x(t)}" y1="7" y2="19" class="rango__marca"/>' for t in (0, 0.5, 1))
            + f'<line x1="{x(g["min"]):.1f}" x2="{x(g["max"]):.1f}" y1="13" y2="13" class="rango__linea"/>'
            f'<circle cx="{x(g["mediana"]):.1f}" cy="13" r="7" class="rango__mediana"/></svg>')


# ---------------------------------------------------------------- diapositivas
class Informe:
    def __init__(self, datos_al):
        self.slides = []
        self.datos_al = datos_al

    def agregar(self, cuerpo, titulo=None, eyebrow=None, clase="", pie=None):
        self.slides.append((cuerpo, titulo, eyebrow, clase, pie))

    def html(self):
        css = (SITE / "assets/css/congreso.css").as_uri()
        total = len(self.slides)
        hojas = []
        for k, (cuerpo, titulo, eyebrow, clase, pie) in enumerate(self.slides, 1):
            cab = (f'<p class="s-eyebrow">{esc(eyebrow)}</p>' if eyebrow else "") + (f'<h1 class="s-titulo">{esc(titulo)}</h1>' if titulo else "")
            hojas.append(f'<section class="slide {clase}"><header>{cab}</header><div class="s-cuerpo">{cuerpo}</div>'
                         f'<footer class="s-pie"><span>Hesakã · Presencia en votaciones nominales</span>'
                         f'<span>Fuente: SILpy · datos al {esc(pie or self.datos_al)} · {k}/{total}</span></footer></section>')
        return f"""<!doctype html><html lang="es" data-theme="light"><head><meta charset="utf-8">
<title>Presencia en votaciones nominales</title><link rel="stylesheet" href="{css}"><style>{CSS}</style></head>
<body>{''.join(hojas)}</body></html>"""


CSS = """
@page { size: 1280px 720px; margin: 0; }
html, body { margin: 0; padding: 0; background: #fff; }
body { font-family: var(--fuente); color: var(--texto); font-size: 16px; line-height: 1.35; }
.slide { width: 1280px; height: 720px; box-sizing: border-box; padding: 44px 60px 0; position: relative; overflow: hidden;
  background: #fff; break-after: page; display: flex; flex-direction: column; }
.slide:last-child { break-after: auto; }
.s-eyebrow { margin: 0 0 8px; font-size: 14px; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; color: var(--acento); }
.s-titulo { margin: 0 0 22px; font-size: 32px; line-height: 1.15; font-weight: 750; letter-spacing: -.01em; max-width: 1120px; }
.s-cuerpo { flex: 1; min-height: 0; }
.s-pie { position: absolute; left: 60px; right: 60px; bottom: 20px; display: flex; justify-content: space-between;
  font-size: 13.5px; color: var(--texto-tenue); border-top: 1px solid var(--borde); padding-top: 8px; }
.nota { font-size: 14px; color: var(--texto-suave); margin: 10px 0 0; }

/* portada y cierre */
.portada { background: var(--tinta); color: var(--sobre-tinta); justify-content: center; padding: 0 90px 60px; }
.portada .s-pie { color: var(--sobre-tinta-suave); border-color: rgb(255 255 255 / .15); }
.portada .s-cuerpo { flex: 0; }
.portada h2 { font-family: var(--fuente-serif); font-size: 50px; line-height: 1.05; margin: 0 0 20px; font-weight: 600; color: #fff; }
.portada .eyebrow-tinta { color: var(--eyebrow-tinta); font-weight: 700; letter-spacing: .1em; text-transform: uppercase; font-size: 16px; margin: 0 0 18px; }
.portada .periodos { font-size: 18px; margin: 0 0 6px; color: var(--sobre-tinta); }
.portada .meta { font-size: 16px; color: var(--sobre-tinta-suave); margin: 14px 0 0; }
.portada .marca { font-size: 26px; font-weight: 750; margin: 26px 0 0; color: #fff; }
.portada .url { font-size: 17px; font-weight: 500; color: var(--eyebrow-tinta); margin-left: 14px; }
.texto-lista { font-size: 21px; line-height: 1.45; margin: 0; padding-left: 26px; max-width: 1080px; }
.texto-lista li { margin: 0 0 12px; }
.texto-lista strong { color: var(--acento-fuerte); }

/* resumen */
.tiles { display: grid; grid-template-columns: repeat(3, 1fr); gap: 18px; }
.tile { border: 1px solid var(--borde); border-radius: var(--radio-grande); padding: 18px 22px; background: var(--superficie); }
.tile__et { font-size: 14px; font-weight: 700; text-transform: uppercase; letter-spacing: .06em; color: var(--texto-suave); margin: 0; }
.tile__v { font-size: 46px; font-weight: 750; line-height: 1.1; margin: 8px 0 4px; color: var(--acento-fuerte); font-variant-numeric: tabular-nums; }
.tile__n { font-size: 16px; color: var(--texto-suave); margin: 0; }

/* top */
.dos { display: grid; grid-template-columns: 1fr 1fr; gap: 40px; }
.dos h2 { font-size: 15px; text-transform: uppercase; letter-spacing: .07em; color: var(--texto-suave); margin: 0 0 6px;
  padding-bottom: 6px; border-bottom: 2px solid var(--borde-fuerte); }
.persona { display: grid; grid-template-columns: 28px auto 1fr auto; gap: 12px; align-items: center; padding: 7px 0; border-bottom: 1px solid var(--borde); }
.persona__puesto { font-size: 15px; color: var(--texto-suave); font-weight: 600; }
.persona__nombre { font-size: 17px; font-weight: 650; margin: 0; line-height: 1.2; }
.persona__det { font-size: 14px; color: var(--texto-suave); margin: 3px 0 0; display: flex; gap: 8px; align-items: center; }
.persona__pct { font-size: 26px; font-weight: 750; font-variant-numeric: tabular-nums; text-align: right; }
.persona__pct small { display: block; font-size: 12.5px; font-weight: 500; color: var(--texto-tenue); }
.compacta .persona { padding: 4px 0; }
.compacta .persona__nombre { font-size: 15.5px; }
.compacta .persona__pct { font-size: 21px; }

/* tablas */
table.t { width: 100%; border-collapse: collapse; font-size: 15px; font-variant-numeric: tabular-nums; }
table.t th { text-align: left; font-size: 13.5px; text-transform: uppercase; letter-spacing: .05em; color: var(--texto-suave);
  border-bottom: 2px solid var(--borde-fuerte); padding: 6px 8px; font-weight: 700; }
table.t td { border-bottom: 1px solid var(--borde); padding: 6px 8px; vertical-align: middle; }
table.t .num { text-align: right; white-space: nowrap; }
table.t th.num { text-align: right; }
table.t.anexo td { padding: 3.5px 8px; }
.tit-vot { font-size: 14px; color: var(--texto-suave); line-height: 1.3; }
.exp { font-weight: 650; white-space: nowrap; }
.chip { font-size: 13px; }
.rango__pista { stroke: var(--superficie-2); stroke-width: 10; stroke-linecap: round; }
.rango__marca { stroke: var(--borde-fuerte); stroke-width: 1; }
.rango__linea { stroke: var(--c); stroke-width: 5; stroke-linecap: round; opacity: .55; }
.rango__mediana { fill: var(--c); stroke: #fff; stroke-width: 2; }
.p-cn .rango__mediana, .p-ppc .rango__mediana, .p-ind .rango__mediana { stroke: var(--texto-suave); }

/* gráfico mensual */
.grafico { display: block; }
.g-reja { stroke: var(--borde); stroke-width: 1; }
.g-eje { font-size: 13.5px; fill: var(--texto-suave); }
.g-n { font-size: 12px; fill: var(--texto-tenue); }
.g-barra { fill: var(--t-res); }
.g-linea { fill: none; stroke: var(--acento); stroke-width: 3; stroke-linejoin: round; }
.g-punto { fill: var(--acento); stroke: #fff; stroke-width: 1.5; }
.g-valor { font-size: 13px; font-weight: 700; fill: var(--acento-fuerte); }
.leyenda { display: flex; gap: 22px; font-size: 14px; color: var(--texto-suave); margin: 0 0 6px; }
.leyenda i { display: inline-block; width: 14px; height: 14px; border-radius: 3px; vertical-align: -2px; margin-right: 6px; }
.leyenda .l-linea { background: var(--acento); height: 4px; vertical-align: 3px; }
.leyenda .l-barra { background: var(--t-res); }
"""


def eyebrow(cam, per, r):
    return f"{CAM[cam]['nombre']} · {per[1]} · {fecha(r['desde'])} al {fecha(r['hasta'])} · {num(r['votaciones'])} votaciones"


def en_periodo(per):
    return "En todo el mandato" if per[0] == "A" else f"En {per[1].replace('Año ', '')}"


def slide_resumen(inf, cam, per, r, pie):
    c = CAM[cam]
    tiles = [
        ("Votaciones nominales", num(r["votaciones"]), f"del {fecha(r['desde'])} al {fecha(r['hasta'])}"),
        ("Votos individuales registrados", num(r["votos"]), "una fila por legislador en el cargo y votación"),
        ("Ausencias", pct(Fraction(r["ausencias"], r["votos"])), f"{num(r['ausencias'])} de {num(r['votos'])} votos individuales"),
        ("Presencia mediana", pct(r["mediana"]), f"entre los {num(r['n_rank'])} {c['miembros']} con al menos {r['minimo']} votaciones posibles"),
        ("Bajo el 50 % de presencia", num(r["bajo_50"]), f"{cant(r['bajo_50'], r['n_rank'])} de esos {c['miembros']}"),
        ("Bajo el 75 % de presencia", num(r["bajo_75"]), f"{cant(r['bajo_75'], r['n_rank'])} de esos {c['miembros']}"),
    ]
    cuerpo = '<div class="tiles">' + "".join(
        f'<div class="tile"><p class="tile__et">{esc(a)}</p><p class="tile__v">{esc(b)}</p><p class="tile__n">{esc(n)}</p></div>'
        for a, b, n in tiles) + "</div>"
    if cam == "diputados":
        cuerpo += '<p class="nota">En Diputados, «ausente» reúne dos casos que SILpy no distingue: quien no estaba en la sala y quien estaba y no votó.</p>'
    inf.agregar(cuerpo, f"{en_periodo(per)}, la presencia mediana en {c['en']} fue {pct(r['mediana'], 0)}", eyebrow(cam, per, r), pie=pie)


def fila_persona(f, k):
    salio = "" if f["en_ejercicio"] else ' <span class="nota">(ya no está en el cargo)</span>'
    return (f'<div class="persona"><span class="persona__puesto">{k}.º</span>{avatar(f)}'
            f'<div><p class="persona__nombre">{esc(f["nombre"])}{salio}</p>'
            f'<p class="persona__det">{chip_partido(f["partido"])} ausente en {esc(cant(f["ausentes"], f["posibles"]))}</p></div>'
            f'<span class="persona__pct">{pct(f["presencia"])}<small>presencia</small></span></div>')


def puestos(xs, clave):
    """Puesto con empates (1, 2, 2, 4…)."""
    out, previo = [], None
    for i, f in enumerate(xs, 1):
        if previo is None or clave(f) != clave(previo):
            k = i
        out.append(k)
        previo = f
    return out


def slide_top(inf, cam, per, r, pie):
    c = CAM[cam]
    col = []
    for titulo, xs in ((f"Menos presencia", r["menor"]), (f"Más presencia", r["mayor"])):
        ks = puestos(xs, lambda f: f["presencia"])
        col.append(f"<div><h2>{titulo}</h2>" + "".join(fila_persona(f, k) for f, k in zip(xs, ks)) + "</div>")
    largo = max(len(r["menor"]), len(r["mayor"]))
    nota = (f'<p class="nota">Entre los {num(r["n_rank"])} {c["miembros"]} con al menos {r["minimo"]} votaciones posibles en el período. '
            f'Empates en el {TOP}.º puesto: entran todos.</p>')
    inf.agregar(f'<div class="dos{" compacta" if largo > 6 else ""}">{"".join(col)}</div>{nota}',
                f"{en_periodo(per)}, la presencia individual en {c['en']} fue de {pct(r['min'], 0)} a {pct(r['max'], 0)}",
                eyebrow(cam, per, r), pie=pie)


def slide_partidos(inf, cam, per, r, pie):
    filas = []
    for g in r["partidos"]:
        if g["partido"]:
            nombre = f'{chip_partido(g["partido"])} {esc(nombre_partido(g["partido"]))}'
        else:
            nombre = f'Otros <span class="nota">({esc(", ".join(g["otros"]))}, un integrante cada uno)</span>'
        filas.append(f'<tr><td>{nombre}</td><td class="num">{g["n"]}</td><td class="num">{esc(cant(g["ausentes"], g["posibles"]))}</td>'
                     f'<td class="num"><strong>{pct(g["mediana"])}</strong></td><td class="num">{pct(g["min"], 0)}–{pct(g["max"], 0)}</td>'
                     f'<td>{barra_rango(g)}</td></tr>')
    con_nombre = [g for g in r["partidos"] if g["partido"]]
    alto, bajo = max(con_nombre, key=lambda g: g["mediana"]), min(con_nombre, key=lambda g: g["mediana"])
    cuerpo = ('<table class="t"><thead><tr><th>Partido</th><th class="num">Integrantes</th><th class="num">Ausencias</th>'
              '<th class="num">Mediana</th><th class="num">Rango</th><th>Rango y mediana (0 a 100 %)</th></tr></thead><tbody>'
              + "".join(filas) + "</tbody></table>"
              f'<p class="nota">Partido actual según la nómina de SILpy. Solo {CAM[cam]["miembros"]} con al menos {r["minimo"]} votaciones '
              'posibles. Ausencias: sobre los votos individuales de los integrantes en el período.</p>')
    inf.agregar(cuerpo, f"Por partido, la presencia mediana va de {pct(bajo['mediana'], 0)} ({bajo['partido']}) a "
                f"{pct(alto['mediana'], 0)} ({alto['partido']})", eyebrow(cam, per, r), pie=pie)


def slide_mensual(inf, cam, per, r, pie):
    ms = [m for m in r["mensual"] if m["presencia"] is not None]
    lo, hi = min(ms, key=lambda m: m["presencia"]), max(ms, key=lambda m: m["presencia"])
    cuerpo = ('<p class="leyenda"><span><i class="l-linea"></i>Presencia de la cámara en el mes (arriba)</span>'
              '<span><i class="l-barra"></i>Votaciones nominales del mes (abajo, con su número)</span></p>'
              + grafico_mensual(r["mensual"]))
    inf.agregar(cuerpo, f"La presencia mensual fue de {pct(lo['presencia'], 0)} ({nombre_mes(lo['mes'], True)}) a "
                f"{pct(hi['presencia'], 0)} ({nombre_mes(hi['mes'], True)})", eyebrow(cam, per, r), pie=pie)


def slide_sala(inf, cam, per, r, pie):
    filas = []
    for v in r["sala"]:
        tit = v["titulo"] if len(v["titulo"]) <= 120 else v["titulo"][:118].rsplit(" ", 1)[0] + "…"
        filas.append(f'<tr><td class="num">{fecha(v["fecha"])}</td><td><span class="exp">{esc(v["expediente"] or "—")}</span><br>'
                     f'<span class="tit-vot">{esc(tit)}</span></td>'
                     f'<td class="num">{esc(cant(v["total"] - v["ausentes"], v["total"]))}</td>'
                     f'<td class="num">{esc(cant(v["ausentes"], v["total"]))}</td><td>{chip_resultado(v["resultado"])}</td></tr>')
    v0 = r["sala"][0]
    nota = ("En Diputados, «ausente» reúne a quien no estaba en la sala y a quien estaba y no votó: SILpy no los distingue. " if cam == "diputados" else "")
    cuerpo = ('<table class="t"><thead><tr><th class="num">Fecha</th><th>Expediente y título</th><th class="num">Presentes</th>'
              '<th class="num">Ausentes</th><th>Resultado</th></tr></thead><tbody>' + "".join(filas) + "</tbody></table>"
              f'<p class="nota">{nota}Resultado según SILpy; «Sin quórum» cuando SILpy lo registra así para esa votación.</p>')
    inf.agregar(cuerpo, f"En la votación con más ausentes, {v0['ausentes']} de {v0['total']} {CAM[cam]['miembros']} figuraron como ausentes",
                eyebrow(cam, per, r), pie=pie)


def slides_anexo(inf, cam, per, r, pie):
    senado = cam == "senado"
    xs = r["anexo"]
    n = -(-len(xs) // FILAS_ANEXO)   # diapositivas necesarias, con las filas repartidas en partes parejas
    por = -(-len(xs) // n)
    partes = [xs[i:i + por] for i in range(0, len(xs), por)]
    for j, parte in enumerate(partes, 1):
        filas = []
        for f in parte:
            marca = "" if f["ranking"] else " *"
            filas.append(f'<tr><td>{esc(f["nombre"])}{marca}</td><td>{chip_partido(f["partido"])}</td><td class="num">{num(f["posibles"])}</td>'
                         f'<td class="num">{num(f["presentes"])} · {pct(Fraction(f["presentes"], f["posibles"]))}</td>'
                         f'<td class="num">{num(f["ausentes"])} · {pct(Fraction(f["ausentes"], f["posibles"]))}</td>'
                         + (f'<td class="num">{num(f["no_vota"])} · {pct(Fraction(f["no_vota"], f["posibles"]))}</td>' if senado else "")
                         + "</tr>")
        cab = ('<tr><th>Legislador</th><th>Partido</th><th class="num">Posibles</th><th class="num">Presente</th>'
               '<th class="num">Ausente</th>' + ('<th class="num">Presente, no vota</th>' if senado else "") + "</tr>")
        notas = ["Ordenado de menor a mayor presencia. Posibles: votaciones del período en las que estaba en el cargo."]
        if senado:
            notas.append("«Presente, no vota» ya está incluido en «Presente».")
        if any(not f["ranking"] for f in parte):
            notas.append(f"* Menos de {r['minimo']} votaciones posibles: no entra en los rankings ni en la mediana.")
        inf.agregar(f'<table class="t anexo"><thead>{cab}</thead><tbody>{"".join(filas)}</tbody></table><p class="nota">{" ".join(notas)}</p>',
                    f"Anexo: presencia de cada {CAM[cam]['miembro']} en ejercicio ({j} de {len(partes)})", eyebrow(cam, per, r), pie=pie)


# ---------------------------------------------------------------- armado
def armar():
    datos, errores, ultimas = {}, [], {}
    for carpeta, cam in CAMARAS:
        votaciones, cadenas, L, publicados = cargar(carpeta, cam)
        errores += verificar(carpeta, votaciones, cadenas, L, publicados)
        ultimas[carpeta] = max(v["fecha"] for v in votaciones)
        for per in PERIODOS:
            datos[(carpeta, per[0])] = calcular(votaciones, cadenas, L, publicados, per[2], per[3])
    if errores:
        sys.exit("Los números no coinciden con el sitio:\n  " + "\n  ".join(errores))
    print("verificación: el mandato coincide con asistencia.json, legisladores.json y los perfiles de las dos cámaras")

    datos_al = " · ".join(f"{fecha(ultimas[c])} ({CAM[c]['nombre']})" for c, _ in CAMARAS)
    inf = Informe(datos_al)
    periodos_txt = "".join(
        f'<p class="periodos"><strong>{esc(p[1])}</strong>: ' + " · ".join(
            f"{CAM[c]['nombre']} {fecha(datos[(c, p[0])]['desde'])} al {fecha(datos[(c, p[0])]['hasta'])} ({num(datos[(c, p[0])]['votaciones'])} votaciones)"
            for c, _ in CAMARAS) + "</p>" for p in PERIODOS)
    inf.agregar(f'<p class="eyebrow-tinta">Congreso del Paraguay · 2023–2028</p><h2>Presencia en votaciones nominales<br>'
                f'Senado y Diputados</h2>{periodos_txt}<p class="meta">Última votación incluida: {esc(datos_al)} · '
                f'informe generado el {fecha(date.today().isoformat())}</p>'
                f'<p class="marca">Hesakã <span class="url">{URL_SITIO}</span></p>', clase="portada")
    minimo = config.ASISTENCIA_MIN_POSIBLES
    inf.agregar(f"""<ul class="texto-lista">
<li><strong>Presente</strong>: no figurar como «ausente» en una votación nominal en la que la persona estaba en el cargo. Votar Sí, No o
abstenerse cuenta como presente; en el Senado, «no vota» también.</li>
<li><strong>Diferencia entre cámaras</strong>: el Senado separa «ausente» (no estaba en la sala) de «no vota» (estaba y no votó).
Diputados registra a los dos como «ausente»: ahí, «ausente» puede ser cualquiera de los dos casos y SILpy no permite saber cuál.
Por eso no conviene comparar los porcentajes de una cámara con los de la otra.</li>
<li><strong>No es asistencia a sesiones</strong>: solo cuentan las votaciones nominales, con el voto de cada legislador. Las votaciones a
mano alzada no quedan registradas por persona.</li>
<li><strong>Quién entra</strong>: quien preside figura con su voto y se incluye. Los rankings, la mediana y los partidos toman a quienes
tuvieron al menos {minimo} votaciones posibles en el período (el mismo mínimo que el sitio). Las votaciones que SILpy registra
sin quórum cuentan igual que las demás.</li>
<li><strong>Fuente</strong>: SILpy, Sistema de Información Legislativa del Congreso Nacional (CC BY 4.0). Partido: el actual de la nómina.</li>
</ul>""", "Cómo se mide", "Metodología")
    for carpeta, _ in CAMARAS:
        pie = fecha(ultimas[carpeta])
        for per in PERIODOS:
            r = datos[(carpeta, per[0])]
            slide_resumen(inf, carpeta, per, r, pie)
            slide_top(inf, carpeta, per, r, pie)
            slide_partidos(inf, carpeta, per, r, pie)
            slide_mensual(inf, carpeta, per, r, pie)
            slide_sala(inf, carpeta, per, r, pie)
            slides_anexo(inf, carpeta, per, r, pie)
    inf.agregar(f"""<ul class="texto-lista">
<li><strong>Fuente</strong>: votaciones nominales publicadas en SILpy (silpy.congreso.gov.py), CC BY 4.0. Cada votación se descarga y se
verifica que la suma de los votos individuales coincida con los totales publicados.</li>
<li><strong>Método</strong>: presencia = votaciones en las que la persona no figura como «ausente», sobre las votaciones en las que
estaba en el cargo. Mismos cálculos que la página Asistencia del sitio; para el mandato, los números de este informe se verificaron
contra los publicados.</li>
<li><strong>Límites</strong>: en Diputados, «ausente» incluye a quien estaba en la sala y no votó, sin forma de separarlos. Partido y bancada son los de la nómina actual.</li>
<li><strong>Licencia</strong>: datos derivados CC BY-SA 4.0. Código: AGPL-3.0.</li>
<li><strong>Más datos</strong>: {URL_SITIO}/asistencia.html y el perfil de cada legislador.</li>
</ul>""", "Fuente, método y licencia", "Cierre")
    return inf


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--png", action="store_true", help="además, una PNG por página en salidas/informes/png/")
    args = ap.parse_args()
    from playwright.sync_api import sync_playwright

    inf = armar()
    SALIDA.mkdir(parents=True, exist_ok=True)
    base = SALIDA / f"asistencia_{date.today().isoformat()}"
    html_path = base.with_suffix(".html")
    html_path.write_text(inf.html(), encoding="utf-8")
    with sync_playwright() as p:
        nav = p.chromium.launch(channel="chrome")
        pag = nav.new_page(viewport={"width": 1280, "height": 720})
        pag.goto(html_path.as_uri())
        pag.wait_for_load_state("networkidle")
        # Nada se sale de su diapositiva: ni texto cortado ni tablas que pasan el pie
        problemas = pag.evaluate("""() => {
          const out = [];
          document.querySelectorAll('.slide').forEach((s, i) => {
            const r = s.getBoundingClientRect(), pie = s.querySelector('.s-pie').getBoundingClientRect();
            s.querySelectorAll('.s-cuerpo *, header *').forEach((e) => {
              const b = e.getBoundingClientRect();
              if (!b.width) return;
              if (b.right > r.right - 40 || b.bottom > pie.top - 2) out.push(`p. ${i + 1}: ${e.tagName.toLowerCase()} se sale (${e.textContent.trim().slice(0, 40)})`);
            });
            s.querySelectorAll('img').forEach((im) => { if (!im.complete || !im.naturalWidth) out.push(`p. ${i + 1}: foto sin cargar`); });
          });
          return [...new Set(out)];
        }""")
        if problemas:
            nav.close()
            sys.exit("Diapositivas con problemas de armado:\n  " + "\n  ".join(problemas))
        pag.pdf(path=str(base.with_suffix(".pdf")), width="1280px", height="720px", print_background=True,
                margin={"top": "0", "right": "0", "bottom": "0", "left": "0"}, prefer_css_page_size=True)
        nav.close()
    print(f"{base.with_suffix('.pdf').relative_to(RAIZ)}: {len(inf.slides)} diapositivas")
    if args.png:
        carpeta = SALIDA / "png"
        carpeta.mkdir(exist_ok=True)
        for f in carpeta.glob("p-*.png"):
            f.unlink()
        subprocess.run(["pdftoppm", "-png", "-r", "96", str(base.with_suffix(".pdf")), str(carpeta / "p")], check=True)
        print(f"PNG en {carpeta.relative_to(RAIZ)}/")


if __name__ == "__main__":
    main()
