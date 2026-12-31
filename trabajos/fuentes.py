"""Lectura de las fuentes. Cada lector devuelve avisos crudos (dict)."""

import asyncio
import json
import re
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

from .apis import api
from .enriquecer import titulo_de
from .texto import limpiar_html, norm


class Bloqueado(Exception):
    """El sitio no nos deja: robots.txt, 401/403 o 429. No se insiste."""


class Cliente:
    """HTTP con pausas, reintentos y robots.txt. Uno por fuente."""

    def __init__(self, cfg: Dict[str, Any], transporte=None, compartido: Optional[Dict[str, Dict]] = None, es_api: bool = False):
        self.pausa = cfg.get("pausa_api_segundos", 1) if es_api else cfg.get("pausa_segundos", 1.5)
        self.es_api = es_api
        self.ua = cfg["user_agent"]
        self.http = httpx.AsyncClient(
            headers={"User-Agent": self.ua, "Accept-Language": "es-BO,es;q=0.9"},
            timeout=cfg.get("timeout_segundos", 20), follow_redirects=True, transport=transporte)
        # Varias fuentes pueden vivir en el mismo servidor: robots.txt se lee una vez
        # y los pedidos van de a uno, así la pausa vale para todas juntas.
        compartido = compartido if compartido is not None else {}
        self.robots: Dict[str, RobotFileParser] = compartido.setdefault("robots", {})
        self.candados: Dict[str, asyncio.Lock] = compartido.setdefault("candados", {})

    async def _permitido(self, url: str) -> bool:
        p = urlsplit(url)
        base = f"{p.scheme}://{p.netloc}"
        if base not in self.robots:
            rp = RobotFileParser()
            r = await self.http.get(base + "/robots.txt")
            # En una API pública, 401/403 en robots.txt es que ese archivo no existe
            # (RFC 9309, 2.3.1.3). En una página web se lee como un "no".
            if r.status_code in (401, 403) and not self.es_api or r.status_code >= 500:
                rp.disallow_all = True
            elif r.status_code >= 400:
                rp.allow_all = True
            else:
                rp.parse(r.text.splitlines())
                rp.modified()
            self.robots[base] = rp
            # Si el sitio pide ir más despacio (Crawl-delay), se le hace caso.
            self.pausa = max(self.pausa, float(rp.crawl_delay(self.ua) or 0)) if rp.mtime() else self.pausa
        return self.robots[base].can_fetch(self.ua, url)

    async def get(self, url: str, params=None) -> httpx.Response:
        async with self.candados.setdefault(urlsplit(url).netloc, asyncio.Lock()):
            return await self._get(url, params)

    async def _get(self, url: str, params=None) -> httpx.Response:
        if params:  # robots.txt también habla de parámetros
            url, params = str(httpx.URL(url, params=params)), None
        if not await self._permitido(url):
            raise Bloqueado("robots.txt no lo permite")
        for intento in range(3):
            await asyncio.sleep(self.pausa * (1 + 2 * intento))
            try:
                r = await self.http.get(url)
            except httpx.TransportError:
                if intento == 2:
                    raise
                continue
            if r.status_code in (401, 403, 429):
                raise Bloqueado(f"HTTP {r.status_code}")
            if r.status_code >= 500 and intento < 2:
                continue
            r.raise_for_status()
            return r
        raise AssertionError("inalcanzable")

    async def cerrar(self):
        await self.http.aclose()


def url_canonica(url: str) -> str:
    """Sin #fragmento ni parámetros de rastreo, para que un aviso sea una URL."""
    p = urlsplit(url)
    q = "&".join(x for x in p.query.split("&") if x and not re.match(r"(utm_|fbclid|gclid|ref=)", x))
    return urlunsplit((p.scheme, p.netloc.lower(), p.path, q, ""))


def _objetos(dato: Any):
    if isinstance(dato, list):
        for x in dato:
            yield from _objetos(x)
    elif isinstance(dato, dict):
        yield dato
        for k in ("@graph", "itemListElement", "item", "mainEntity"):
            if k in dato:
                yield from _objetos(dato[k])


