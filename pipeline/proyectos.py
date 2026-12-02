"""Proyectos de cada legislador («¿Qué propuso?» del perfil y página Proyectos) — solo biblioteca estándar.

Lee silver/expedientes/ (expediente.csv, autor.csv y, si están, tramite.csv, ley.csv, expediente_votacion.csv)
y las votaciones de silver/{camara}/votacion.csv. Lo llama exportar_sitio.py.

Qué entra:
  - Proyectos de ley, de declaración y de resolución (unicameral) con al menos un firmante, y otras iniciativas
    firmadas por legisladores (juicio político, citación e interpelación, resolución bicameral…: tipo «otro»). Los
    pedidos de informe se cuentan aparte (no entran en la lista ni en el embudo).
  - SILpy no distingue autor de cofirmante: cada legislador de la lista es «firmante». La lista viene en orden
    alfabético por apellido, así que el orden no dice quién lo impulsó. Se informa si firmó solo o con otros.

Alcance (regla sobre el título, ver ALCANCE): «particular» si es una pensión graciable, una declaración de interés,
una desafectación, expropiación o transferencia de un inmueble, una denominación (ruta, puente, escuela, sala…) o
un honor (premio, homenaje, reconocimiento, ciudadano ilustre); «general» en otro caso.

Estado (ver estado_ley y estado_unicameral):
  - Proyecto de ley, desde su trámite: con dictamen, media sanción (aprobado en la cámara de origen), sancionado,
    promulgado; y aparte vetado (objeción del Ejecutivo), rechazado, archivado, retirado o en trámite.
  - Declaración y resolución (una sola cámara), desde el estado del listado: aprobado, archivado, retirado o en
    trámite.
"""
import csv
import io
import re
import statistics
import unicodedata
from collections import Counter, defaultdict
from datetime import date, timedelta

import config
from detalle_legislador import LICENCIA

URL_EXPEDIENTE = "https://silpy.congreso.gov.py/web/expediente/{}"

TIPOS = {"PROYECTO DE LEY": "ley",
         "DECLARACIONES UNICAMERALES - (Art. 108-CS y 104-CD REGLAMENTO INTERNO)": "declaracion",
         "RESOLUCIONES UNICAMERALES - (Art. 107-CS y 104-CD REGLAMENTO INTERNO)": "resolucion"}
TIPO_PEDIDO = "PEDIDO DE INFORMES (Art. 192 CN)"
# Otras iniciativas firmadas por legisladores (juicio político, interpelación…): entran en la lista y en los conteos
# como tipo «otro», con su nombre propio en `subtipo`. Su estado sale del listado, como el de las declaraciones.
OTROS = [(r"^JUICIO POL", "Juicio político"), (r"^CITACI", "Citación e interpelación"),
         (r"^RESOLUCIONES BICAMERALES", "Resolución bicameral"), (r"^DESIGNACI", "Designación"),
         (r"^INTERVENCI", "Intervención"), (r"^ACUERDO", "Acuerdo"), (r"^AUTORIZACI", "Autorización constitucional")]
NOMBRE_TIPO = {"ley": "Proyecto de ley", "declaracion": "Proyecto de declaración",
               "resolucion": "Proyecto de resolución", "otro": "Otra iniciativa"}


def tipo_de(tipo_silpy: str) -> tuple[str | None, str]:
    """(tipo, subtipo) de un tipo de SILpy; (None, '') para los pedidos de informe y lo que no se reconoce."""
    if tipo_silpy in TIPOS:
        return TIPOS[tipo_silpy], NOMBRE_TIPO[TIPOS[tipo_silpy]]
    for patron, nombre in OTROS:
        if re.match(patron, tipo_silpy):
            return "otro", nombre
    return None, ""

ETAPAS = ["presentado", "dictamen", "media_sancion", "sancionado", "promulgado"]
ESTADOS_LEY = ["promulgado", "objetado", "sancionado", "rechazado", "archivado", "retirado", "media_sancion",
               "en_tramite"]
