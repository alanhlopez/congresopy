"""Reintentos ante fallas pasajeras de SILpy (pipeline/red.py), con una sesión falsa y sin esperas reales."""
import pytest
import requests

import red


class R:
    def __init__(self, codigo):
        self.status_code = codigo


class SesionFalsa:
    """Devuelve (o lanza) las respuestas en orden y anota cada intento."""

    def __init__(self, *respuestas):
        self.respuestas, self.intentos = list(respuestas), []

    def _responder(self, metodo, url, kwargs):
        self.intentos.append((metodo, url, kwargs))
        r = self.respuestas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    def get(self, url, **kwargs):
        return self._responder("get", url, kwargs)

    def post(self, url, **kwargs):
        return self._responder("post", url, kwargs)


@pytest.fixture
def esperas(monkeypatch):
    dormidas = []
    monkeypatch.setattr(red.time, "sleep", dormidas.append)
    return dormidas


def test_timeout_y_despues_ok(esperas):
    s = SesionFalsa(requests.ReadTimeout("lento"), R(200))
    r = red.get(s, "https://x/listado", headers={"User-Agent": "u"}, timeout=60)
    assert r.status_code == 200 and len(s.intentos) == 2 and esperas == [60]
    assert s.intentos[1][2] == {"headers": {"User-Agent": "u"}, "timeout": 60}


def test_5xx_se_reintenta_y_conexion_tambien(esperas):
    s = SesionFalsa(R(502), requests.ConnectionError("caído"), R(200))
    assert red.get(s, "https://x").status_code == 200
    assert esperas == [60, 180]


def test_se_agotan_los_intentos_con_excepcion(esperas):
    s = SesionFalsa(*[requests.ConnectTimeout("no")] * 3)
    with pytest.raises(requests.ConnectTimeout):
        red.get(s, "https://x")
    assert len(s.intentos) == 3 and esperas == [60, 180]


def test_se_agotan_los_intentos_con_5xx_devuelve_la_ultima(esperas):
    s = SesionFalsa(R(503), R(503), R(504))
    assert red.get(s, "https://x").status_code == 504 and len(s.intentos) == 3


@pytest.mark.parametrize("codigo", [200, 403, 404, 400])
def test_no_se_reintenta(esperas, codigo):
    """Un 403 es SILpy pidiendo que paremos: nunca se reintenta. Un 404 o un 400 tampoco van a cambiar."""
    s = SesionFalsa(R(codigo))
    assert red.get(s, "https://x").status_code == codigo
    assert len(s.intentos) == 1 and esperas == []


def test_post_tambien_reintenta(esperas):
    s = SesionFalsa(requests.ReadTimeout("lento"), R(200))
    assert red.post(s, "https://x", data={"a": 1}, timeout=120).status_code == 200
    assert [i[0] for i in s.intentos] == ["post", "post"]
    assert s.intentos[0][2] == {"data": {"a": 1}, "timeout": 120}