def _uno(v: Any) -> Any:
    return v[0] if isinstance(v, list) and v else (None if v == [] else v)


def _num(v: Any) -> Optional[float]:
    try:
        return float(v) or None
    except (TypeError, ValueError):
        return None


def leer_jobposting(html: str, url: str) -> Optional[Dict[str, Any]]:
    """schema.org/JobPosting: el dato estructurado que se publica para Google.

    Si la página trae varios (el sitio lista otros empleos al pie), solo vale el
    que declara esta misma URL. Adivinar publicaría los datos de otro aviso.
    """
    avisos = []
    for s in BeautifulSoup(html, "html.parser").find_all("script", type="application/ld+json"):
        try:
            dato = json.loads(s.string or "", strict=False)
        except ValueError:
            continue
        for o in _objetos(dato):
            if "JobPosting" not in (o.get("@type") if isinstance(o.get("@type"), list) else [o.get("@type")]):
                continue
            avisos.append(o)
    if len(avisos) > 1:
        avisos = [o for o in avisos if url_canonica(str(o.get("url") or "")) == url]
    for o in avisos[:1]:
        org, loc = _uno(o.get("hiringOrganization")), _uno(o.get("jobLocation"))
        dire = loc.get("address") if isinstance(loc, dict) else loc
        if isinstance(dire, dict):
            dire = ", ".join(str(dire[k]) for k in ("addressLocality", "addressRegion") if dire.get(k))
        crudo = {
            "title": limpiar_html(o.get("title") or o.get("name")),
            "company": limpiar_html(org.get("name") if isinstance(org, dict) else org) or None,
            "description": limpiar_html(limpiar_html(o.get("description"))),
            "location": dire or None,
            "published": o.get("datePosted"),
            "expires": o.get("validThrough"),
            "jornada": " ".join(map(str, o["employmentType"])) if isinstance(o.get("employmentType"), list) else o.get("employmentType"),
            "remote": o.get("jobLocationType") == "TELECOMMUTE",
            "url": url,
        }
        sal = _uno(o.get("baseSalary"))
        if isinstance(sal, dict):
            val = sal.get("value")
            val = val if isinstance(val, dict) else {"value": val}
            piso = _num(val.get("minValue")) or _num(val.get("value"))
            if piso:
                crudo["salary"] = {"min": piso, "max": _num(val.get("maxValue")), "currency": sal.get("currency") or "BOB"}
        if crudo["title"]:
            return crudo
    return None


