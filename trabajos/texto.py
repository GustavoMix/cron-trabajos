"""Utilidades de texto y fechas."""

import re
import unicodedata
from datetime import datetime, time, timedelta
from email.utils import parsedate_to_datetime
from typing import Any, Optional
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

MESES = {m: i for i, m in enumerate(
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split(), 1)}
MESES["setiembre"] = 9


def norm(texto: Any) -> str:
    """Minúsculas, sin acentos ni signos: para comparar, nunca para mostrar."""
    t = unicodedata.normalize("NFKD", str(texto or ""))
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def limpiar_html(valor: Any) -> str:
    """HTML a texto plano, conservando los saltos de línea entre bloques."""
    sopa = BeautifulSoup(str(valor or ""), "html.parser")
    for n in sopa(["script", "style", "noscript"]):
        n.decompose()
    for n in sopa.find_all(["br", "p", "li", "div", "h1", "h2", "h3", "h4", "tr"]):
        n.append("\n")
    lineas = (re.sub(r"\s+", " ", x).strip() for x in sopa.get_text().split("\n"))
    return "\n".join(x for x in lineas if x)


def fecha(valor: Any, tz: ZoneInfo, fin_del_dia: bool = False) -> Optional[datetime]:
    """Lee ISO-8601, RFC 822 (RSS), dd/mm/aaaa, "24 de diciembre de 2026" y "hace 3 días".

    Una fecha sin hora vale desde las 00:00, o hasta las 23:59 si es un cierre.
    """
    if not valor:
        return None
    s = str(valor).strip()
    if m := re.search(r"\bhace\s+(\d+|una?)\s+(minuto|hora|d[ií]a|semana|mes)", s, re.I):
        n = 1 if m[1].lower().startswith("un") else int(m[1])
        dias = {"d": 1, "s": 7}.get(m[2][0].lower(), 30 if m[2].lower() == "mes" else 0)
        return datetime.combine(datetime.now(tz).date() - timedelta(days=n * dias), time(0), tz)
    d, solo_dia = None, False
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        solo_dia = len(s) <= 10
    except ValueError:
        pass
    if d is None:
        try:
            d = parsedate_to_datetime(s)
        except (ValueError, TypeError, IndexError):
            d = None
    if d is None:
        solo_dia = True
        try:
            if m := re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b", s):
                d = datetime(int(m[3]), int(m[2]), int(m[1]))
            elif m := re.search(r"\b(\d{1,2})\s+(?:de\s+)?([a-z]+)\s+(?:de\s+|del\s+)?(\d{4})\b", s.lower()):
                if m[2] in MESES:
                    d = datetime(int(m[3]), MESES[m[2]], int(m[1]))
        except ValueError:
            d = None
    if d is None:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=tz)
    d = d.astimezone(tz)
    if solo_dia and fin_del_dia:
        d = datetime.combine(d.date(), time(23, 59), tz)
    return d


CIERRE = re.compile(
    r"(?:fecha\s+l[ií]mite|fecha\s+de\s+(?:cierre|vencimiento)|vence(?:\s+el)?|"
    r"hasta\s+el|plazo\s+de\s+(?:presentaci[oó]n|postulaci[oó]n))(.{0,60})", re.I | re.S)


def cierre_en_texto(texto: str, tz: ZoneInfo) -> Optional[datetime]:
    """Fecha límite escrita en la descripción, solo si una frase lo anuncia."""
    for m in CIERRE.finditer(texto or ""):
        if d := fecha(m[1], tz, fin_del_dia=True):
            return d
    return None
