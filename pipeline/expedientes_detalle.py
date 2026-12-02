"""
Página de cada expediente de SILpy (`/web/expediente/{id}`): trámite con fechas, votaciones nominales y ley.

Uso:
  # Bajar las páginas que faltan en bronze/ (por defecto, solo proyectos de ley de iniciativa parlamentaria
  # y del Ejecutivo, los que tienen embudo). Si se corta, se vuelve a correr y sigue.
  python pipeline/expedientes_detalle.py descargar [--limite N]
  # Volver a bajar (como versión fechada) las páginas cuyo estado o etapa cambió en el listado desde que se bajaron
  python pipeline/expedientes_detalle.py actualizar [--limite N]
  # Anotar en el registro las páginas de bronze/ que no figuran (por ejemplo, bajadas con una versión anterior)
  python pipeline/expedientes_detalle.py registrar
  # Escribir silver/expedientes/{tramite,ley,expediente_votacion}.csv desde bronze/, sin red
  python pipeline/expedientes_detalle.py silver

Bronze (bronze/silpy/expedientes/detalle/):
  {id}.html                la primera descarga; nunca se vuelve a bajar
  {id}_{AAAA-MM-DD}.html   nueva versión, bajada por `actualizar` porque el estado o la etapa del listado cambió;
                           se usa la más reciente. Es la única excepción a «nunca volver a bajar» (acordada el
                           01/12/2026, como los snapshots del listado del período abierto), una por día como máximo.

Registro (silver/expedientes/detalle_descargas.csv, en git): id_expediente, fecha, archivo, estado, etapa. Estado y
etapa son los del listado cuando se bajó la página: `actualizar` compara contra el listado actual. (La página y el
listado nombran las etapas distinto, así que no se comparan entre sí.)

Silver (silver/expedientes/):
  tramite.csv             id_expediente, n, fecha, sesion, camara (S/D), tramite, subetapa, resultado
  ley.csv                 id_expediente, id_ley, numero_ley, fecha_promulgacion, fecha_publicacion
  expediente_votacion.csv id_expediente, id_votacion, fuente («pagina»: pestaña Votaciones del expediente;
                          «numero»: votación de silver/{camara}/votacion.csv con el mismo número de expediente,
                          para los que no tienen página bajada)

Notas:
  - SILpy no distingue autor de cofirmante: la lista de la pestaña Autores viene en orden alfabético por
    apellido (verificado con 29 expedientes el 01/12/2026). Por eso silver/ solo tiene firmantes.
  - 3 s entre requests, como la búsqueda avanzada. Ante un 403, se corta y se sigue otro día.
  - La página trae el email de cada firmante: no se pasa a silver/ ni se publica.
"""
import argparse
import csv
import sys
import time
from datetime import date
from pathlib import Path

import re

import requests
from bs4 import BeautifulSoup

import config
import red

DELAY = max(config.DELAY, 3.0)
TIPOS_DETALLE = ("PROYECTO DE LEY",)


CAMARA = {"CAMARA DE SENADORES": "S", "CAMARA DE DIPUTADOS": "D"}
CAMPOS_TRAMITE = ["id_expediente", "n", "fecha", "sesion", "camara", "tramite", "subetapa", "resultado"]
CAMPOS_LEY = ["id_expediente", "id_ley", "numero_ley", "fecha_promulgacion", "fecha_publicacion"]
CAMPOS_VINCULO = ["id_expediente", "id_votacion", "fuente"]
CAMPOS_REGISTRO = ["id_expediente", "fecha", "archivo", "estado", "etapa"]


class ExpedienteInvalido(Exception):
    pass


class Bloqueado(Exception):
    """SILpy respondió 403: hay que parar."""


def bronze_detalle() -> Path:
    return config.BRONZE / "expedientes" / "detalle"


def registro_path() -> Path:
    return config.SILVER / "expedientes" / "detalle_descargas.csv"


