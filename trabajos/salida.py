"""Escritura de los JSON que lee la app."""

import json
import os
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median
from typing import Any, Dict, List

from .catalogo import JORNADAS, MODALIDADES
from .clasificar import ETIQUETAS, LUGARES
from .texto import norm

ESQUEMA = "1.1"
CAMPOS_LITE = (
    "id", "title", "company", "category", "category_label", "department", "city", "location_label",
    "modality", "modality_label", "job_type", "job_type_label", "salary_label", "summary", "experience_months",
    "experience_label", "requirements", "benefits", "vacancies", "published_at_ms",
    "published_label", "expires_at_ms", "deadline_label", "days_left", "is_new", "alerts", "url")


def escribir(ruta: Path, dato: Any, compacto: bool = False) -> None:
    """Escribe a un temporal y renombra: nunca queda un JSON a medias."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(dato, ensure_ascii=False, **(
        {"separators": (",", ":")} if compacto else {"indent": 1})) + "\n", encoding="utf-8")
    os.replace(tmp, ruta)


def _faceta(jobs, campo, etiquetas) -> List[Dict[str, Any]]:
    n = Counter(j[campo] for j in jobs if j[campo])
    return [{"key": k, "label": etiquetas.get(k, k), "count": c} for k, c in n.most_common()]


def _empresas(jobs) -> List[Dict[str, Any]]:
    """Las que más publican. "ACME SRL" y "Acme S.R.L." cuentan juntas."""
    grupos: Dict[str, Counter] = defaultdict(Counter)
    for j in jobs:
        if j["company"] and j["modality"] != "remoto":  # interesan las de acá
            grupos[re.sub(r" (?:s ?r ?l|s ?a|ltda)$", "", norm(j["company"]))][j["company"]] += 1
    mayores = sorted(grupos.items(), key=lambda g: (-g[1].total(), g[0]))
    return [{"key": k, "label": n.most_common(1)[0][0], "count": n.total()} for k, n in mayores[:15] if n.total() > 1]


def _sueldos(jobs) -> List[Dict[str, Any]]:
    """Sueldo típico publicado por rubro, en bolivianos. Con menos de 3 avisos no se informa."""
    por: Dict[str, List[float]] = defaultdict(list)
    for j in jobs:
        if j["salary_currency"] == "BOB" and j["salary_min"]:
            por[j["category"]].append(j["salary_min"])
    return [{"key": k, "label": ETIQUETAS[k], "median_bob": round(median(v)), "count": len(v)}
            for k, v in sorted(por.items(), key=lambda x: -len(x[1])) if len(v) >= 3]


def estadisticas(ruta: Path, jobs, activos, ahora: datetime) -> Dict[str, Any]:
    """Un punto por día (el de la última corrida), hasta 90 días."""
    dias = json.loads(ruta.read_text(encoding="utf-8"))["days"] if ruta.exists() else []
    hoy = ahora.date().isoformat()
    dias = [d for d in dias if d["date"] != hoy and d["date"] >= (ahora - timedelta(days=90)).date().isoformat()]
    dias.append({"date": hoy, "active": len(activos), "found": sum(j["first_seen_at"][:10] == hoy for j in jobs)})
    return {"generated_at": ahora.isoformat(timespec="seconds"), "days": dias, "salaries": _sueldos(activos), "companies": _empresas(activos)}


def resumen_md(total: int, nuevos: int, estado: List[Dict[str, Any]]) -> str:
    """Tabla que se ve en la página de la corrida, en Actions."""
    filas = [f"| {e['name']} | {'✅' if e['status'] == 'ok' and not e.get('warning') else '⚠️'} | {e['jobs_seen']} | {e['jobs_read']} | "
             f"{e['seconds']} s | {(e['error'] or e.get('warning') or '').replace('|', '/')} |" for e in estado]
    return "\n".join([f"### {total} empleos vigentes, {nuevos} nuevos", "",
                      "| Fuente | | Avisos | Leídos | Tiempo | Detalle |", "|---|---|---|---|---|---|", *filas, ""])


def publicar(out: Path, jobs: List[Dict[str, Any]], estado: List[Dict[str, Any]], ahora: datetime,
             descartadas: Dict[str, str]) -> None:
    cuando = ahora.isoformat(timespec="seconds")
    activos = [j for j in jobs if j["is_active"]]
    stats = estadisticas(out / "estadisticas.json", jobs, activos, ahora)
    cabeza = {
        "schema_version": ESQUEMA, "generated_at": cuando,
        "summary": {
            "jobs_total": len(activos), "jobs_new": sum(j["is_new"] for j in activos),
            "jobs_remote": sum(j["modality"] == "remoto" for j in activos),
            "jobs_no_experience": sum(j["experience_months"] == 0 for j in activos),
            "jobs_closing_soon": sum(j["days_left"] is not None and j["days_left"] <= 3 for j in activos),
            "sources_ok": sum(e["status"] == "ok" for e in estado), "sources_total": len(estado)},
        "filters": {
            "categories": _faceta(activos, "category", ETIQUETAS),
            "departments": [{"key": d, "label": d, "count": sum(j["department"] == d for j in activos)} for d in LUGARES],
            "modalities": _faceta(activos, "modality", MODALIDADES),
            "job_types": _faceta(activos, "job_type", JORNADAS),
            "companies": stats["companies"]}}
    escribir(out / "trabajos.json", cabeza | {"jobs": activos})
    escribir(out / "trabajos_lite.json", cabeza | {"jobs": [{k: j[k] for k in CAMPOS_LITE} for j in activos]}, compacto=True)
    escribir(out / "estadisticas.json", stats)
    escribir(out / "estado_fuentes.json", {"generated_at": cuando, "sources": estado})
    escribir(out / "_interno" / "historial.json", {"generated_at": cuando, "discarded": descartadas, "jobs": jobs})
