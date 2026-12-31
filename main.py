"""Junta ofertas de trabajo para Bolivia y publica los JSON en data/.

    python main.py                       corrida completa
    python main.py --solo trabajopolis   prueba una fuente
"""

import argparse
import asyncio
import json
import os
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from trabajos import catalogo, fuentes, salida


async def correr(config: Path, out: Path, solo: set, transporte=None, ahora=None) -> int:
    conf = yaml.safe_load(config.read_text(encoding="utf-8"))
    cfg = conf["settings"]
    activas = [dict(f) for f in conf["sources"] if f.get("activa", True) and (not solo or f["id"] in solo)]
    if not activas:
        raise SystemExit("No hay fuentes que leer: revisá --solo y config/sources.yaml")
    ahora = ahora or datetime.now(ZoneInfo(cfg["timezone"]))
    marca = ahora.isoformat(timespec="seconds")

    # Si el historial está corrupto se corta acá, a propósito: seguir de largo
    # publicaría un catálogo casi vacío encima del bueno.
    ruta = out / "_interno" / "historial.json"
    historial = json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else {"jobs": [], "discarded": {}}
    previos, descartadas = historial["jobs"], historial["discarded"]
    conocidas = {s["url"] for j in previos for s in j["sources"]} | set(descartadas)
    ruta_estado = out / "estado_fuentes.json"
    anterior = {e["id"]: e for e in json.loads(ruta_estado.read_text(encoding="utf-8"))["sources"]} if ruta_estado.exists() else {}
    compartido: dict = {}
    turno = asyncio.Semaphore(cfg.get("fuentes_en_paralelo", 5))

    async def una(f):
        async with turno:
            t = time.monotonic()
            crudos, estado, error = [], "ok", None
            try:
                crudos = await fuentes.leer(f, cfg, conocidas, transporte, compartido)
            except fuentes.Bloqueado as e:
                estado, error = "bloqueada", str(e)
            except Exception as e:  # una fuente rota no debe voltear a las demás
                estado, error = "error", f"{type(e).__name__}: {e}"[:300]
            tocadas = {a["url"] for a in crudos if a.get("ya_conocida")}
            nuevos = [catalogo.construir(a, f, ahora) for a in crudos if not a.get("ya_conocida")]
            previo = anterior.get(f["id"], {})
            # Un sitio que responde pero trae mucho menos que siempre suele haber cambiado de diseño.
            normal = previo.get("jobs_usual") or len(crudos)
            baja = estado == "ok" and normal >= 10 and len(crudos) < normal * 0.4
            info = {
                "id": f["id"], "name": f["nombre"], "status": estado, "error": error,
                "jobs_seen": len(crudos), "jobs_read": len(nuevos), "seconds": round(time.monotonic() - t, 1),
                "jobs_usual": round(normal * 0.8 + len(crudos) * 0.2) if estado == "ok" else normal,
                "warning": f"Trajo {len(crudos)} avisos; lo normal son {normal}" if baja else None,
                "last_ok_at": marca if estado == "ok" else previo.get("last_ok_at"),
                "failures_in_a_row": 0 if estado == "ok" else previo.get("failures_in_a_row", 0) + 1}
            print(f"[{estado:>9}] {f['nombre']}: {len(crudos)} avisos, {len(nuevos)} leídos" + (f" — {error}" if error else ""))
            return tocadas, nuevos, info

    res = await asyncio.gather(*(una(f) for f in activas))
    jobs = catalogo.actualizar(previos, [n for r in res for n in r[1]], set().union(*(r[0] for r in res)), ahora, cfg,
                               frozenset(f["id"] for f in activas if f.get("completo")))
    jobs = catalogo.limitar(jobs, {f["id"]: f["max_vigentes"] for f in activas if f.get("max_vigentes")})
    # Los vencidos se olvidan, pero su URL se recuerda un tiempo: hay sitios que
    # los siguen listando y se bajarían de nuevo en cada corrida.
    vigentes = {s["url"] for j in jobs for s in j["sources"]}
    leidas_hoy = {n["url"] for r in res for n in r[1]}
    en_listado = set().union(*(r[0] for r in res)) | leidas_hoy
    limite = (ahora - timedelta(days=60)).date().isoformat()
    hoy = ahora.date().isoformat()
    descartadas = {u: d for u, d in descartadas.items() if d >= limite and u not in vigentes}
    descartadas |= {u: hoy for u in (en_listado | conocidas) - vigentes if u in en_listado or u not in historial["discarded"]}
    # Con --solo se conserva el estado de las fuentes que no se leyeron.
    leidas = {r[2]["id"]: r[2] for r in res}
    estado = [e for f in conf["sources"] if (e := leidas.get(f["id"]) or (anterior.get(f["id"]) if f.get("activa", True) else None))]
    salida.publicar(out, jobs, estado, ahora, dict(sorted(descartadas.items())))
    vigentes_n = sum(j["is_active"] for j in jobs)
    print(f"Total: {vigentes_n} trabajos vigentes")
    if ruta_resumen := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(ruta_resumen, "a", encoding="utf-8") as s:
            s.write(salida.resumen_md(vigentes_n, sum(j["is_active"] and j["is_new"] for j in jobs), estado))
    for e in estado:
        if problema := e["error"] or e.get("warning"):
            print(f"::warning title={e['name']}::{problema}")
    return 0 if any(e["status"] == "ok" for e in leidas.values()) else 1


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", type=Path, default=Path("config/sources.yaml"))
    p.add_argument("--out", type=Path, default=Path("data"))
    p.add_argument("--solo", default="", help="ids de fuentes separados por coma")
    a = p.parse_args()
    raise SystemExit(asyncio.run(correr(a.config, a.out, {x.strip() for x in a.solo.split(",") if x.strip()})))
