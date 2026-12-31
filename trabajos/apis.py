"""APIs públicas de empleo: bolsas de trabajo remoto y tableros de empresas.

Greenhouse, Lever y Ashby son los sistemas donde las propias empresas cargan sus
vacantes; cada empresa publica las suyas en una dirección abierta. Cada adaptador
devuelve avisos crudos, igual que los demás lectores.
"""

import html
import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .texto import limpiar_html


def _dia(v: Any) -> Optional[str]:
    """Segundos o milisegundos desde 1970."""
    if not v:
        return None
    return datetime.fromtimestamp(v / 1000 if v > 1e11 else v, timezone.utc).isoformat()


def sueldo(piso: Any, techo: Any, moneda: Optional[str], periodo: str = "") -> Optional[Dict[str, Any]]:
    """En dólares y por mes, como el resto del catálogo. Por hora no se convierte: dependería de cuántas."""
    div = 12 if re.search(r"year|annual", periodo or "", re.I) else 1 if re.search(r"month", periodo or "", re.I) else 0
    if not piso or not div or (moneda or "").upper() != "USD":
        return None
    a, b = round(piso / div), round(techo / div) if techo else None
    return {"min": a, "max": b if b and b > a else None, "currency": "USD"} if a >= 150 else None


async def greenhouse(c, f) -> List[Dict[str, Any]]:
    d = (await c.get(f"https://boards-api.greenhouse.io/v1/boards/{f['cuenta']}/jobs", {"content": "true"})).json()
    return [{"title": j["title"], "url": j["absolute_url"], "location": (j.get("location") or {}).get("name"),
             "description": limpiar_html(html.unescape(j.get("content") or "")), "published": j.get("first_published"),
             "expires": j.get("application_deadline")} for j in d["jobs"]]


async def lever(c, f) -> List[Dict[str, Any]]:
    d = (await c.get(f"https://api.lever.co/v0/postings/{f['cuenta']}", {"mode": "json"})).json()
    salida = []
    for j in d:
        k, r = j.get("categories") or {}, j.get("salaryRange") or {}
        partes = [j.get("description")] + [f"<h3>{x['text']}</h3><ul>{x['content']}</ul>" for x in j.get("lists") or []] + [j.get("additional")]
        salida.append({"title": j["text"], "url": j["hostedUrl"], "description": limpiar_html("<br>".join(filter(None, partes))),
                       "location": " / ".join(dict.fromkeys(filter(None, [k.get("location"), *(k.get("allLocations") or [])]))),
                       "jornada": k.get("commitment"), "published": _dia(j.get("createdAt")), "no_remoto": j.get("workplaceType") in ("on-site", "onsite", "hybrid"),
                       "salary": sueldo(r.get("min"), r.get("max"), r.get("currency"), r.get("interval") or "")})
    return salida


async def ashby(c, f) -> List[Dict[str, Any]]:
    d = (await c.get(f"https://api.ashbyhq.com/posting-api/job-board/{f['cuenta']}", {"includeCompensation": "true"})).json()
    salida = []
    for j in d["jobs"]:
        if not j.get("isListed", True):
            continue
        pagos = [x for x in (j.get("compensation") or {}).get("summaryComponents") or [] if x.get("compensationType") == "Salary"]
        p = pagos[0] if len(pagos) == 1 else {}
        salida.append({"title": j["title"], "url": j["jobUrl"], "description": limpiar_html(j.get("descriptionHtml")),
                       "location": " / ".join(filter(None, [j.get("location"), *(x.get("location") for x in j.get("secondaryLocations") or [])])),
                       "jornada": re.sub(r"(?<=[a-z])(?=[A-Z])", " ", j.get("employmentType") or ""), "published": j.get("publishedAt"),
                       "no_remoto": j.get("workplaceType") in ("OnSite", "Hybrid"),
                       "salary": sueldo(p.get("minValue"), p.get("maxValue"), p.get("currencyCode"), p.get("interval") or "")})
    return salida


