"""Del aviso crudo al registro final, unión de duplicados e historial."""

import hashlib
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from . import clasificar as cl
from .texto import cierre_en_texto, fecha, norm

MODALIDADES = {"presencial": "Presencial", "remoto": "Remoto", "hibrido": "Híbrido"}
JORNADAS = {"tiempo_completo": "Tiempo completo", "medio_tiempo": "Medio tiempo",
            "pasantia": "Pasantía", "consultoria": "Consultoría"}


def _ms(d: Optional[datetime]) -> Optional[int]:
    return int(d.timestamp() * 1000) if d else None


def _iso(d: Optional[datetime]) -> Optional[str]:
    return d.isoformat(timespec="seconds") if d else None


CONFIDENCIAL = re.compile(r"confiden[ct]ial|importante empresa|empresa (?:importante|l[ií]der|reservada)|^(?:n/?a|-+)$", re.I)


def construir(a: Dict[str, Any], f: Dict[str, Any], ahora: datetime) -> Dict[str, Any]:
    tz, desc = ahora.tzinfo, a.get("description") or ""
    titulo = " ".join(a["title"].split())
    empresa = (a.get("company") or "").strip() or None
    if empresa and CONFIDENCIAL.search(empresa):
        empresa = None  # si no, todos los "confidencial" parecerían la misma empresa
    todo = f"{titulo}\n{desc}"
    remoto = bool(a.get("remote"))
    pub = fecha(a.get("published"), tz)
    if pub and pub > ahora:
        pub = ahora
    cierra = fecha(a.get("expires"), tz, fin_del_dia=True) or cierre_en_texto(desc, tz)
    # Un remoto internacional puede nombrar "Trinidad" o "La Paz" (México).
    depto, ciudad = (None, None) if f.get("remoto") else cl.lugar(a.get("location"), titulo, a["url"], desc)
    sal = a.get("salary") or cl.salario(todo)
    cat = cl.categoria(titulo)
    if cat == "otros" and len(desc) < 400:  # clasificados: el puesto está en el texto
        cat = cl.categoria(f"{desc} {a.get('location') or ''}")
    mod = cl.modalidad(f"{titulo} {a.get('location') or ''}", remoto) or cl.modalidad(desc)
    jor = cl.jornada(f"{a.get('jornada') or ''} {titulo}") or cl.jornada(desc)
    return {
        "id": "job_" + hashlib.sha1(a["url"].encode()).hexdigest()[:14],
        "title": titulo, "company": empresa, "description": desc[:6000],
        "category": cat, "category_label": cl.ETIQUETAS[cat],
        "department": depto, "city": ciudad,
        "location_label": ciudad or depto or ("Remoto" if mod == "remoto" else "Bolivia"),
        "modality": mod, "modality_label": MODALIDADES.get(mod),
        "job_type": jor, "job_type_label": JORNADAS.get(jor),
        "salary_min": sal["min"], "salary_max": sal["max"], "salary_currency": sal["currency"],
        "salary_label": cl.etiqueta_salario(sal),
        "published_at": _iso(pub), "published_at_ms": _ms(pub),
        "expires_at": _iso(cierra), "expires_at_ms": _ms(cierra),
        "url": a["url"], "sources": [{"id": f["id"], "name": f["nombre"], "url": a["url"]}],
        "alerts": cl.alertas(todo),
    }


def clave(j: Dict[str, Any]) -> Optional[str]:
    """Mismo puesto, misma empresa y misma ciudad. Sin empresa no se une nada:
    hay decenas de "Vendedor" en La Paz que son trabajos distintos."""
    if not j.get("company"):
        return None
    return "|".join(norm(j.get(k)) for k in ("title", "company", "city"))


def _fusionar(base: Dict[str, Any], otro: Dict[str, Any]) -> None:
    """Completa los huecos de base con otro y suma sus fuentes."""
    grupos = [("salary_min", "salary_max", "salary_currency", "salary_label"),
              ("expires_at", "expires_at_ms"), ("published_at", "published_at_ms"),
              ("modality", "modality_label"), ("job_type", "job_type_label")]
    for g in grupos:
        if base[g[0]] is None and otro[g[0]] is not None:
            base.update({k: otro[k] for k in g})
    if len(otro["description"]) > len(base["description"]):
        base["description"] = otro["description"]
    base["alerts"] = sorted(set(base["alerts"]) | set(otro["alerts"]))
    urls = {s["url"] for s in base["sources"]}
    base["sources"] += [s for s in otro["sources"] if s["url"] not in urls]


def actualizar(previos: List[Dict[str, Any]], vistos: List[Dict[str, Any]], tocadas: set,
               ahora: datetime, cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Cruza lo leído hoy con el historial.

    El historial manda: si un sitio se cae, sus avisos siguen en la app hasta
    que vencen. `tocadas` son URLs ya conocidas que siguen en el listado.
    """
    jobs = [dict(j, sources=list(j["sources"])) for j in previos]
    por_url = {s["url"]: j for j in jobs for s in j["sources"]}
    por_clave = {k: j for j in jobs if (k := clave(j))}
    marca = _iso(ahora)

    for u in tocadas:
        if u in por_url:
            por_url[u]["last_seen_at"] = marca

    for n in vistos:
        viejo = por_url.get(n["url"]) or por_clave.get(clave(n) or "")
        if viejo is None:
            n = dict(n, first_seen_at=marca, last_seen_at=marca)
            jobs.append(n)
            viejo = n
        elif viejo["url"] == n["url"]:
            # Mismo aviso releído: mandan los datos frescos.
            fuentes = viejo["sources"]
            viejo.update(n, id=viejo["id"], sources=fuentes, last_seen_at=marca)
        else:
            _fusionar(viejo, n)
            viejo["last_seen_at"] = marca
        for s in n["sources"]:
            por_url[s["url"]] = viejo
        if k := clave(viejo):
            por_clave.setdefault(k, viejo)

    return ordenar([j for j in (tiempo(j, ahora, cfg) for j in jobs) if j])


def tiempo(j: Dict[str, Any], ahora: datetime, cfg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Recalcula lo que depende de "ahora". None si ya hay que olvidarlo."""
    tz = ahora.tzinfo
    primera = fecha(j["first_seen_at"], tz)
    inicio = fecha(j.get("published_at"), tz) or primera
    limite = fecha(j.get("expires_at"), tz)
    corte = limite or inicio + timedelta(days=cfg.get("dias_sin_fecha_limite", 30))
    if ahora > corte + timedelta(days=cfg.get("dias_conservar_vencidos", 3)):
        return None
    j["is_active"] = ahora <= corte
    j["is_new"] = ahora - max(inicio, primera - timedelta(days=2)) <= timedelta(hours=cfg.get("horas_nuevo", 48))
    j["days_left"] = max(0, (limite.date() - ahora.date()).days) if limite else None
    j["deadline_label"] = (
        "Sin fecha límite" if limite is None else "Cerrado" if not j["is_active"]
        else "Cierra hoy" if j["days_left"] == 0 else "Cierra mañana" if j["days_left"] == 1
        else f"Cierra en {j['days_left']} días")
    dias = (ahora.date() - inicio.date()).days
    j["published_label"] = "Hoy" if dias <= 0 else "Ayer" if dias == 1 else f"Hace {dias} días"
    return j


def ordenar(jobs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(jobs, key=lambda j: (j["is_active"], j["published_at"] or j["first_seen_at"], j["id"]), reverse=True)
