"""Escritura de los JSON que lee la app."""

import json
import os
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List

from .catalogo import JORNADAS, MODALIDADES
from .clasificar import ETIQUETAS, LUGARES

ESQUEMA = "1.0"
CAMPOS_LITE = (
    "id", "title", "company", "category", "category_label", "department", "city", "location_label",
    "modality", "modality_label", "job_type", "job_type_label", "salary_label", "published_at_ms",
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


def publicar(out: Path, jobs: List[Dict[str, Any]], estado: List[Dict[str, Any]], cuando: str,
             descartadas: Dict[str, str]) -> None:
    activos = [j for j in jobs if j["is_active"]]
    cabeza = {
        "schema_version": ESQUEMA, "generated_at": cuando,
        "summary": {
            "jobs_total": len(activos), "jobs_new": sum(j["is_new"] for j in activos),
            "jobs_remote": sum(j["modality"] == "remoto" for j in activos),
            "jobs_closing_soon": sum(j["days_left"] is not None and j["days_left"] <= 3 for j in activos),
            "sources_ok": sum(e["status"] == "ok" for e in estado), "sources_total": len(estado)},
        "filters": {
            "categories": _faceta(activos, "category", ETIQUETAS),
            "departments": [{"key": d, "label": d, "count": sum(j["department"] == d for j in activos)} for d in LUGARES],
            "modalities": _faceta(activos, "modality", MODALIDADES),
            "job_types": _faceta(activos, "job_type", JORNADAS)}}
    escribir(out / "trabajos.json", cabeza | {"jobs": activos})
    escribir(out / "trabajos_lite.json", cabeza | {"jobs": [{k: j[k] for k in CAMPOS_LITE} for j in activos]}, compacto=True)
    escribir(out / "estado_fuentes.json", {"generated_at": cuando, "sources": estado})
    escribir(out / "_interno" / "historial.json", {"generated_at": cuando, "discarded": descartadas, "jobs": jobs})
