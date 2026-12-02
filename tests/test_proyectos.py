"""Proyectos («¿Qué propuso?» y página Proyectos): parser de la página de expediente de SILpy, estado y embudo, regla
de alcance, cálculos por legislador y por cámara, y archivos del sitio al día. Sin red."""
import csv
import json
import statistics
import subprocess
import sys
from pathlib import Path

import pytest

import config
import expedientes_detalle as ed
import proyectos as pr

RAIZ = Path(__file__).resolve().parent.parent
FIX = RAIZ / "tests" / "fixtures" / "silpy"

# Filas del listado (silver/expedientes/expediente.csv del 21/11/2026) de los expedientes de los fixtures
LISTADO = {
    135585: {"numero": "S-2401441", "estado": "PUBLICADO", "etapa": "Tramitación terminada /"},
    144442: {"numero": "D-2585933", "estado": "EN TRAMITE", "etapa": "Segundo trámite constitucional Resolución de Rechazo a Cámara de Origen"},
    131703: {"numero": "S-2400987", "estado": "ARCHIVADO", "etapa": "Tramitación terminada Archivado"},
    128495: {"numero": "D-2372875", "estado": "RETIRADO", "etapa": "Tramitación terminada Proyecto Retirado"},
    137334: {"numero": "D-2480978", "estado": "EN TRAMITE", "etapa": "Trámite de Espera Objeción/Promulgación Ingreso de Objeción/Promulgación del Ejecutivo"},
}


def pagina(i):
    return (FIX / f"expediente_{i}.html").read_text(encoding="utf-8")


def parseado(i):
    return ed.parsear(pagina(i), i, LISTADO[i]["numero"])


# --- Parser ---

def test_parser_promulgada():
    d = parseado(135585)
    assert d["numero"] == "S-2401441"
    assert len(d["tramite"]) == 13
    t5 = d["tramite"][4]
    assert (t5["fecha"], t5["sesion"], t5["camara"], t5["tramite"], t5["subetapa"], t5["resultado"]) == (
        "2024-09-04", "SESIÓN EXTRAORDINARIA 76", "S", "Primer trámite constitucional", "Discusión Plenario",
        "APROBADO CON MODIFICACIONES")
    assert d["tramite"][6]["camara"] == "D"   # el segundo trámite es en Diputados
    assert d["ley"] == [{"id_expediente": 135585, "id_ley": "144863", "numero_ley": "7356",
                         "fecha_promulgacion": "2024-10-14", "fecha_publicacion": "2024-10-14"}]
    assert d["votaciones"] == [105855]


def test_parser_rechaza_otra_pagina():
    with pytest.raises(ed.ExpedienteInvalido):
        ed.parsear(pagina(135585), 135585, "S-0000000")
    with pytest.raises(ed.ExpedienteInvalido):
        ed.parsear("<html><title>Error</title></html>", 1)


def test_parser_no_toma_emails():
    """La página trae el email de cada firmante: el parser no lo devuelve."""
    assert "@" not in json.dumps(parseado(135585), ensure_ascii=False)


# --- Estado y embudo ---

def estado(i):
    d = parseado(i)
    return pr.estado_ley(LISTADO[i], d["tramite"], d["ley"])


def test_estado_promulgada():
    st = estado(135585)
    assert st["estado"] == "promulgado" and st["etapas"] == set(pr.ETAPAS) and not st["objetado"]
    assert st["fecha_estado"] == "2024-10-14"


def test_estado_sancion_automatica_promulgada():
    """El listado del 21/11 la tenía «en espera de objeción/promulgación»; la página ya trae la ley: manda la página."""
    st = estado(137334)
    assert st["estado"] == "promulgado" and "sancionado" in st["etapas"]


def test_estado_rechazo_en_revisora_no_es_final():
    """Rechazada por el Senado (revisora), vuelve a Diputados: sigue con media sanción, no rechazada."""
    st = estado(144442)
    assert st["estado"] == "media_sancion"
    assert st["etapas"] == {"presentado", "dictamen", "media_sancion"}


