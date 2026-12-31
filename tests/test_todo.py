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
from trabajos import catalogo, clasificar as cl, enriquecer as en, fuentes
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
            "Atención al Cliente": "atencion_cliente", "ASESOR/A INMOBILIARIO": "ventas", "Astronauta": "otros", "COCINEROS": "gastronomia",
            "Cajer@": "atencion_cliente", "Supervisor de ventas": "ventas", "SUPERVISORES": "administracion", "DOCENTES": "educacion",
            "SOPORTE DE TECNOLOGIA DE LA INFORMACION (TI)": "tecnologia", "Necesito peluquera(o)": "belleza"}.items():
            self.assertEqual(cl.categoria(titulo), esperado, titulo)

    def test_lugar(self):
        self.assertEqual(cl.lugar("El Alto, La Paz"), ("La Paz", "El Alto"))
        self.assertEqual(cl.lugar(None, "Chofer en Santa Cruz"), ("Santa Cruz", "Santa Cruz de la Sierra"))
        self.assertEqual(cl.lugar("Lima"), (None, None))

    def test_salario(self):
        self.assertEqual(cl.salario("Sueldo Bs. 3.500 a 4.200"), {"min": 3500, "max": 4200, "currency": "BOB"})
        self.assertEqual(cl.salario("$us 800")["currency"], "USD")
        self.assertEqual(cl.salario("sin experiencia, sueldo 3.500 Bs. 60762186")["min"], 3500)
        self.assertEqual(cl.salario("cama adentro, sueldo 3.030.- ref.: 79393183")["min"], 3030)
        self.assertEqual(cl.salario("con experiencia, 1.900 bs")["min"], 1900)
        self.assertIsNone(cl.salario("ventas por 15.000 unidades")["min"])
        self.assertIsNone(cl.salario("pasaje Bs 20")["min"])
        self.assertIsNone(cl.salario("llamar al 70012345")["min"])

    def test_alertas(self):
        self.assertTrue(cl.alertas("Debe realizar un depósito previo"))
        self.assertFalse(cl.alertas("Depósito de materiales, zona sur"))
        self.assertTrue(cl.alertas("SPA requiere señoritas 18-21 años"))
        self.assertFalse(cl.alertas("Se requiere señorita para secretaria con experiencia"))


    def test_categoria_por_descripcion(self):
        self.assertEqual(cl.categoria("Se requiere personal", "para atención de cafetería, zona sur"), "gastronomia")
        largo = "Empresa del rubro. " * 15
        self.assertEqual(cl.categoria("Pasante", largo + "hospital"), "otros")  # una mención suelta no alcanza
        self.assertEqual(cl.categoria("Pasante", largo + "contabilidad y facturación"), "contabilidad")

    def test_titulo(self):
        for crudo, bueno in {
            "SUPERVISOR DE TI - SUCRE": "Supervisor de TI - Sucre", "CAJERO(A)": "Cajero/a", "Cajer@": "Cajero/a",
            "🎓 ¡PASANTE CONTABLE!": "Pasante contable", "Key Account Manager (La Paz)": "Key Account Manager (La Paz)",
            "GERENTE EN POTOSÍ": "Gerente en Potosí", "ATENCION AL CLIENTE": "Atención al cliente",
            "ON - ANALISTA DE INFORMACION(CIO)": "Analista de información(CIO)", "EMPRESA ACME SRL": "Empresa acme SRL", "Ea - oficial de servicio (e)": "Oficial de servicio", "On-site Engineer": "On-site Engineer", "Contador": "Contador"}.items():
            self.assertEqual(en.titulo(crudo), bueno)
            self.assertEqual(en.titulo(bueno), bueno)

    def test_empresa(self):
        for cruda, buena in {"BANCO FORTALEZA S.A.": "Banco Fortaleza S.A.", "TIENDAS 3B": "Tiendas 3B", "AJE GROUP BOLIVIA": "AJE Group Bolivia",
                             "UNIVERSIDAD DE LA PAZ": "Universidad de La Paz", "BPO Center": "BPO Center", "COFAR": "COFAR", None: None}.items():
            self.assertEqual(en.empresa(cruda), buena)

    def test_titulo_generico(self):
        j = catalogo.construir({"title": "REQUERIMIENTO DE PERSONAL", "url": "https://a.bo/1", "description":
            "REQUERIMIENTO DE PERSONAL\nSe busca personal con ganas de formarse en el área de cocina."}, F, AHORA)
        self.assertEqual((j["title"], j["category"]), ("Se busca personal con ganas de formarse en el área de cocina", "gastronomia"))

    def test_experiencia(self):
        for texto, meses in {
            "Experiencia mínima de 2 años en ventas": 24, "Experiencia mínima de seis meses en caja": 6, "con o sin experiencia": 0,
            "Al menos 1 año de experiencia": 12, "Mayor de 21 años. Con experiencia": None, "Contar con experiencia en ventas": None,
            "Somos una empresa con 10 años de experiencia en el mercado": None, "3+ years of professional experience": 36,
            "No se requiere experiencia": 0}.items():
            self.assertEqual(en.experiencia(texto), meses, texto)

    def test_contacto(self):
        self.assertEqual(en.contacto("Cel.: 77400144 o rrhh@acme.com.bo"), {"phone": "59177400144", "email": "rrhh@acme.com.bo"})
        self.assertEqual(en.contacto("whatsapp +591 700-12345")["phone"], "59170012345")
        self.assertIsNone(en.contacto("NIT 1020304050 sueldo 7.000.000"))

    def test_marcas_y_resumen(self):
        t = "Vendedor\nEmpresa líder busca vendedor con licencia de conducir y manejo de Excel. Ofrecemos comisiones por venta. Cel 77400144"
        self.assertEqual(en.marcas(en.REQUISITOS, t), ["Licencia de conducir", "Excel"])
        self.assertEqual(en.marcas(en.BENEFICIOS, t), ["Comisiones"])
        self.assertNotIn("7740", en.resumen("Vendedor", t))
        self.assertIsNone(en.resumen("Vendedor", "Vendedor"))

    def test_enriquecer_dos_veces_da_lo_mismo(self):
        j = catalogo.construir({"title": "CHOFER(A)", "url": "https://a.bo/1", "description": "Con 2 años de experiencia, sueldo Bs 3.500\nComparte este trabajo\nOtro"}, F, AHORA)
        self.assertNotIn("Comparte", j["description"])
        self.assertEqual(en.enriquecer(json.loads(json.dumps(j))), j)