ESTADOS_UNI = ["aprobado", "archivado", "retirado", "en_tramite"]
NOMBRE_ESTADO = {"promulgado": "Promulgado", "objetado": "Vetado", "sancionado": "Sancionado",
                 "rechazado": "Rechazado", "archivado": "Archivado", "retirado": "Retirado",
                 "media_sancion": "Media sanción", "en_tramite": "En trámite", "aprobado": "Aprobado"}
MINIMO_LEYES_MEDIANA = 5     # para entrar en la mediana de la cámara: al menos 5 proyectos de ley en el período
SEMANA_MAX_DIAS = 183        # como en detalle_legislador: semanas solo si el período dura 6 meses o menos
TOP_FIRMA = 10


# --- Título y alcance ---

def norm(t: str) -> str:
    return " ".join(unicodedata.normalize("NFKD", str(t)).encode("ascii", "ignore").decode().upper().split())


RE_PRESENTADO = re.compile(r",?\s*(Y\s+)?PRESENTAD[OA]S?\s+POR\b.*$", re.I | re.S)
RE_PREFIJO = re.compile(r"^\s*PROYECTO DE (LEY|DECLARACI[OÓ]N|RESOLUCI[OÓ]N)\s*[“\"']?\s*", re.I)


def titulo(acapite: str) -> str:
    """El acápite sin «…, presentado por los senadores X, Y» ni el prefijo «PROYECTO DE LEY “…”»."""
    t = RE_PRESENTADO.sub("", " ".join(str(acapite).split()))
    t = RE_PREFIJO.sub("", t)
    t = t.strip(" ,.-–“”\"'‘’")
    return t


_CAB = (r"^(?:PROYECTO DE (?:LEY|DECLARACION|RESOLUCION)\W*)?"
        r"(?:(?:QUE|POR (?:LA|EL) CUAL)\s+(?:SE\s+)?|LA (?:HONORABLE )?CAMARA DE (?:SENADORES|DIPUTADOS) )")
_LUGARES = (r"RUTA|TRAMO|AVENIDA|CALLE|PUENTE|ESCUELA|COLEGIO|HOSPITAL|PLAZA|ESTADIO|SALA|SALON|EDIFICIO|PARQUE|"
            r"CENTRO|AULA|PABELLON|AEROPUERTO|TERMINAL|ESTACION|COMPANIA|BARRIO|ASENTAMIENTO")
# (motivo, regex sobre el título normalizado). Gana la primera que coincide. Revisada el 01/12/2026 con 30 ejemplos.
ALCANCE = [
    ("pension", r"PENSION(ES)? GRACIABLE"),
    ("inmueble", r"^(?!.*(TODA DESAFECTACION|PROYECTOS DE LEY DE|REGIMEN ESPECIAL|AUDITORIA))"
                 r".*((DESAFECTA|EXPROPIA)\w*\W+(\w+\W+){0,5}?(INMUEBLE|DOMINIO|A FAVOR|FINCA|FRACCION|PARA FINES)"
                 r"|A TITULO GRATUITO"
                 r"|DESAFECTA\w*\W+(\w+\W+){0,12}?AUTORIZA\w*\W+(\w+\W+){0,6}?TRANSFERIR"
                 r"|(TRANSFIERE|TRANSFERIR|TRANSFERENCIA DE|DONA|DONACION DE)\W+(\w+\W+){0,4}"
                 r"(INMUEBLE|FINCA|FRACCION|TERRENO))"),
    ("denominacion", r"\b(QUE|SE|Y) DENOMINA\b(\W+\w+){0,12}\W+(" + _LUGARES + r")\b|ASIGNA(R)? (EL )?NOMBRE"
                     r"|CAMBIA (EL|LA) (NOMBRE|DENOMINACION) DE (LA |EL )?(" + _LUGARES + r"|CIUDAD|DISTRITO)"),
    ("interes", r"^(?!.*\bDEROGA).{0,90}?\bDECLARA(R|N)? (DE )?INTERES"),
    ("honores", _CAB + r"(RINDE(N)? HOMENAJE|EXPRESA (SU |EL )?(RECONOCIMIENTO|BENEPLACITO|SALUDO|FELICITACION)"
                       r"|(CONCEDE|OTORGA) (EL |LA |UN |UNA )?(PREMIO|ORDEN|CONDECORACION|DISTINCION|RECONOCIMIENTO)"
                       r"|RECONOCE Y RINDE|RECONOCE (LA|EL|SU) (TRAYECTORIA|LABOR|APORTE)"
                       r"|DECLARA (CIUDADANO|VISITANTE|HUESPED) ILUSTRE)"),
]
_ALCANCE = [(m, re.compile(r)) for m, r in ALCANCE]
NOMBRE_MOTIVO = {"pension": "Pensión graciable", "inmueble": "Inmueble", "denominacion": "Denominación",
                 "interes": "Declaración de interés", "honores": "Honores"}


