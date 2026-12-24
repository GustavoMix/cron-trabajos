import asyncio
import contextlib
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

from main import correr
from trabajos import catalogo, clasificar as cl, fuentes
from trabajos.texto import cierre_en_texto, fecha

TZ = ZoneInfo("America/La_Paz")
AHORA = datetime(2026, 12, 24, 10, 0, tzinfo=TZ)
F = {"id": "x", "nombre": "X"}

AVISO = """<html><head><script type="application/ld+json">{"@context":"https://schema.org","@type":"JobPosting",
"title":"Contador Senior","hiringOrganization":{"name":"ACME"},"datePosted":"2026-12-23","validThrough":"2027-01-05",
"jobLocation":{"address":{"addressLocality":"El Alto","addressRegion":"La Paz"}},"employmentType":"FULL_TIME",
"description":"&lt;p&gt;Llevar libros&lt;/p&gt;","baseSalary":{"currency":"BOB","value":{"minValue":4000,"maxValue":5000}}}
</script></head><body><h1>x</h1></body></html>"""


class Interpretacion(unittest.TestCase):
    def test_fechas(self):
        self.assertEqual(fecha("24/12/2026", TZ).date().isoformat(), "2026-12-24")
        self.assertEqual(fecha("5 de enero de 2027", TZ).date().isoformat(), "2027-01-05")
        self.assertEqual(fecha("Wed, 23 Dec 2026 02:00:00 +0000", TZ).date().isoformat(), "2026-12-22")
        self.assertEqual(fecha("2026-12-24", TZ, fin_del_dia=True).hour, 23)
        self.assertIsNone(fecha("99/99/2026", TZ))
        self.assertIsNone(fecha("a convenir", TZ))
        hoy = datetime.now(TZ).date()
        self.assertEqual(fecha("Publicado hace 16 días", TZ).date(), hoy - timedelta(days=16))
        self.assertEqual(fecha("hace 5 minutos", TZ).date(), hoy)
        self.assertEqual(fecha("hace un mes", TZ).date(), hoy - timedelta(days=30))

    def test_cierre_solo_con_frase(self):
        self.assertEqual(cierre_en_texto("Fecha límite: 10/01/2027", TZ).day, 10)
        self.assertIsNone(cierre_en_texto("Fundada el 10/01/1990", TZ))

    def test_categoria(self):
        for titulo, esperado in {
            "Auxiliar Contable": "contabilidad", "Médico general": "salud", "Ejecutivo de Ventas": "ventas",
            "Desarrollador Backend": "tecnologia", "Asistente administrativa": "administracion",
            "Atención al Cliente": "atencion_cliente", "ASESOR/A INMOBILIARIO": "ventas", "Astronauta": "otros"}.items():
            self.assertEqual(cl.categoria(titulo), esperado, titulo)

    def test_lugar(self):
        self.assertEqual(cl.lugar("El Alto, La Paz"), ("La Paz", "El Alto"))
        self.assertEqual(cl.lugar(None, "Chofer en Santa Cruz"), ("Santa Cruz", "Santa Cruz de la Sierra"))
        self.assertEqual(cl.lugar("Lima"), (None, None))

    def test_salario(self):
        self.assertEqual(cl.salario("Sueldo Bs. 3.500 a 4.200"), {"min": 3500, "max": 4200, "currency": "BOB"})
        self.assertEqual(cl.salario("$us 800")["currency"], "USD")
        self.assertEqual(cl.salario("sin experiencia, sueldo 3.500 Bs. 60762186")["min"], 3500)
        self.assertIsNone(cl.salario("pasaje Bs 20")["min"])
        self.assertIsNone(cl.salario("llamar al 70012345")["min"])

    def test_alertas(self):
        self.assertTrue(cl.alertas("Debe realizar un depósito previo"))
        self.assertFalse(cl.alertas("Depósito de materiales, zona sur"))
        self.assertTrue(cl.alertas("SPA requiere señoritas 18-21 años"))
        self.assertFalse(cl.alertas("Se requiere señorita para secretaria con experiencia"))