def leer_pagina(html: str, url: str, contenido: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Respaldo sin datos estructurados: h1 y cuerpo principal."""
    sopa = BeautifulSoup(html, "html.parser")
    h1 = sopa.find("h1")
    if not h1 or not h1.get_text(strip=True):
        return None
    for n in sopa(["nav", "header", "footer", "aside", "form"]):
        if h1 not in n.descendants:
            n.decompose()
    cuerpo = (contenido and sopa.select_one(contenido)) or sopa.find("article") or sopa.find("main") or sopa.body or sopa
    # Algunos sitios arman el h1 como "Puesto · Empresa · Ciudad".
    puesto, *resto = [x.strip() for x in h1.get_text(" ", strip=True).split(" · ")]
    empresa, lugar = resto if len(resto) == 2 else (None, None)
    if len(resto) not in (0, 2):
        puesto = " · ".join([puesto, *resto])
    return {"title": puesto, "company": empresa, "location": lugar, "description": limpiar_html(str(cuerpo)), "url": url}


def enlaces(html: str, base: str, patron: str) -> List[str]:
    vistos: Dict[str, None] = {}
    host = urlsplit(base).netloc
    for a in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        u = url_canonica(urljoin(base, a["href"].strip()))
        if urlsplit(u).netloc == host and re.search(patron, u):
            vistos[u] = None
    return list(vistos)


def _paginas(f: Dict[str, Any]) -> List[List[str]]:
    """Una lista de URLs por cada listado."""
    n = f.get("paginas", 1)
    return [[u.replace("{pagina}", str(i + 1)).replace("{pagina0}", str(i)) for i in range(n)]
            if "{pagina" in u else [u] for u in f["urls"]]


async def html(c: Cliente, f: Dict[str, Any], conocidas: set) -> List[Dict[str, Any]]:
    """Listado + detalle. Un aviso ya conocido no se vuelve a descargar."""
    urls: Dict[str, None] = {}
    maximo = f.get("max_detalles", 40)
    sin_leer = 0
    completo = True
    for listado in _paginas(f):
        for pagina in listado:
            if sin_leer >= maximo:
                completo = False
                break
            try:
                r = await c.get(pagina)
            except (Bloqueado, httpx.HTTPError):
                if not urls:
                    raise
                completo = False
                break  # con lo juntado alcanza para esta corrida
            hallados = [u for u in enlaces(r.text, str(r.url), f["enlace_regex"]) if u not in urls]
            if not hallados:
                break  # pasamos la última página
            urls.update(dict.fromkeys(hallados))
            sin_leer += sum(u not in conocidas for u in hallados)
        else:
            completo = completo and len(listado) == 1  # se acabaron las páginas pedidas, no el listado
    if not urls:
        raise ValueError("el listado no trajo ningún aviso (¿cambió la página?)")
    salida = [{"url": u, "ya_conocida": True} for u in urls if u in conocidas]
    fallas = 0
    nuevas = [u for u in urls if u not in conocidas][:maximo]
    for u in nuevas:
        try:
            cuerpo = (await c.get(u)).text
        except Bloqueado:
            if not salida:
                raise
            break  # nos cortaron a mitad de camino: vale lo leído hasta acá
        except httpx.HTTPError:
            fallas += 1
            continue
        crudo = leer_jobposting(cuerpo, u) or leer_pagina(cuerpo, u, f.get("contenido"))
        if crudo:
            salida.append(crudo)
        else:
            fallas += 1
    if nuevas and fallas == len(nuevas):
        raise ValueError("ningún aviso se pudo leer (¿cambió la página?)")
    f["completo"] = completo and bool(f.get("listado_completo"))
    return salida


def descripciones_del_listado(html_: str, titulos: List[str]) -> List[Optional[str]]:
    """Hay listados que publican cada aviso como JobPosting, en el mismo orden que las tarjetas.

    Se cruza por posición y se exige el mismo título: ante la duda, sin descripción.
    """
    for s in BeautifulSoup(html_, "html.parser").find_all("script", type="application/ld+json"):
        try:
            dato = json.loads(s.string or "", strict=False)
        except ValueError:
            continue
        items = [o for o in _objetos(dato) if o.get("@type") == "JobPosting"]
        if len(items) == len(titulos):
            return [limpiar_html(str(o.get("description") or "").replace("\n", "<br>")) if norm(o.get("title")) == norm(t) else None
                    for o, t in zip(items, titulos)]
    return [None] * len(titulos)


def leer_tarjetas(html_: str, base: str, f: Dict[str, Any]) -> List[Dict[str, Any]]:
    salida = []
    for n in BeautifulSoup(html_, "html.parser").select(f["tarjeta"]):
        a: Dict[str, Any] = {}
        for campo, regla in f["campos"].items():
            regla = regla if isinstance(regla, dict) else {"css": regla}
            nodo = n.select_one(regla["css"])
            valor = (limpiar_html(str(nodo)) if campo == "description" else nodo.get_text(" ", strip=True)) if nodo else None
            if valor and "regex" in regla:
                m = re.search(regla["regex"], valor)
                valor = m[1] if m else None
            a[campo] = valor
        enlace = n.select_one(f.get("enlace") or f["campos"]["title"])
        if f.get("titulo_desde_texto") and a.get("description"):
            a["title"] = titulo_de(a["description"]) or a["title"]
        if a.get("title") and enlace and enlace.get("href"):
            salida.append(dict(a, url=url_canonica(urljoin(base, enlace["href"]))))
    if f.get("descripcion_jsonld"):
        for a, d in zip(salida, descripciones_del_listado(html_, [a["title"] for a in salida])):
            a["description"] = d
    return salida


async def tarjetas(c: Cliente, f: Dict[str, Any], conocidas: set) -> List[Dict[str, Any]]:
    salida: Dict[str, Dict[str, Any]] = {}
    for listado in _paginas(f):
        for pagina in listado:
            try:
                r = await c.get(pagina)
            except (Bloqueado, httpx.HTTPError):
                if not salida:
                    raise
                break
            nuevas = [a for a in leer_tarjetas(r.text, str(r.url), f) if a["url"] not in salida]
            if not nuevas:
                break
            salida.update({a["url"]: a for a in nuevas})
    if not salida:
        raise ValueError("el listado no trajo ningún aviso (¿cambió la página?)")
    return list(salida.values())


def leer_feed(xml: str) -> List[Dict[str, Any]]:
    salida = []
    for it in ET.fromstring(xml.strip().encode("utf-8")).iter():
        if it.tag.split("}")[-1] not in ("item", "entry"):
            continue
        campos: Dict[str, str] = {}
        for h in it:
            campos.setdefault(h.tag.split("}")[-1], (h.text or h.get("href") or "").strip())
        titulo, enlace = limpiar_html(campos.get("title")), campos.get("link") or campos.get("guid")
        if titulo and enlace:
            salida.append({
                "title": titulo, "url": url_canonica(enlace),
                "description": limpiar_html(campos.get("encoded") or campos.get("description") or campos.get("content") or campos.get("summary")),
                "company": campos.get("company") or None, "jornada": (campos.get("type") or "").replace("_", " "),
                "location": campos.get("country") or campos.get("location") or campos.get("region") or None,
                "published": campos.get("pubDate") or campos.get("published") or campos.get("updated"),
                "expires": campos.get("expires_at")})
    return salida


async def rss(c: Cliente, f: Dict[str, Any], conocidas: set) -> List[Dict[str, Any]]:
    salida = []
    for u in f["urls"]:
        for a in leer_feed((await c.get(u)).text):
            if f["id"] == "weworkremotely" and ": " in a["title"]:
                a["company"], a["title"] = a["title"].split(": ", 1)
            salida.append(a)
    return salida


# Un remoto "solo EE. UU." no le sirve a alguien en Bolivia.
_ABIERTO = ("worldwide", "world wide", "anywhere", "global", "latam", "latin america", "south america", "americas", "latinoamerica", "bolivia")


def acepta_bolivia(ubicacion: Optional[str]) -> bool:
    # "Anywhere in the United States" no es cualquier lugar.
    t = re.sub(r"\banywhere (?:in (?!the world|latam|latin|south america|the americas)|usa?\b)", "", norm(ubicacion))
    return any(f" {x} " in f" {t} " for x in _ABIERTO)


LECTORES = {"html": html, "tarjetas": tarjetas, "rss": rss, "api": api}


async def leer(f: Dict[str, Any], cfg: Dict[str, Any], conocidas: set, transporte=None, compartido=None) -> List[Dict[str, Any]]:
    c = Cliente(cfg, transporte, compartido, f["tipo"] == "api")
    try:
        avisos = await LECTORES[f["tipo"]](c, f, conocidas)
    finally:
        await c.cerrar()
    def cumple(a, patron):
        return re.search(patron, f"{a['title']} {a.get('description') or ''}", re.I)

    avisos = [a for a in avisos if a.get("ya_conocida") or (
        cumple(a, f.get("incluir_regex", "")) and not (f.get("excluir_regex") and cumple(a, f["excluir_regex"])))]
    if f.get("remoto"):
        avisos = [dict(a, remote=True) for a in avisos if acepta_bolivia(a.get("location"))]
    return avisos