def test_estado_rechazado_en_origen():
    st = estado(131703)
    assert st["estado"] == "rechazado" and st["etapas"] == {"presentado", "dictamen"}


def test_estado_retirado():
    st = estado(128495)
    assert st["estado"] == "retirado" and st["etapas"] == {"presentado"}


def test_embudo_acumulado():
    """Quien llega a una etapa cuenta en todas las anteriores, aunque no tenga la fila (tratado sobre tablas)."""
    tram = [{"subetapa": "Discusión Plenario", "tramite": "Primer trámite constitucional", "resultado": "APROBADO", "fecha": "2025-01-02"},
            {"subetapa": "Texto aprobado", "tramite": "Primer trámite constitucional", "resultado": "", "fecha": "2025-01-03"}]
    st = pr.estado_ley({"estado": "EN TRAMITE"}, tram, [])
    assert st["etapas"] == {"presentado", "dictamen", "media_sancion"} and st["estado"] == "media_sancion"
    obj = tram + [{"subetapa": "Dictamen de Comisión", "tramite": "Discusion Objeción Total en CO", "resultado": "", "fecha": "2025-03-01"}]
    st = pr.estado_ley({"estado": "EN TRAMITE"}, obj, [])
    assert st["objetado"] and st["estado"] == "objetado" and "sancionado" in st["etapas"]


def test_estado_unicameral():
    assert pr.estado_unicameral({"estado": "COMUNICADO", "etapa": "x"})["estado"] == "aprobado"
    assert pr.estado_unicameral({"estado": "EN TRAMITE", "etapa": "Primer trámite constitucional Resolución que Aprueba Declaración"})["estado"] == "aprobado"
    assert pr.estado_unicameral({"estado": "EN TRAMITE", "etapa": "Primer trámite constitucional Resolución de Archivo"})["estado"] == "archivado"
    assert pr.estado_unicameral({"estado": "RETIRADO", "etapa": ""})["estado"] == "retirado"
    assert pr.estado_unicameral({"estado": "EN TRAMITE", "etapa": "Primer trámite constitucional Discusión Plenario"})["estado"] == "en_tramite"


# --- Título y alcance (los 30 ejemplos revisados el 01/12/2026 y los casos que corrigieron la regla) ---