def alcance(acapite: str, tipo: str = "") -> tuple[str, str]:
    """('general', '') o ('particular', motivo)."""
    a = norm(titulo(acapite))
    for motivo, r in _ALCANCE:
        if motivo == "inmueble" and tipo == "declaracion":
            continue   # una declaración no transfiere inmuebles: si los menciona, es un pedido (insta, exhorta)
        if r.search(a):
            return "particular", motivo
    return "general", ""


# --- Estado y embudo ---

RE_DICTAMEN = re.compile(r"Dictamen de Comisi", re.I)
RE_SANCION = re.compile(r"^Resoluci[oó]n (de )?Sanci[oó]n|^Resoluci[oó]n Sancion|Sanci[oó]n Autom[aá]tica", re.I)
# «Resolución de Sanción Automática en 3T (Rechazo)» y «(4T Rechazo)»: lo que queda sancionado es el RECHAZO (la otra
# cámara no se expidió a tiempo) y el proyecto muere. En una objeción, «(Rechazo)» se refiere a la objeción.
RE_RECHAZO_AUTOMATICO = re.compile(r"Sanci[oó]n Autom[aá]tica.*\(\s*(\dT\s*)?Rechazo\s*\)", re.I)
RE_OBJECION = re.compile(r"Objeci[oó]n", re.I)


def estado_ley(exp: dict, tramite: list[dict], leyes: list[dict]) -> dict:
    """{'etapas': set de ETAPAS alcanzadas, 'estado': uno de ESTADOS_LEY, 'fecha_estado', 'objetado': bool (vetado)}.
    La página del expediente (trámite y ley) manda sobre el listado, que puede ser más viejo."""
    etapas = {"presentado"}
    objetado = rechazo = archivo = retiro = False
    for t in tramite:
        sub, tr = t["subetapa"], t["tramite"]
        if RE_DICTAMEN.search(sub):
            etapas.add("dictamen")
        if tr.startswith("Segundo") or tr.startswith("Tercer") or tr.startswith("Cuarto") or \
                (tr.startswith("Primer") and sub == "Texto aprobado"):
            etapas.add("media_sancion")
        if RE_SANCION.search(sub) and not RE_OBJECION.search(sub) and RE_RECHAZO_AUTOMATICO.search(sub):
            rechazo = True
        elif RE_SANCION.search(sub) or tr.startswith("Trámite de Espera Objeción") or \
                (tr.startswith("Finalización") and "Promulgaci" in sub):
            etapas.add("sancionado")
        if tr.startswith("Discusion Objeción") or tr.startswith("Discusión Objeción"):
            objetado = True
        if t["resultado"] == "PROMULGADO":
            etapas.add("promulgado")
        if t["resultado"] == "RECHAZADO" and sub.startswith("Discusión Plenario") and not RE_OBJECION.search(tr):
            rechazo = True
        if sub.startswith("Resolución de Archivo"):
            archivo = True
        if "Retiro de Expediente" in sub:
            retiro = True
    if any(l.get("fecha_promulgacion") for l in leyes) or exp["estado"] == "PUBLICADO":
        etapas.add("promulgado")
    # El embudo es acumulado: quien llegó a una etapa cuenta en todas las anteriores (un proyecto tratado sobre
    # tablas llega a media sanción sin dictamen de comisión, pero pasó esa etapa).
    if "promulgado" in etapas or objetado:
        etapas.add("sancionado")
    if "sancionado" in etapas:
        etapas.add("media_sancion")
    if "media_sancion" in etapas:
        etapas.add("dictamen")
    archivado = archivo or exp["estado"] == "ARCHIVADO"
    # Un rechazo en la cámara revisora no es final (vuelve a la de origen): cuenta si el proyecto terminó archivado
    # o si el rechazo quedó sancionado automáticamente.
    rechazo_final = (rechazo and archivado) or any(RE_RECHAZO_AUTOMATICO.search(t["subetapa"])
                                                   and not RE_OBJECION.search(t["subetapa"]) for t in tramite)
    if "promulgado" in etapas:
        estado = "promulgado"
    elif objetado:
        estado = "objetado"
    elif rechazo_final:
        estado = "rechazado"
    elif "sancionado" in etapas:
        estado = "sancionado"
    elif archivado:
        estado = "archivado"
    elif retiro or exp["estado"] == "RETIRADO":
        estado = "retirado"
    elif "media_sancion" in etapas:
        estado = "media_sancion"
    else:
        estado = "en_tramite"
    fechas = [t["fecha"] for t in tramite if t["fecha"]] + \
             [l["fecha_promulgacion"] for l in leyes if l.get("fecha_promulgacion")]
    return {"etapas": etapas, "estado": estado, "objetado": objetado, "fecha_estado": max(fechas) if fechas else ""}