async def himalayas(c, f) -> List[Dict[str, Any]]:
    salida = []
    for p in range(1, f.get("paginas", 10) + 1):
        d = (await c.get("https://himalayas.app/jobs/api/search", {"country": "BO", "sort": "recent", "page": p})).json()
        salida += [{"title": j["title"], "company": j["companyName"], "url": j["guid"], "description": limpiar_html(j["description"]),
                    # Lista vacía = sin restricción de país.
                    "location": " / ".join(j.get("locationRestrictions") or ["Worldwide"]), "jornada": j.get("employmentType"),
                    "published": _dia(j.get("pubDate")), "expires": _dia(j.get("expiryDate")),
                    "salary": sueldo(j.get("minSalary"), j.get("maxSalary"), j.get("currency"), j.get("salaryPeriod") or "")} for j in d["jobs"]]
        if not d["jobs"]:
            break
    return salida


async def jobicy(c, f) -> List[Dict[str, Any]]:
    d = (await c.get("https://jobicy.com/api/v2/remote-jobs", {"count": 100, "geo": "latam"})).json()
    return [{"title": html.unescape(j["jobTitle"]), "company": html.unescape(j["companyName"]), "url": j["url"], "location": j.get("jobGeo"),
             "description": limpiar_html(j.get("jobDescription")), "jornada": " ".join(j.get("jobType") or []), "published": j.get("pubDate"),
             "expires": j.get("expiryDate"), "salary": sueldo(j.get("salaryMin"), j.get("salaryMax"), j.get("salaryCurrency"), j.get("salaryPeriod") or "")}
            for j in d["jobs"]]


async def remoteok(c, f) -> List[Dict[str, Any]]:
    # El primer elemento son los términos: enlazar a Remote OK y nombrarla como fuente. Las apps hacen las dos cosas.
    d = (await c.get("https://remoteok.com/api")).json()
    return [{"title": html.unescape(j["position"]), "company": html.unescape(j.get("company") or ""), "url": j["url"], "location": j.get("location"),
             "description": limpiar_html(j.get("description")), "published": j.get("date"),
             "salary": sueldo(j.get("salary_min"), j.get("salary_max"), "USD", "year")} for j in d if j.get("position")]


async def workingnomads(c, f) -> List[Dict[str, Any]]:
    d = (await c.get("https://www.workingnomads.com/api/exposed_jobs/")).json()
    return [{"title": j["title"], "company": j["company_name"], "url": j["url"], "location": j.get("location"),
             "description": limpiar_html(j.get("description")), "published": j.get("pub_date")} for j in d]


async def getonbrd(c, f) -> List[Dict[str, Any]]:
    salida = []
    for p in range(1, f.get("paginas", 3) + 1):
        d = (await c.get("https://www.getonbrd.com/api/v0/search/jobs",
                         {"query": "", "remote": "true", "per_page": 100, "page": p, "expand": '["company"]'})).json()
        for x in d["data"]:
            j = x["attributes"]
            if j.get("remote_modality") != "fully_remote":  # "remote_local" exige vivir en el país
                continue
            salida.append({"title": j["title"], "company": (((j.get("company") or {}).get("data") or {}).get("attributes") or {}).get("name"),
                           "url": x["links"]["public_url"], "location": " / ".join(filter(None, [j.get("remote_zone")])) or "Worldwide",
                           "description": limpiar_html("<br>".join(filter(None, (j.get(k) for k in ("description", "functions", "desirable", "benefits"))))),
                           "published": _dia(j.get("published_at")), "salary": sueldo(j.get("min_salary"), j.get("max_salary"), "USD", "month")})
        if p >= (d.get("meta") or {}).get("total_pages", 1):
            break
    return salida


_PUESTO = re.compile(r"engineer|developer|designer|manager|scientist|analyst|architect|devops|\bsre\b|writer|marketer|support|researcher|lead\b|programmer|full.?stack", re.I)