@pytest.mark.parametrize("acapite,tipo,esperado", [
    ("QUE MODIFICA EL ARTÍCULO 04 DE LA LEY 6783/21 QUE CREA LOS JUZGADOS", "ley", ""),
    ("QUE AMPLÍA EL PRESUPUESTO GENERAL DE LA NACIÓN PARA EL EJERCICIO FISCAL 2026", "ley", ""),
    ("QUE CONCEDE PENSIÓN GRACIABLE AL SEÑOR ANÍBAL MENCIA GAVILÁN,-", "ley", "pension"),
    ("QUE DECLARA DE INTERES SOCIAL Y EXPROPIA A FAVOR DEL ESTADO PARAGUAYO - MINISTERIO DE URBANISMO", "ley", "inmueble"),
    ("QUE AUTORIZA LA DESAFECTACIÓN DEL INMUEBLE DE DOMINIO PRIVADO MUNICIPAL UBICADO EN LAS CALLES", "ley", "inmueble"),
    ("QUE DESAFECTA DEL INSTITUTO PARAGUAYO DE TECNOLOGÍA AGRARIA (IPTA) Y AUTORIZA A TRANSFERIR A FAVOR DE", "ley", "inmueble"),
    ("QUE MODIFICA LOS ARTÍCULOS 1º Y 2º DE LA LEY Nº 5387/2014 \"QUE ESTABLECE QUE TODA DESAFECTACIÓN DE BIENES INMUEBLES", "ley", ""),
    ("QUE DENOMINA CON EL NOMBRE DE ESTEBAN SAMANIEGO ALEMÁN, A LA RUTA QUE UNE LAS CIUDADES DE CAAPUCÚ", "ley", "denominacion"),
    ("QUE DENOMINA AL MES EN CURSO COMO \"SETIEMBRE ROJO\", PARA LA PREVENCIÓN DE ENFERMEDADES", "declaracion", ""),
    ("QUE DECLARA DE INTERÉS NACIONAL, SOCIAL Y DEPORTIVO EL EVENTO DENOMINADO MEDIA MARATÓN DEL ASFALTO", "declaracion", "interes"),
    ("DECLARAR DE INTERÉS CULTURAL Y ACADÉMICO EL DÍA DEL INVESTIGADOR PARAGUAYO", "declaracion", "interes"),
    ("POR LA CUAL LA HONORABLE CÁMARA DE DIPUTADOS DECLARA DE INTERÉS NACIONAL, EL XIX CONGRESO PARAGUAYO", "declaracion", "interes"),
    ("PROYECTO DE RESOLUCIÓN “QUE DEROGA LA DECLARACIÓN N° 47 DE LA HONORABLE CÁMARA DE SENADORES DE INTERÉS", "resolucion", ""),
    ("PROYECTO DE DECLARACIÓN “QUE EXHORTA AL PODER EJECUTIVO A GESTIONAR ANTE ITAIPÚ, DESTINAR A TÍTULO GRATUITO UN INMUEBLE", "declaracion", ""),
    ("QUE INSTA A LA MUNICIPALIDAD DE DR. J. EULOGIO ESTIGARRIBIA A DESARROLLAR", "declaracion", ""),
    ("QUE OTORGA RECONOCIMIENTO A LA CANTANTE Y ARTISTA PARAGUAYA AYELEN ALFONSO", "declaracion", "honores"),
    ("QUE DECLARA CIUDADANO ILUSTRE DE LA REPUBLICA DEL PARAGUAY, POST MORTEM, A DON ELIGIO GONZALEZ", "declaracion", "honores"),
    ("LA HONORABLE CÁMARA DE SENADORES RINDE HOMENAJE A LOS JÓVENES PARAGUAYOS", "declaracion", "honores"),
    ("QUE RECONOCE LA TRAYECTORIA ARTÍSTICA DEL BALLET FOLKLORICO IBEROAMERICANO DEL PARAGUAY", "resolucion", "honores"),
    ("QUE CONCEDE EL PREMIO EMILIANO R. FERNANDEZ A FELICITA RAMONA ARENAS VALENZUELA", "resolucion", "honores"),
    ("QUE INTEGRA LA COMISIÓN PARLAMENTARIA DE AMISTAD CON LA REPÚBLICA FEDERAL DE ALEMANIA.", "resolucion", ""),
    ("PROYECTO DE RESOLUCIÓN “QUE MODIFICA LA DENOMINACIÓN DE LA COMISIÓN ASESORA PERMANENTE DE EQUIDAD Y GÉNERO”", "resolucion", ""),
    ("PROYECTO DE RESOLUCIÓN “QUE DENOMINA ‘PRESIDENTE FACUNDO MACHAIN’ AL SALÓN DE LOS PASOS PERDIDOS", "resolucion", "denominacion"),
    # El nombre de un firmante no clasifica: «presentado por el senador X» se corta antes
    ("QUE CREA EL REGISTRO NACIONAL, PRESENTADO POR EL DIPUTADO JUAN PENSION GRACIABLE", "ley", ""),
])
def test_alcance(acapite, tipo, esperado):
    al, motivo = pr.alcance(acapite, tipo)
    assert motivo == esperado and al == ("particular" if esperado else "general")