def estado_unicameral(exp: dict) -> dict:
    e, et = exp["estado"], exp["etapa"]
    if e == "COMUNICADO" or "Aprueba" in et or "Aprobado" in et:
        estado = "aprobado"
    elif e == "ARCHIVADO" or "Archivo" in et:
        estado = "archivado"
    elif e == "RETIRADO":
        estado = "retirado"
    else:
        estado = "en_tramite"
    return {"etapas": set(), "estado": estado, "objetado": False, "fecha_estado": ""}


# --- Lectura ---

def _leer(p):
    if not p.exists():
        return []
    with open(p, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def cargar(silver=None):
    """Lista de proyectos (ley, declaración, resolución) con firmantes, estado y votaciones; y pedidos de informe
    por legislador: (proyectos, pedidos {id_legislador: [fechas]})."""
    silver = silver or config.SILVER
    d = silver / "expedientes"
    exps = _leer(d / "expediente.csv")
    firm = defaultdict(list)
    for a in _leer(d / "autor.csv"):
        firm[a["id_expediente"]].append(a["id_autor"])
    tram = defaultdict(list)
    for t in _leer(d / "tramite.csv"):
        tram[t["id_expediente"]].append(t)
    for v in tram.values():
        v.sort(key=lambda t: int(t["n"]))
    leyes = defaultdict(list)
    for l in _leer(d / "ley.csv"):
        leyes[l["id_expediente"]].append(l)
    # votaciones nominales que tenemos (id -> cámara, fecha, resultado)
    vot = {}
    for cam in config.CAMARAS:
        carpeta = config.camara_dir(cam)
        fechas = {r["id_votacion"]: r["fecha"] for r in _leer(silver / carpeta / "fechas.csv")}
        for v in _leer(silver / carpeta / "votacion.csv"):
            vot[v["id_votacion"]] = {"camara": carpeta, "id": int(v["id_votacion"]),
                                     "fecha": fechas.get(v["id_votacion"], ""), "resultado": v["resultado"]}
    vinc = defaultdict(list)
    for x in _leer(d / "expediente_votacion.csv"):
        if x["id_votacion"] in vot:
            vinc[x["id_expediente"]].append(vot[x["id_votacion"]])
    proyectos, pedidos = [], defaultdict(list)
    for e in exps:
        i = e["id_expediente"]
        if not firm.get(i):
            continue
        if e["tipo"] == TIPO_PEDIDO:
            for lid in firm[i]:
                pedidos[lid].append(e["fecha_ingreso"])
            continue
        tipo, subtipo = tipo_de(e["tipo"])
        if not tipo:
            continue
        al, motivo = alcance(e["acapite"], tipo)
        st = estado_ley(e, tram.get(i, []), leyes.get(i, [])) if tipo == "ley" else estado_unicameral(e)
        vs = sorted(vinc.get(i, []), key=lambda v: (v["fecha"], v["id"]))
        proyectos.append({
            "id": int(i), "numero": e["numero"], "fecha": e["fecha_ingreso"], "tipo": tipo, "subtipo": subtipo,
            "camara": e["camara"], "titulo": titulo(e["acapite"]), "alcance": al, "motivo": motivo,
            "firmantes": [int(x) for x in firm[i]], "iniciativa": e["iniciativa"],
            "estado": st["estado"], "fecha_estado": st["fecha_estado"], "etapas": st["etapas"],
            "objetado": st["objetado"], "con_tramite": bool(tram.get(i)), "votaciones": vs,
        })
    proyectos.sort(key=lambda p: (p["fecha"], p["id"]), reverse=True)
    return proyectos, pedidos


# --- Períodos ---

def un_anio_antes(d: date) -> date:
    try:
        return d.replace(year=d.year - 1)
    except ValueError:
        return d.replace(year=d.year - 1, day=28)


def periodos(hasta: str):
    """[(clave, nombre, desde, hasta)]: mandato, últimos 12 meses y cada período legislativo (1/7 a 30/6)."""
    h = date.fromisoformat(hasta)
    out = [("mandato", "Todo el mandato", "2023-07-01", hasta),
           ("12m", "Últimos 12 meses", (un_anio_antes(h) + timedelta(days=1)).isoformat(), hasta)]
    for pid, nombre in config.PERIODOS.items():
        a = int(nombre[:4])
        desde = f"{a}-07-01"
        if desde <= hasta:
            out.append((str(pid), f"Período {nombre}", desde, min(f"{a + 1}-06-30", hasta)))
    return out


def tramo(fecha: str, gran: str) -> str:
    d = date.fromisoformat(fecha)
    if gran == "anio":
        return str(d.year)
    if gran == "mes":
        return fecha[:7]
    lunes = d - timedelta(days=d.weekday())
    return lunes.isoformat()


def granularidades(desde: str, hasta: str):
    dias = (date.fromisoformat(hasta) - date.fromisoformat(desde)).days
    return (["semana"] if dias <= SEMANA_MAX_DIAS else []) + ["mes", "anio"]


def tramos_vacios(desde: str, hasta: str, gran: str):
    """Todos los tramos entre desde y hasta, para que las series no salteen semanas o meses sin proyectos."""
    out, d, h = [], date.fromisoformat(desde), date.fromisoformat(hasta)
    while d <= h:
        t = tramo(d.isoformat(), gran)
        if not out or out[-1] != t:
            out.append(t)
        d += timedelta(days=1 if gran == "semana" else 28 if gran == "mes" else 365)
    t = tramo(hasta, gran)
    if out[-1] != t:
        out.append(t)
    return out


# --- Cálculos ---

def embudo(ps) -> dict:
    """Conteos sobre proyectos de ley: etapas alcanzadas y estados aparte."""
    leyes = [p for p in ps if p["tipo"] == "ley"]
    c = {e: sum(e in p["etapas"] for p in leyes) for e in ETAPAS}
    c["presentado"] = len(leyes)
    aparte = Counter(p["estado"] for p in leyes)
    return {"etapas": c,
            "objetados": sum(p["objetado"] for p in leyes),
            "rechazados": aparte["rechazado"], "archivados": aparte["archivado"],
            "retirados": aparte["retirado"],
            "en_tramite": aparte["en_tramite"] + aparte["media_sancion"]}


def pct(a, b):
    return round(100 * a / b, 1) if b else None


def resumen(ps, pedidos_n: int) -> dict:
    uni = [p for p in ps if p["tipo"] != "ley"]
    return {
        "presentados": len(ps),
        "por_tipo": {t: sum(p["tipo"] == t for p in ps) for t in NOMBRE_TIPO},
        "solo": sum(len(p["firmantes"]) == 1 for p in ps),
        "con_otros": sum(len(p["firmantes"]) > 1 for p in ps),
        "con_votacion": sum(bool(p["votaciones"]) for p in ps),
        "embudo": embudo(ps),
        "unicameral": {e: sum(p["estado"] == e for p in uni) for e in ESTADOS_UNI},
        "pedidos_informe": pedidos_n,
    }


def en(p, desde, hasta):
    return desde <= p["fecha"] <= hasta


def calcular(proyectos, pedidos, L_por_camara):
    """Por legislador: {lid: {"datos": obj (proyectos.json), "csv": str}}; por cámara: {carpeta: obj}.
    L_por_camara: {carpeta: {lid: fila de legisladores.csv}}."""
    hasta = max(p["fecha"] for p in proyectos)
    pers = periodos(hasta)
    por_leg = defaultdict(list)
    for p in proyectos:
        for lid in p["firmantes"]:
            por_leg[str(lid)].append(p)
    partido = {lid: f.get("partido") or "" for L in L_por_camara.values() for lid, f in L.items()}
    nombre = {lid: f.get("nombre_corto") or f.get("nombre") or lid for L in L_por_camara.values() for lid, f in L.items()}
    camara_de = {lid: c for c, L in L_por_camara.items() for lid in L}

    # % sancionado (proyectos de ley) de cada legislador, para la mediana de la cámara
    def pct_etapas(ps):
        e = embudo(ps)["etapas"]
        return {k: pct(e[k], e["presentado"]) for k in ETAPAS[1:]}

    medianas = {}   # (carpeta, periodo, variante) -> {etapa: mediana %, "n": legisladores}
    for carpeta, L in L_por_camara.items():
        for clave, _, desde, h in pers:
            for var in ("general", "todos"):
                filas = []
                for lid in L:
                    ps = [p for p in por_leg.get(lid, []) if en(p, desde, h) and p["tipo"] == "ley"
                          and (var == "todos" or p["alcance"] == "general")]
                    if len(ps) >= MINIMO_LEYES_MEDIANA:
                        filas.append(pct_etapas(ps))
                medianas[(carpeta, clave, var)] = {
                    "legisladores": len(filas),
                    **{k: (round(statistics.median([f[k] for f in filas]), 1) if filas else None) for k in ETAPAS[1:]}}

    por_legislador = {}
    for lid in sorted(set(camara_de), key=int):
        carpeta = camara_de[lid]
        mios = por_leg.get(lid, [])
        ped = pedidos.get(lid, [])
        out_per = []
        for clave, nom, desde, h in pers:
            ps = [p for p in mios if en(p, desde, h)]
            pn = sum(desde <= f <= h for f in ped)
            variantes = {}
            for var in ("general", "todos"):
                sel = [p for p in ps if var == "todos" or p["alcance"] == "general"]
                r = resumen(sel, pn)
                leyes = [p for p in sel if p["tipo"] == "ley"]
                r["pct_etapas"] = pct_etapas(leyes) if leyes else None
                r["mediana_camara"] = medianas[(carpeta, clave, var)]
                # con quién firma
                co_part, co_leg = Counter(), Counter()
                for p in sel:
                    otros = [str(x) for x in p["firmantes"] if str(x) != lid]
                    for x in otros:
                        co_leg[x] += 1
                    for pa in {partido.get(x, "") for x in otros if partido.get(x)}:
                        co_part[pa] += 1
                r["firma_con"] = {
                    "partidos": [{"partido": k, "proyectos": v} for k, v in
                                 sorted(co_part.items(), key=lambda kv: (-kv[1], kv[0]))],
                    "legisladores": [{"id": int(k), "nombre": nombre.get(k, k), "partido": partido.get(k, ""),
                                      "camara": camara_de.get(k), "proyectos": v}
                                     for k, v in sorted(co_leg.items(), key=lambda kv: (-kv[1], int(kv[0])))[:TOP_FIRMA]],
                }
                variantes[var] = r
            # series compactas: {"tramos": [...], "ley_g": [...], "ley_p": [...], ...} (g = general, p = particular)
            series = {}
            for g in granularidades(desde, h):
                tramos = tramos_vacios(desde, h, g)
                pos = {t: k for k, t in enumerate(tramos)}
                s = {"tramos": tramos, **{f"{ti}_{al}": [0] * len(tramos) for ti in NOMBRE_TIPO for al in ("g", "p")}}
                for p in ps:
                    s[f"{p['tipo']}_{p['alcance'][0]}"][pos[tramo(p["fecha"], g)]] += 1
                series[g] = s
            out_per.append({"clave": clave, "nombre": nom, "desde": desde, "hasta": h,
                            "general": variantes["general"], "todos": variantes["todos"], "series": series})
        lista = [fila_lista(p, lid) for p in mios]
        por_legislador[lid] = {
            "datos": {"id": int(lid), "hasta": hasta, "periodos": out_per, "proyectos": lista,
                      "criterios": {"minimo_leyes_mediana": MINIMO_LEYES_MEDIANA},
                      "licencia": LICENCIA, "diccionario": {"proyectos.csv": DICCIONARIO}},
            "csv": proyectos_csv(mios),
            "carpeta": carpeta,
        }

    por_camara = {}
    for carpeta in L_por_camara:
        letra = "S" if carpeta == "senado" else "D"
        ps = [p for p in proyectos if p["camara"] == letra]
        por_camara[carpeta] = {
            "hasta": hasta,
            "periodos": [{"clave": c, "nombre": n, "desde": d, "hasta": h,
                          "general": resumen([p for p in ps if en(p, d, h) and p["alcance"] == "general"], 0),
                          "todos": resumen([p for p in ps if en(p, d, h)], 0)} for c, n, d, h in pers],
            "proyectos": [fila_lista(p) for p in ps],
        }
        for per in por_camara[carpeta]["periodos"]:
            for var in ("general", "todos"):
                del per[var]["pedidos_informe"]
    return por_legislador, por_camara


def fila_lista(p, lid=None) -> dict:
    v = p["votaciones"][-1] if p["votaciones"] else None
    fila = {"id": p["id"], "numero": p["numero"], "fecha": p["fecha"], "tipo": p["tipo"], "subtipo": p["subtipo"], "titulo": p["titulo"],
            "alcance": p["alcance"], "motivo": p["motivo"], "estado": p["estado"], "fecha_estado": p["fecha_estado"],
            "etapas": [e for e in ETAPAS if e in p["etapas"]], "objetado": p["objetado"],
            "firmantes": p["firmantes"] if lid is None else len(p["firmantes"]),
            "iniciativa": p["iniciativa"],
            "votaciones": len(p["votaciones"]),
            "votacion": {"camara": v["camara"], "id": v["id"], "fecha": v["fecha"], "resultado": v["resultado"]} if v else None}
    return fila


COLUMNAS_CSV = ["expediente", "fecha", "tipo", "titulo", "firmantes", "alcance", "motivo_alcance", "estado",
                "fecha_ultima_etapa", "votaciones_nominales", "ultima_votacion", "url"]
DICCIONARIO = {
    "expediente": "Número de expediente en SILpy.",
    "fecha": "Fecha de ingreso (AAAA-MM-DD).",
    "tipo": "Proyecto de ley, de declaración o de resolución, u otra iniciativa (juicio político, interpelación, resolución bicameral…).",
    "titulo": "Título según SILpy (acápite sin la lista de firmantes).",
    "firmantes": "Cantidad de legisladores que lo firmaron (SILpy no distingue autor de cofirmante).",
    "alcance": "general o particular, por una regla sobre el título (ver la metodología del sitio).",
    "motivo_alcance": "Si es particular: pensión graciable, inmueble, denominación, declaración de interés u honores.",
    "estado": "Estado según el trámite (ley) o el listado de SILpy (declaración y resolución).",
    "fecha_ultima_etapa": "Fecha de la última etapa del trámite (solo proyectos de ley).",
    "votaciones_nominales": "Cantidad de votaciones nominales del expediente que están en este sitio.",
    "ultima_votacion": "Resultado de la última votación nominal, si hubo.",
    "url": "Página del expediente en SILpy.",
}


def proyectos_csv(ps) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(COLUMNAS_CSV)
    for p in ps:
        v = p["votaciones"][-1] if p["votaciones"] else None
        w.writerow([p["numero"], p["fecha"], p["subtipo"], p["titulo"], len(p["firmantes"]), p["alcance"],
                    NOMBRE_MOTIVO.get(p["motivo"], ""), NOMBRE_ESTADO[p["estado"]], p["fecha_estado"],
                    len(p["votaciones"]), v["resultado"] if v else "", URL_EXPEDIENTE.format(p["id"])])
    return buf.getvalue()