async def hackernews(c, f) -> List[Dict[str, Any]]:
    """Hilo mensual "Who is hiring?": "Empresa | Puesto | REMOTE (Worldwide) | ..."."""
    q = (await c.get("https://hn.algolia.com/api/v1/search_by_date", {"tags": "story,author_whoishiring", "hitsPerPage": 6})).json()["hits"]
    hilo = next(h["objectID"] for h in q if "Who is hiring" in h["title"])
    d = (await c.get("https://hn.algolia.com/api/v1/search",
                     {"tags": f"comment,story_{hilo}", "numericFilters": f"parent_id={hilo}", "hitsPerPage": 1000})).json()["hits"]
    salida = []
    for h in d:
        texto = limpiar_html(re.sub(r"<p>", "<br>", h.get("comment_text") or ""))
        partes = [x.strip(" -–") for x in texto.split("\n")[0].split("|")]
        puesto = next((x for x in partes[1:] if _PUESTO.search(x) and len(x) < 110), None)
        remoto = [x for x in partes if re.search(r"\bremote\b", x, re.I)]
        if len(partes) < 3 or not puesto or not remoto or len(partes[0]) > 70:
            continue
        salida.append({"title": puesto, "company": re.sub(r"\s*\((?:https?:|www\.).*?\)|\s*https?:\S+", "", partes[0]).strip(), "location": remoto[0],
                       "url": f"https://news.ycombinator.com/item?id={h['objectID']}", "description": texto, "published": h.get("created_at")})
    return salida


ADAPTADORES = {x.__name__: x for x in (greenhouse, lever, ashby, himalayas, jobicy, remoteok, workingnomads, getonbrd, hackernews)}
# Tableros completos de una empresa: si un aviso ya no figura, lo cerró.
EMPRESAS = {"greenhouse", "lever", "ashby"}


# No son vacantes: juntan currículums para más adelante.
_BOLSA_CV = re.compile(r"talent (?:network|community|pool)|(?:general|open|spontaneous|future) (?:application|opportunit)|don.t see", re.I)


_IDIOMAS = re.compile(r"\b(?:arabic|armenian|basque|bengali|bosnian|bulgarian|burmese|catalan|chinese|croatian|czech|danish|dutch|estonian|farsi|finnish|french|georgian|german|greek"
                      r"|hebrew|hindi|hungarian|icelandic|indonesian|italian|japanese|kazakh|khmer|korean|kyrgyz|lao|latvian|lithuanian|malay|malayalam|maltese|mandarin|marathi|nepali"
                      r"|norwegian|odia|persian|polish|punjabi|romanian|russian|sanskrit|serbian|sinhala|slovak|slovenian|somali|swahili|swedish|tagalog|tamil|telugu|thai|turkish|twi"
                      r"|ukrainian|urdu|uzbek|vietnamese|zulu)\b", re.I)
# El título a veces pide una región que la ubicación no aclara.
_OTRA_REGION = re.compile(r"[(\[]\s*(?:europe|emea|apac|asia|us|usa|uk|canada|india|philippines)(?: only)?\s*[)\]]", re.I)


def sirve(titulo: str) -> bool:
    if _BOLSA_CV.search(titulo) or _OTRA_REGION.search(titulo):
        return False
    return not _IDIOMAS.search(titulo) or bool(re.search(r"spanish|espa[ñn]ol|portuguese", titulo, re.I))


async def api(c, f: Dict[str, Any], conocidas: set) -> List[Dict[str, Any]]:
    try:
        avisos = await ADAPTADORES[f["plataforma"]](c, f)
    except (KeyError, TypeError, json.JSONDecodeError) as e:
        raise ValueError(f"la respuesta cambió de formato ({type(e).__name__}: {e})")
    f["completo"] = f["plataforma"] in EMPRESAS
    for a in avisos:
        if f["completo"]:
            a["company"], a["en_tablero"] = f["nombre"], True
    return [a for a in avisos if a["title"] and not a.pop("no_remoto", False) and sirve(a["title"])]