class Lectura(unittest.TestCase):
    def test_descripciones_del_listado(self):
        def pagina(titulo):
            item = {"@type": "ListItem", "item": {"@type": "JobPosting", "title": titulo, "description": "Línea 1\r\nLínea 2"}}
            return '<div class="c"><a href="/1">CHEF</a></div><script type="application/ld+json">' + json.dumps({"@type": "ItemList", "itemListElement": [item]}) + "</script>"
        f = {"tarjeta": ".c", "campos": {"title": "a"}, "descripcion_jsonld": True}
        self.assertEqual(fuentes.leer_tarjetas(pagina("Chef"), "https://a.bo/", f)[0]["description"], "Línea 1\nLínea 2")
        self.assertIsNone(fuentes.leer_tarjetas(pagina("Otro"), "https://a.bo/", f)[0]["description"])

    def test_h1_con_empresa_y_ciudad(self):
        p = fuentes.leer_pagina('<h1>Cajero · ACME · Montero</h1><div class="d">Texto</div><p>Relacionados</p>', "https://a.bo/1", ".d")
        self.assertEqual((p["title"], p["company"], p["location"], p["description"]), ("Cajero", "ACME", "Montero", "Texto"))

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


class Apis(unittest.TestCase):
    def leer(self, plataforma, cuerpo, codigo_robots=404, **f):
        self.pedidos = []

        def web(req):
            if req.url.path == "/robots.txt":
                return httpx.Response(codigo_robots, text="User-agent: *\nDisallow: /" if codigo_robots == 200 else "")
            self.pedidos.append(str(req.url))
            return httpx.Response(200, json=cuerpo)
        cfg = {"user_agent": "x", "pausa_api_segundos": 0}
        return asyncio.run(fuentes.leer({"id": "x", "nombre": "ACME", "tipo": "api", "remoto": True, "cuenta": "acme", "plataforma": plataforma, **f},
                                        cfg, set(), httpx.MockTransport(web)))

    def test_greenhouse(self):
        def j(titulo, lugar):
            return {"title": titulo, "absolute_url": f"https://g.io/{titulo}", "location": {"name": lugar}, "content": "&lt;p&gt;Hola &amp;amp; chau&lt;/p&gt;",
                    "first_published": "2025-01-02T10:00:00-05:00"}
        r = self.leer("greenhouse", {"jobs": [j("A", "Home based - Americas"), j("B", "Remote - US"), j("Join our Talent Community", "Global"),
                                              j("Latvian Linguist", "Worldwide"), j("Spanish to German Linguist", "Worldwide"), j("C (Europe)", "Global")]})
        self.assertEqual([a["title"] for a in r], ["A", "Spanish to German Linguist"])
        self.assertEqual((r[0]["company"], r[0]["description"], r[0]["en_tablero"], r[0]["remote"]), ("ACME", "Hola & chau", True, True))

    def test_lever_y_ashby_descartan_presencial(self):
        r = self.leer("lever", [{"text": t, "hostedUrl": f"https://l.co/{t}", "createdAt": 1763586043506, "workplaceType": w, "lists": [],
                                 "categories": {"location": "Cochabamba, Bolivia", "allLocations": ["Cochabamba, Bolivia"]}} for t, w in (("A", "remote"), ("B", "on-site"))])
        self.assertEqual([(a["title"], a["published"][:10]) for a in r], [("A", "2025-11-19")])
        r = self.leer("ashby", {"jobs": [{"title": "A", "jobUrl": "https://a.co/1", "location": "Chile", "secondaryLocations": [{"location": "Bolivia"}], "employmentType": "FullTime",
                                          "compensation": {"summaryComponents": [{"compensationType": "Salary", "interval": "1 YEAR", "currencyCode": "USD", "minValue": 24000, "maxValue": 36000}]}}]}, 401)
        self.assertEqual((r[0]["jornada"], r[0]["salary"]), ("Full Time", {"min": 2000, "max": 3000, "currency": "USD"}))

    def test_robots_que_prohibe_se_respeta(self):
        with self.assertRaises(fuentes.Bloqueado):
            self.leer("lever", [], 200)
        self.assertEqual(self.pedidos, [])

    def test_formato_cambiado(self):
        with self.assertRaisesRegex(ValueError, "formato"):
            self.leer("greenhouse", {"error": "x"})

    def test_acepta_bolivia(self):
        for t, si in {"Remote (Global)": 1, "LATAM; Mexico": 1, "Peru / Bolivia": 1, "Anywhere in the world": 1, "Anywhere, US": 0, "Anywhere in the United States": 0, "Remote": 0}.items():
            self.assertEqual(fuentes.acepta_bolivia(t), bool(si), t)

    def test_titulo_y_sueldo_de_remoto(self):
        def t(titulo):
            return catalogo.construir({"title": titulo, "url": "https://a.co/1", "remote": True}, {"id": "a", "nombre": "A", "remoto": True}, AHORA)["title"]
        self.assertEqual([t("Go Developer - Remote, Latin America"), t("1221 - Editor"), t("PPC Lead | Remote | LATAM Only | 811"), t("Remote Sales Lead")],
                         ["Go Developer", "Editor", "PPC Lead", "Remote Sales Lead"])
        self.assertEqual(cl.salario("USD 120,000 - 150,000"), {"min": 10000, "max": 12500, "currency": "USD"})
        self.assertEqual(en.experiencia("5-7+ years of professional software engineering experience"), 60)

    def test_tablero_vale_mientras_figure(self):
        cfg, f = {}, {"id": "a", "nombre": "A", "remoto": True}
        a = {"title": "Dev", "company": "A", "url": "https://a.co/1", "remote": True, "published": "2024-01-02", "en_tablero": True}
        r = catalogo.actualizar([], [catalogo.construir(a, f, AHORA)], set(), AHORA, cfg, frozenset({"a"}))
        self.assertTrue(r[0]["is_active"])
        r = catalogo.actualizar(r, [], set(), AHORA + timedelta(hours=30), cfg, frozenset({"a"}))
        self.assertFalse(r[0]["is_active"])
        self.assertEqual(catalogo.actualizar(r, [], set(), AHORA + timedelta(days=8), cfg), [])

    def test_limitar(self):
        jobs = [{"id": i, "sources": [{"id": s}]} for i, s in enumerate("aabaa")]
        self.assertEqual([j["id"] for j in catalogo.limitar(jobs, {"a": 3})], [0, 1, 2, 3])