def leer_listado(tipos=TIPOS_DETALLE) -> dict:
    """{id: fila de expediente.csv} de los tipos que tienen página."""
    with open(config.SILVER / "expedientes" / "expediente.csv", encoding="utf-8") as f:
        return {int(r["id_expediente"]): r for r in csv.DictReader(f) if r["tipo"] in tipos}


def ids_a_bajar(tipos=TIPOS_DETALLE) -> list[int]:
    return sorted(leer_listado(tipos))


def leer_registro() -> dict:
    """{id: última fila del registro}."""
    out = {}
    if registro_path().exists():
        with open(registro_path(), encoding="utf-8") as f:
            for r in csv.DictReader(f):
                out[int(r["id_expediente"])] = r
    return out


def registrar(filas):
    p = registro_path()
    nuevo = not p.exists()
    with open(p, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS_REGISTRO, lineterminator="\n")
        if nuevo:
            w.writeheader()
        w.writerows(filas)


def para_actualizar(listado: dict, registro: dict) -> list[int]:
    """Ids cuya página guardada se bajó con otro estado o etapa del listado que el actual."""
    return sorted(i for i, r in registro.items() if i in listado
                  and (listado[i]["estado"], listado[i]["etapa"]) != (r["estado"], r["etapa"]))


def descargar(ids, sess=None, destino: Path | None = None, limite: int | None = None, listado: dict | None = None,
              version: str | None = None):
    """Baja las páginas que faltan (o, con version=AAAA-MM-DD, una versión nueva de cada id como {id}_{version}.html,
    salvo que ya exista). Si se pasa listado, anota cada descarga en el registro. Devuelve (bajadas, ya_estaban,
    errores). Corta con Bloqueado ante un 403."""
    destino = destino or bronze_detalle()
    destino.mkdir(parents=True, exist_ok=True)
    nombre = (lambda i: f"{i}_{version}.html") if version else (lambda i: f"{i}.html")
    faltan = [i for i in ids if not (destino / nombre(i)).exists()]
    estaban = len(ids) - len(faltan)
    if limite is not None:
        faltan = faltan[:limite]
    if not faltan:
        return [], estaban, []
    headers = config.headers()   # exige CONGRESOPY_CONTACTO antes de cualquier request
    sess = sess or requests.Session()
    bajadas, errores = [], []
    for n, i in enumerate(faltan, 1):
        try:
            r = red.get(sess, f"{config.BASE}/expediente/{i}", headers=headers, timeout=60)
            if r.status_code == 403:
                raise Bloqueado(f"HTTP 403 en el expediente {i} después de {n - 1} requests")
            if r.status_code != 200 or "tabTramite" not in r.text:
                errores.append((i, f"HTTP {r.status_code}" if r.status_code != 200 else "no parece un expediente"))
                print(f"[{n}/{len(faltan)}] {i} RECHAZADO: {errores[-1][1]}", file=sys.stderr)
            else:
                (destino / nombre(i)).write_text(r.text, encoding="utf-8")
                bajadas.append(i)
                if listado is not None and i in listado:
                    registrar([{"id_expediente": i, "fecha": version or date.today().isoformat(), "archivo": nombre(i),
                                "estado": listado[i]["estado"], "etapa": listado[i]["etapa"]}])
                if n % 50 == 0 or n == len(faltan):
                    print(f"[{n}/{len(faltan)}] {i} ok", file=sys.stderr)
        except requests.RequestException as e:
            errores.append((i, str(e)))
            print(f"[{n}/{len(faltan)}] {i} ERROR: {e}", file=sys.stderr)
        time.sleep(DELAY)
    return bajadas, estaban, errores


# --- Parser ---

def _txt(el) -> str:
    return " ".join(el.get_text(" ", strip=True).split()) if el else ""


def _iso(ddmmaaaa: str) -> str:
    d, m, a = ddmmaaaa.split("/")
    return f"{a}-{m}-{d}"