class Lectura(unittest.TestCase):
    def test_jobposting(self):
        j = catalogo.construir(fuentes.leer_jobposting(AVISO, "https://a.bo/1"), F, AHORA)
        self.assertEqual((j["title"], j["company"], j["city"], j["description"]), ("Contador Senior", "ACME", "El Alto", "Llevar libros"))
        self.assertEqual((j["salary_label"], j["job_type"]), ("Bs 4.000 - 5.000", "tiempo_completo"))

    def test_remotos(self):
        self.assertTrue(fuentes.acepta_bolivia("Worldwide"))
        self.assertTrue(fuentes.acepta_bolivia("LATAM, Europe"))
        self.assertFalse(fuentes.acepta_bolivia("USA Only"))
        self.assertFalse(fuentes.acepta_bolivia(None))

    def test_feed(self):
        x = '<?xml version="1.0" encoding="UTF-8"?><rss><channel><item><title>Acme: Dev</title><link>https://a.com/1?utm_source=x</link><region>Anywhere</region></item></channel></rss>'
        self.assertEqual(fuentes.leer_feed(x)[0]["url"], "https://a.com/1")


    def test_varios_jobposting_no_se_adivina(self):
        otro = AVISO.replace("</head>", '<script type="application/ld+json">{"@type":"JobPosting","title":"Otro","url":"https://a.bo/2"}</script></head>')
        self.assertIsNone(fuentes.leer_jobposting(otro, "https://a.bo/9"))
        self.assertEqual(fuentes.leer_jobposting(otro, "https://a.bo/2")["title"], "Otro")

    def test_titulo_de(self):
        self.assertEqual(fuentes.titulo_de("NECESITO CHOFER para Vagoneta, 77491411 - 3728438"), "Necesito chofer para vagoneta")
        self.assertEqual(fuentes.titulo_de("77491411"), "")

    def test_empresa_confidencial(self):
        j = catalogo.construir({"title": "X", "company": "confidential", "url": "https://a.bo/trabajo/santa-cruz/x-1"}, F, AHORA)
        self.assertEqual((j["company"], j["department"]), (None, "Santa Cruz"))

    def test_campo_con_regex(self):
        h = '<div class="c"><h4>Chef</h4><p>del 23 de diciembre 2026 al 7 de enero 2027</p><a href="/?jobId=1">ver</a></div>'
        r = fuentes.leer_tarjetas(h, "https://a.bo/", {"tarjeta": ".c", "enlace": "a", "campos": {
            "title": "h4", "expires": {"css": "p", "regex": " al (.+)$"}}})[0]
        self.assertEqual((r["url"], fecha(r["expires"], TZ).date().isoformat()), ("https://a.bo/?jobId=1", "2027-01-07"))

    def test_tarjetas(self):
        h = '<div class="c"><a class="t" href="/x/1">Mesero</a><b>Sucre</b></div><div class="c">publicidad</div>'
        r = fuentes.leer_tarjetas(h, "https://a.bo/", {"tarjeta": ".c", "campos": {"title": ".t", "location": "b", "company": "i"}})
        self.assertEqual(r, [{"title": "Mesero", "location": "Sucre", "company": None, "url": "https://a.bo/x/1"}])

    def test_pais_manda_sobre_region(self):
        x = "<rss><channel><item><title>A: Dev</title><link>https://a.com/1</link><region>Anywhere in the World</region><country>Chile, Peru</country></item></channel></rss>"
        self.assertFalse(fuentes.acepta_bolivia(fuentes.leer_feed(x)[0]["location"]))