def test_titulo():
    a = ("PROYECTO DE LEY “QUE AUTORIZA LA TRANSFERENCIA DE CRÉDITOS”, PRESENTADO POR LOS SENADORES ARNALDO SAMANIEGO "
         "Y ENRIQUE BUZARQUIS, DE FECHA 28 DE AGOSTO DE 2024.")
    assert pr.titulo(a) == "QUE AUTORIZA LA TRANSFERENCIA DE CRÉDITOS"
    assert pr.titulo("QUE DECLARA DE INTERÉS EL TRIATLÓN ENCARNACIÓN 2025,-") == "QUE DECLARA DE INTERÉS EL TRIATLÓN ENCARNACIÓN 2025"


# --- Cálculos con datos sintéticos ---

def proyecto(i, fecha, tipo, firmantes, estado="en_tramite", etapas=("presentado",), alcance="general", votaciones=()):
    return {"id": i, "numero": f"S-{i}", "fecha": fecha, "tipo": tipo, "subtipo": pr.NOMBRE_TIPO[tipo], "camara": "S", "titulo": f"T{i}",
            "alcance": alcance, "motivo": "" if alcance == "general" else "pension", "firmantes": list(firmantes),
            "iniciativa": "PARLAMENTARIA", "estado": estado, "fecha_estado": "", "etapas": set(etapas),
            "objetado": False, "con_tramite": True, "votaciones": list(votaciones)}


def test_calcular_sintetico():
    sanc = ("presentado", "dictamen", "media_sancion", "sancionado")
    ps = [proyecto(1, "2024-03-01", "ley", [10], "sancionado", sanc),
          proyecto(2, "2024-04-01", "ley", [10, 11], "en_tramite"),
          proyecto(3, "2025-08-01", "declaracion", [10, 12], "aprobado", (),
                   votaciones=[{"camara": "senado", "id": 9, "fecha": "2025-08-02", "resultado": "APROBADO"}]),
          proyecto(4, "2025-09-01", "ley", [10], "en_tramite", alcance="particular"),
          proyecto(5, "2025-09-02", "ley", [11], "en_tramite")]
    ps.sort(key=lambda p: (p["fecha"], p["id"]), reverse=True)
    pedidos = {"10": ["2024-05-01", "2025-09-01"]}
    L = {"senado": {"10": {"partido": "ANR", "nombre_corto": "A"}, "11": {"partido": "PLRA", "nombre_corto": "B"},
                    "12": {"partido": "ANR", "nombre_corto": "C"}, "13": {"partido": "PLRA", "nombre_corto": "D"}}}
    pl, pc = pr.calcular(ps, pedidos, L)
    d = pl["10"]["datos"]
    assert [p["id"] for p in d["proyectos"]] == [4, 3, 2, 1]
    m = next(p for p in d["periodos"] if p["clave"] == "mandato")
    g, t = m["general"], m["todos"]
    assert (g["presentados"], t["presentados"]) == (3, 4)
    assert (t["solo"], t["con_otros"]) == (2, 2)
    assert t["por_tipo"] == {"ley": 3, "declaracion": 1, "resolucion": 0, "otro": 0}
    assert g["con_votacion"] == 1 and g["pedidos_informe"] == 2
    assert g["embudo"]["etapas"] == {"presentado": 2, "dictamen": 1, "media_sancion": 1, "sancionado": 1, "promulgado": 0}
    assert g["pct_etapas"]["sancionado"] == 50.0
    assert g["unicameral"]["aprobado"] == 1
    # Con quién firma: proyecto 2 con B (PLRA) y 3 con C (ANR); el propio partido cuenta solo con otros
    assert g["firma_con"]["partidos"] == [{"partido": "ANR", "proyectos": 1}, {"partido": "PLRA", "proyectos": 1}]
    assert [x["id"] for x in g["firma_con"]["legisladores"]] == [11, 12]
    # Nadie tiene MINIMO_LEYES_MEDIANA proyectos de ley: no hay mediana
    assert g["mediana_camara"]["legisladores"] == 0 and g["mediana_camara"]["sancionado"] is None
    # Período 2025-26: solo 3 y 4
    p25 = next(p for p in d["periodos"] if p["clave"] == "100257")
    assert p25["todos"]["presentados"] == 2 and p25["general"]["presentados"] == 1 and p25["general"]["pedidos_informe"] == 1
    # Series: la suma de los tramos es el total del período, separada por alcance
    s = m["series"]["mes"]
    assert sum(sum(v) for k, v in s.items() if k != "tramos") == 4
    assert sum(s["ley_p"]) == 1
    # Legislador sin proyectos: archivo con todo en cero
    assert pl["13"]["datos"]["proyectos"] == [] and pl["13"]["csv"].count("\n") == 1
    # Por cámara: todos los proyectos de la cámara S
    assert len(pc["senado"]["proyectos"]) == 5


