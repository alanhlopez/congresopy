"""Requests a SILpy con reintentos ante fallas pasajeras del servidor.

SILpy a veces no responde (timeout al conectar el 17/11/2026, timeout de lectura el 27/11/2026 en el listado del
Senado) y eso tiraba abajo una corrida entera de GitHub Actions. Ante un timeout, un error de conexión o un HTTP
5xx se reintenta después de ESPERAS (60 s y 180 s): como mucho dos requests más, y solo de la que falló. Un 403
(SILpy pidiendo que paremos) o cualquier otra respuesta se devuelve tal cual, sin reintentar: lo decide quien
llama, normalmente con raise_for_status().
"""
import sys
import time

import requests

ESPERAS = (60, 180)
REINTENTABLES = frozenset({500, 502, 503, 504})


def pedir(sess, metodo: str, url: str, *, esperas=ESPERAS, **kwargs):
    """sess.get/sess.post(url, **kwargs), reintentando según ESPERAS. Si se agotan los intentos, devuelve la
    última respuesta 5xx o vuelve a lanzar la última excepción."""
    for espera in (*esperas, None):
        try:
            r = getattr(sess, metodo)(url, **kwargs)
        except (requests.ConnectionError, requests.Timeout) as e:
            if espera is None:
                raise
            motivo = type(e).__name__
        else:
            if r.status_code not in REINTENTABLES or espera is None:
                return r
            motivo = f"HTTP {r.status_code}"
        print(f"[RED] {motivo} en {url}: reintento en {espera} s", file=sys.stderr)
        time.sleep(espera)


def get(sess, url: str, **kwargs):
    return pedir(sess, "get", url, **kwargs)


def post(sess, url: str, **kwargs):
    return pedir(sess, "post", url, **kwargs)