class Historial(unittest.TestCase):
    def job(self, url="https://a.bo/1", **k):
        return catalogo.construir({"title": "Chofer", "company": "ACME", "location": "La Paz", "url": url, **k}, F, AHORA)

    def test_une_duplicados_y_completa(self):
        r = catalogo.actualizar([], [self.job(), self.job("https://b.bo/9", expires="2026-12-30")], set(), AHORA, {})
        self.assertEqual((len(r), len(r[0]["sources"]), r[0]["deadline_label"]), (1, 2, "Cierra en 6 días"))

    def test_sin_empresa_no_une(self):
        r = catalogo.actualizar([], [self.job(company=None), self.job("https://b.bo/9", company=None)], set(), AHORA, {})
        self.assertEqual(len(r), 2)

    def test_sobrevive_caida_y_vence(self):
        r = catalogo.actualizar([], [self.job()], set(), AHORA, {})
        id_ = r[0]["id"]
        r = catalogo.actualizar(r, [], set(), AHORA + timedelta(days=10), {})
        self.assertEqual((r[0]["id"], r[0]["is_active"], r[0]["is_new"]), (id_, True, False))
        self.assertFalse(catalogo.actualizar(r, [], set(), AHORA + timedelta(days=31), {})[0]["is_active"])
        self.assertEqual(catalogo.actualizar(r, [], set(), AHORA + timedelta(days=40), {}), [])


class CorridaCompleta(unittest.TestCase):
    def test_punta_a_punta(self):
        pedidos = []

        def web(req):
            pedidos.append(str(req.url))
            if req.url.host == "roto.bo":
                return httpx.Response(403)
            return {
                "/robots.txt": httpx.Response(200, text="User-agent: *\nDisallow: /privado"),
                "/": httpx.Response(200, text='<a href="/empleo/1">a</a><a href="/empleo/1#b">b</a><a href="/otro">c</a>'),
                "/empleo/1": httpx.Response(200, text=AVISO)}.get(req.url.path, httpx.Response(404))

        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            conf, out = Path(d, "c.yaml"), Path(d, "data")
            conf.write_text(json.dumps({
                "settings": {"timezone": "America/La_Paz", "user_agent": "t", "pausa_segundos": 0},
                "sources": [
                    {"id": "a", "nombre": "A", "tipo": "html", "urls": ["https://a.bo/"], "enlace_regex": "/empleo/"},
                    {"id": "p", "nombre": "P", "tipo": "rss", "urls": ["https://a.bo/privado/feed"]},
                    {"id": "r", "nombre": "R", "tipo": "rss", "urls": ["https://roto.bo/feed"]}]}))
            for _ in range(2):
                self.assertEqual(asyncio.run(correr(conf, out, set(), httpx.MockTransport(web), AHORA)), 0)
            lite = json.loads((out / "trabajos_lite.json").read_text())
            estado = {e["id"]: e for e in json.loads((out / "estado_fuentes.json").read_text())["sources"]}
            self.assertEqual([j["title"] for j in lite["jobs"]], ["Contador Senior"])
            self.assertEqual([estado[k]["status"] for k in "apr"], ["ok", "bloqueada", "bloqueada"])
            self.assertEqual(estado["r"]["failures_in_a_row"], 2)
            self.assertEqual(sum(u.endswith("/empleo/1") for u in pedidos), 1)  # no relee lo conocido
            # Vencido: sale del catálogo, sigue en el listado y no se vuelve a bajar.
            for _ in range(2):
                asyncio.run(correr(conf, Path(d, "v"), {"a"}, httpx.MockTransport(web), AHORA + timedelta(days=60)))
            self.assertEqual(sum(u.endswith("/empleo/1") for u in pedidos), 2)
            self.assertEqual(json.loads(Path(d, "v", "trabajos.json").read_text())["jobs"], [])
            self.assertFalse(any("privado" in u for u in pedidos))
            self.assertEqual(asyncio.run(correr(conf, out, {"r"}, httpx.MockTransport(web), AHORA)), 1)
            self.assertEqual(len(json.loads((out / "trabajos.json").read_text())["jobs"]), 1)
            self.assertEqual(len(json.loads((out / "estado_fuentes.json").read_text())["sources"]), 3)


if __name__ == "__main__":
    unittest.main()