def parsear(html: str, id_expediente: int, numero: str | None = None) -> dict:
    """{numero, tramite: [...], ley: [...], votaciones: [ids]}. Valida que sea la página del expediente pedido."""
    s = BeautifulSoup(html, "html.parser")
    titulo = _txt(s.find("title"))
    # «Expediente: S-2401441 @usuario1 usuario2…» (los usuarios de redes de los firmantes, no siempre con @). El
    # número tiene formas raras (C-, raya larga, sufijo «b», un espacio: «S- 2502767», igual en el listado): se
    # exige que el título, sin espacios, empiece con el número sin espacios y que no siga otro dígito.
    sin_esp = lambda t: re.sub(r"\s+", "", t or "")
    m = re.match(r"Expediente:\s*(\S+(?:\s\d+)?)", titulo)
    resto = sin_esp(titulo.replace("Expediente:", "", 1))
    n = sin_esp(numero)
    if not m or (numero and (not resto.startswith(n) or resto[len(n):len(n) + 1].isdigit())):
        raise ExpedienteInvalido(f"{id_expediente}: el título «{titulo[:60]}» no es el expediente {numero}")
    tab = s.find(id="formMain:tabDetalle:tabTramite")
    if tab is None:
        raise ExpedienteInvalido(f"{id_expediente}: no tiene la pestaña Tramitación")
    tramite = []
    for tr in tab.select("tbody tr"):
        td = tr.find_all("td", recursive=False)
        if len(td) < 4:
            continue   # «No hay registros»
        f = re.search(r"\d{2}/\d{2}/\d{4}", _txt(td[1]))
        sesion = re.search(r"SESI[OÓ]N\s+\S+(\s+\S+)?\s+\d+", _txt(td[1]))
        cam = _txt(td[2].find(class_=re.compile(r"font-bold")))
        tramite.append({
            "id_expediente": id_expediente, "n": len(tramite) + 1,
            "fecha": _iso(f.group(0)) if f else "",
            "sesion": sesion.group(0) if sesion else "",
            "camara": CAMARA.get(cam, cam),
            "tramite": _txt(td[2].find(class_="estiloEtapa")),
            "subetapa": _txt(td[2].find(class_="estiloSubEtapa")),
            "resultado": _txt(td[3].find(class_="resultado-tramite")),
        })
    ley = []
    tl = s.find(id="formMain:tabDetalle:tabLey")
    for tr in (tl.select("tbody tr") if tl else []):
        a = tr.find("a", href=re.compile(r"/web/ley/\d+"))
        if not a:
            continue
        t = _txt(tr)
        num = re.search(r"Ley Nro:\s*(\d+)", t)
        prom = re.search(r"Promulgado:\s*(\d{2}/\d{2}/\d{4})", t)
        pub = re.search(r"Publicado:\s*(\d{2}/\d{2}/\d{4})", t)
        ley.append({"id_expediente": id_expediente, "id_ley": re.search(r"/ley/(\d+)", a["href"]).group(1),
                    "numero_ley": num.group(1) if num else "",
                    "fecha_promulgacion": _iso(prom.group(1)) if prom else "",
                    "fecha_publicacion": _iso(pub.group(1)) if pub else ""})
    tv = s.find(id="formMain:tabDetalle:tabVotacion")
    votaciones = sorted({int(x) for x in re.findall(r"/web/votacion/(\d+)", str(tv))}) if tv else []
    return {"numero": numero or m.group(1).strip(), "tramite": tramite, "ley": ley, "votaciones": votaciones}


def pagina_vigente(id_expediente: int, carpeta: Path | None = None) -> Path | None:
    """La versión más reciente guardada: {id}_{fecha}.html si hay, si no {id}.html."""
    carpeta = carpeta or bronze_detalle()
    fechadas = sorted(carpeta.glob(f"{id_expediente}_*.html"))
    if fechadas:
        return fechadas[-1]
    f = carpeta / f"{id_expediente}.html"
    return f if f.exists() else None