class Historial(unittest.TestCase):
    def job(self, url="https://a.bo/1", **k):
        return catalogo.construir({"title": "Chofer", "company": "ACME", "location": "La Paz", "url": url, **k}, F, AHORA)

    def test_une_duplicados_y_completa(self):
        r = catalogo.actualizar([], [self.job(), self.job("https://b.bo/9", expires="2026-12-30")], set(), AHORA, {})
        self.assertEqual((len(r), len(r[0]["sources"]), r[0]["deadline_label"]), (1, 2, "Cierra en 6 días"))

    def test_sin_empresa_no_une(self):
        r = catalogo.actualizar([], [self.job(company=None), self.job("https://b.bo/9", company=None)], set(), AHORA, {})
        self.assertEqual(len(r), 2)

    def test_sin_lugar_no_une(self):
        r = catalogo.actualizar([], [self.job(location=None), self.job("https://b.bo/9", location=None)], set(), AHORA, {})
        self.assertEqual(len(r), 2)

    def test_mismo_texto_en_dos_sitios(self):
        d = "Buscamos chofer responsable para reparto en la ciudad. " * 6
        r = catalogo.actualizar([], [self.job(company=None, description=d), self.job("https://b.bo/9", company=None, description=d)], set(), AHORA, {})
        self.assertEqual((len(r), len(r[0]["sources"])), (1, 2))

    def test_aviso_retirado(self):
        r = catalogo.actualizar([], [self.job()], set(), AHORA, {})
        luego = AHORA + timedelta(days=2)
        self.assertTrue(catalogo.actualizar(r, [], {"https://a.bo/1"}, luego, {}, frozenset({"x"}))[0]["is_active"])
        r = catalogo.actualizar(r, [], set(), luego, {}, frozenset({"x"}))
        self.assertFalse(r[0]["is_active"])
        self.assertTrue(catalogo.actualizar(r, [], {"https://a.bo/1"}, luego, {}, frozenset({"x"}))[0]["is_active"])  # volvió a figurar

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