def test_mediana_de_la_camara():
    ps = []
    for lid, sancionados in (("1", 1), ("2", 3), ("3", 5)):
        for k in range(pr.MINIMO_LEYES_MEDIANA):
            et = ("presentado", "dictamen", "media_sancion", "sancionado") if k < sancionados else ("presentado",)
            ps.append(proyecto(int(lid) * 100 + k, "2024-01-10", "ley", [int(lid)], "en_tramite", et))
    L = {"senado": {x: {"partido": "ANR"} for x in "123"}}
    pl, _ = pr.calcular(ps, {}, L)
    m = next(p for p in pl["1"]["datos"]["periodos"] if p["clave"] == "mandato")["general"]
    assert m["mediana_camara"]["legisladores"] == 3
    assert m["mediana_camara"]["sancionado"] == statistics.median([20.0, 60.0, 100.0])


# --- Archivos del sitio ---

@pytest.fixture(scope="module")
def exportado(tmp_path_factory):
    destino = tmp_path_factory.mktemp("datos")
    subprocess.run([sys.executable, str(RAIZ / "pipeline" / "exportar_sitio.py"), "--destino", str(destino)],
                   check=True, capture_output=True)
    return destino


def test_proyectos_del_sitio_recalculados(exportado):
    """Los conteos por legislador cierran con silver/expedientes/: cada proyecto de ley, declaración o resolución
    firmado figura en su lista, y los pedidos de informe cuentan aparte."""
    if not (config.SILVER / "expedientes" / "expediente.csv").exists():
        pytest.skip("sin silver/expedientes/")
    with open(config.SILVER / "expedientes" / "expediente.csv", encoding="utf-8") as f:
        exps = {r["id_expediente"]: r for r in csv.DictReader(f)}
    firm = {}
    with open(config.SILVER / "expedientes" / "autor.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            firm.setdefault(r["id_autor"], set()).add(r["id_expediente"])
    revisados = 0
    for carpeta in config.CAMARAS.values():
        for d in (exportado / carpeta / "legisladores").iterdir():
            P = json.loads((d / "proyectos.json").read_text(encoding="utf-8"))
            mios = firm.get(d.name, set())
            esperados = {i for i in mios if pr.tipo_de(exps[i]["tipo"])[0]}
            assert {str(p["id"]) for p in P["proyectos"]} == esperados, d.name
            m = next(p for p in P["periodos"] if p["clave"] == "mandato")
            assert m["todos"]["presentados"] == len(esperados)
            assert m["todos"]["pedidos_informe"] == sum(exps[i]["tipo"] == pr.TIPO_PEDIDO for i in mios)
            assert m["general"]["presentados"] == sum(p["alcance"] == "general" for p in P["proyectos"])
            filas = list(csv.DictReader((d / "proyectos.csv").open(encoding="utf-8")))
            assert len(filas) == len(esperados) and list(filas[0].keys() if filas else pr.COLUMNAS_CSV) == pr.COLUMNAS_CSV
            assert "@" not in (d / "proyectos.json").read_text(encoding="utf-8")
            revisados += 1
    assert revisados > 100


def test_proyectos_camara(exportado):
    for carpeta, letra in (("senado", "S"), ("diputados", "D")):
        P = json.loads((exportado / carpeta / "proyectos.json").read_text(encoding="utf-8"))
        assert all(p["fecha"] >= "2023-07-01" for p in P["proyectos"])
        m = next(p for p in P["periodos"] if p["clave"] == "mandato")["todos"]
        assert m["presentados"] == len(P["proyectos"])
        e = m["embudo"]["etapas"]
        assert e["presentado"] >= e["dictamen"] >= e["media_sancion"] >= e["sancionado"] >= e["promulgado"]
        publicado = json.loads((config.SITE_DATOS / carpeta / "proyectos.json").read_text(encoding="utf-8"))
        assert publicado == P, f"{carpeta}/proyectos.json desactualizado: correr pipeline/exportar_sitio.py"


# --- Descarga y actualización (sesión falsa, sin red) ---

class SesionFalsa:
    def __init__(self, codigos=None):
        self.urls, self.codigos = [], codigos or {}

    def get(self, url, headers, timeout):
        assert "contacto:" in headers["User-Agent"]
        self.urls.append(url)
        i = int(url.rsplit("/", 1)[1])
        codigo = self.codigos.get(i, 200)

        class R:
            status_code = codigo
            text = pagina(135585) if codigo == 200 else "error"
        return R()


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BRONZE", tmp_path / "bronze")
    monkeypatch.setattr(config, "SILVER", tmp_path / "silver")
    monkeypatch.setattr(config, "CONTACTO", "prueba@example.org")
    monkeypatch.setattr(ed, "DELAY", 0)
    (tmp_path / "silver" / "expedientes").mkdir(parents=True)
    return tmp_path


def fila(estado, etapa="x"):
    return {"estado": estado, "etapa": etapa}


def test_descarga_sin_repetir_y_con_registro(entorno):
    s = SesionFalsa()
    listado = {1: fila("EN TRAMITE"), 2: fila("EN TRAMITE")}
    bajadas, estaban, errores = ed.descargar([1, 2], s, listado=listado)
    assert bajadas == [1, 2] and estaban == 0 and not errores
    assert ed.descargar([1, 2], s, listado=listado) == ([], 2, [])
    assert len(s.urls) == 2
    reg = ed.leer_registro()
    assert set(reg) == {1, 2} and reg[1]["archivo"] == "1.html" and reg[1]["estado"] == "EN TRAMITE"


def test_actualizar_solo_lo_que_cambio(entorno):
    s = SesionFalsa()
    ed.descargar([1, 2, 3], s, listado={1: fila("EN TRAMITE"), 2: fila("EN TRAMITE"), 3: fila("PUBLICADO")})
    nuevo = {1: fila("EN TRAMITE"), 2: fila("EN TRAMITE", "otra etapa"), 3: fila("PUBLICADO")}
    ids = ed.para_actualizar(nuevo, ed.leer_registro())
    assert ids == [2]
    ed.descargar(ids, s, listado=nuevo, version="2026-12-08")
    assert (ed.bronze_detalle() / "2_2026-12-08.html").exists() and (ed.bronze_detalle() / "2.html").exists()
    assert ed.pagina_vigente(2).name == "2_2026-12-08.html" and ed.pagina_vigente(1).name == "1.html"
    assert ed.para_actualizar(nuevo, ed.leer_registro()) == []
    # La misma versión del día no se vuelve a bajar
    n = len(s.urls)
    ed.descargar([2], s, listado=nuevo, version="2026-12-08")
    assert len(s.urls) == n


def test_403_corta(entorno):
    s = SesionFalsa({2: 403})
    with pytest.raises(ed.Bloqueado):
        ed.descargar([1, 2, 3], s, listado={})
    assert len(s.urls) == 2 and not (ed.bronze_detalle() / "3.html").exists()


def test_respuesta_que_no_es_expediente(entorno):
    s = SesionFalsa({2: 404})
    bajadas, _, errores = ed.descargar([1, 2], s)
    assert bajadas == [1] and errores == [(2, "HTTP 404")] and not (ed.bronze_detalle() / "2.html").exists()


def test_sin_contacto_no_hay_request(entorno, monkeypatch):
    monkeypatch.setattr(config, "CONTACTO", "")
    s = SesionFalsa()
    with pytest.raises(SystemExit):
        ed.descargar([1], s)
    assert s.urls == []


def test_tipos():
    assert pr.tipo_de("PROYECTO DE LEY") == ("ley", "Proyecto de ley")
    assert pr.tipo_de("JUICIO POLÍTICO ART. 225 C.N.") == ("otro", "Juicio político")
    assert pr.tipo_de("CITACIÓN E INTERPELACIÓN (Art., 193, 194 CN - Ley 164/93)") == ("otro", "Citación e interpelación")
    assert pr.tipo_de("RESOLUCIONES BICAMERALES - SIMPLE") == ("otro", "Resolución bicameral")
    assert pr.tipo_de(pr.TIPO_PEDIDO) == (None, "")


def test_juicio_politico_en_el_perfil(exportado):
    """Caso señalado por el responsable (01/12/2026): Raúl Benítez (101417) firmó la acusación en juicio político al
    presidente (D-2696185), aprobada en Diputados; la votación nominal registrada es la del Senado (109435, declara
    culpable y separa del cargo). Tiene que figurar en su lista, con esa votación."""
    if not (config.SILVER / "expedientes" / "expediente.csv").exists():
        pytest.skip("sin silver/expedientes/")
    P = json.loads((exportado / "diputados" / "legisladores" / "101417" / "proyectos.json").read_text(encoding="utf-8"))
    jp = next(p for p in P["proyectos"] if p["numero"] == "D-2696185")
    assert jp["tipo"] == "otro" and jp["subtipo"] == "Juicio político" and jp["estado"] == "aprobado"
    assert jp["votacion"]["camara"] == "senado" and jp["votacion"]["id"] == 109435
    assert any(p["tipo"] == "ley" and p["estado"] == "promulgado" for p in P["proyectos"])


def test_numero_con_espacio():
    """SILpy publica algunos números con un espacio («S- 2502767», en el título de la página y en el listado)."""
    html = pagina(135585).replace("Expediente: S-2401441", "Expediente: S- 2401441")
    assert ed.parsear(html, 135585, "S- 2401441")["numero"] == "S- 2401441"
    with pytest.raises(ed.ExpedienteInvalido):
        ed.parsear(html, 135585, "S-2401442")


def test_rechazo_sancionado_automaticamente():
    """«Resolución de Sanción Automática en 3T (Rechazo)»: lo que se sanciona es el rechazo de la revisora; el
    proyecto muere (24 casos al 01/12/2026, antes contados como sancionados)."""
    T = lambda tr, sub, res="": {"tramite": tr, "subetapa": sub, "resultado": res, "fecha": "2026-01-01"}
    tram = [T("Primer trámite constitucional", "Texto aprobado"),
            T("Segundo trámite constitucional", "Discusión Plenario", "RECHAZADO"),
            T("Tercer trámite constitucional", "Notificación de Sanción Automática (3T Rechazo)"),
            T("Tercer trámite constitucional", "Resolución de Sanción Automática en 3T (Rechazo)")]
    st = pr.estado_ley({"estado": "EN TRAMITE"}, tram, [])
    assert st["estado"] == "rechazado" and "sancionado" not in st["etapas"]
    # En cambio, (Modifica) sí es una sanción
    tram[-2:] = [T("Tercer trámite constitucional", "Resolución de Sanción Automática en 3T (Modifica)")]
    st = pr.estado_ley({"estado": "EN TRAMITE"}, tram, [])
    assert st["estado"] == "sancionado"