def _leer_csv(p: Path):
    if not p.exists():
        return []
    with open(p, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def silver(carpeta: Path | None = None, destino: Path | None = None):
    """Parsea las páginas guardadas de los expedientes de silver/expedientes/expediente.csv y escribe tramite.csv,
    ley.csv y expediente_votacion.csv. Una página inválida corta todo (no se escribe nada)."""
    destino = destino or config.SILVER / "expedientes"
    expedientes = _leer_csv(destino / "expediente.csv")
    tramite, leyes, vinculos, con_pagina = [], [], {}, set()
    for e in expedientes:
        i = int(e["id_expediente"])
        f = pagina_vigente(i, carpeta)
        if f is None:
            continue
        d = parsear(f.read_text(encoding="utf-8"), i, e["numero"])
        con_pagina.add(i)
        tramite += d["tramite"]
        leyes += d["ley"]
        for v in d["votaciones"]:
            vinculos[(i, v)] = "pagina"
    # Sin página: por número de expediente contra las votaciones nominales que ya tenemos
    por_numero = {}
    for camara in ("senado", "diputados"):
        for v in _leer_csv(config.SILVER / camara / "votacion.csv"):
            por_numero.setdefault(v["expediente"], []).append(int(v["id_votacion"]))
    for e in expedientes:
        i = int(e["id_expediente"])
        if i not in con_pagina:
            for v in por_numero.get(e["numero"], []):
                vinculos[(i, v)] = "numero"
    for nombre, filas, campos in (
            ("tramite.csv", tramite, CAMPOS_TRAMITE), ("ley.csv", leyes, CAMPOS_LEY),
            ("expediente_votacion.csv",
             [{"id_expediente": i, "id_votacion": v, "fuente": fu} for (i, v), fu in sorted(vinculos.items())],
             CAMPOS_VINCULO)):
        with open(destino / nombre, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=campos, lineterminator="\n")
            w.writeheader()
            w.writerows(filas)
    print(f"{len(con_pagina)} expedientes con página: {len(tramite)} filas de trámite, {len(leyes)} leyes, "
          f"{len(vinculos)} vínculos con votaciones", file=sys.stderr)
    return con_pagina


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("descargar", help="Baja a bronze/ las páginas de expediente que faltan")
    d.add_argument("--limite", type=int, help="como mucho N requests en esta corrida")
    u = sub.add_parser("actualizar", help="Baja una versión nueva de las páginas cuyo estado o etapa cambió")
    u.add_argument("--limite", type=int, help="como mucho N requests en esta corrida")
    sub.add_parser("registrar", help="Anota en el registro las páginas de bronze/ que no figuran")
    sub.add_parser("silver", help="silver/expedientes/{tramite,ley,expediente_votacion}.csv desde bronze/")
    a = p.parse_args()
    if a.cmd == "silver":
        silver()
        return
    if a.cmd == "registrar":
        listado, reg = leer_listado(), leer_registro()
        filas = []
        for i in sorted(listado):
            f = pagina_vigente(i)
            if f is not None and i not in reg:
                filas.append({"id_expediente": i, "fecha": date.fromtimestamp(f.stat().st_mtime).isoformat(),
                              "archivo": f.name, "estado": listado[i]["estado"], "etapa": listado[i]["etapa"]})
        registrar(filas)
        print(f"{len(filas)} páginas anotadas en {registro_path().name}", file=sys.stderr)
        return
    if a.cmd in ("descargar", "actualizar"):
        listado = leer_listado()
        if a.cmd == "descargar":
            ids, version = sorted(listado), None
        else:
            ids, version = para_actualizar(listado, leer_registro()), date.today().isoformat()
            print(f"{len(ids)} expedientes cambiaron de estado o etapa desde que se bajó su página", file=sys.stderr)
        try:
            bajadas, estaban, errores = descargar(ids, limite=a.limite, listado=listado, version=version)
        except Bloqueado as e:
            print(f"[PARADO] {e}. Seguir otro día.", file=sys.stderr)
            sys.exit(2)
        print(f"{len(bajadas)} bajadas, {estaban} ya estaban, {len(errores)} con error", file=sys.stderr)
        sys.exit(1 if errores else 0)


if __name__ == "__main__":
    main()
