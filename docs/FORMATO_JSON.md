# Formato para la app

```
https://raw.githubusercontent.com/GustavoMix/cron-trabajos/HEAD/data/trabajos_lite.json
https://raw.githubusercontent.com/GustavoMix/cron-trabajos/HEAD/data/trabajos.json
```

Con el repositorio privado esas URLs dan 404. No pongas un token dentro del APK: se puede extraer.

Las claves siempre están (`null` si no hay dato), las listas nunca son `null`, las fechas vienen en ISO-8601 y
en milisegundos, y todo lo que termina en `_label` está listo para mostrar.

```jsonc
{
  "schema_version": "1.0",
  "generated_at": "2026-12-24T06:23:40-04:00",
  "summary": { "jobs_total": 0, "jobs_new": 0, "jobs_remote": 0, "jobs_closing_soon": 0,
               "sources_ok": 0, "sources_total": 0 },
  "filters": {                      // { key, label, count }
    "categories": [], "departments": [], "modalities": [], "job_types": []
  },
  "jobs": []                        // vigentes, del más nuevo al más viejo
}
```

| Campo | Lite | Notas |
|---|---|---|
| `id` | sí | Estable entre corridas: sirve para favoritos y para no repetir notificaciones |
| `title`, `company` | sí | `company` es `null` si es confidencial |
| `category`, `category_label` | sí | `otros` si no se reconoce |
| `department`, `city`, `location_label` | sí | |
| `modality`, `modality_label` | sí | `presencial`, `remoto`, `hibrido` |
| `job_type`, `job_type_label` | sí | `tiempo_completo`, `medio_tiempo`, `pasantia`, `consultoria` |
| `salary_label` | sí | "Bs 4.000 - 5.000" o "Salario a convenir" |
| `salary_min`, `salary_max`, `salary_currency` | no | `BOB`, `USD`… No se sabe si es por mes, hora o año |
| `published_at_ms`, `published_label` | sí | `published_at` solo en el completo |
| `expires_at_ms`, `deadline_label`, `days_left` | sí | `expires_at` solo en el completo |
| `is_new` | sí | Publicado o encontrado en las últimas 48 h |
| `alerts` | sí | Textos de advertencia |
| `url` | sí | Aviso original. La app debe enlazarlo y nombrar la fuente |
| `description`, `sources` | no | Texto plano; `sources` es `[{ id, name, url }]` |
| `first_seen_at`, `last_seen_at`, `is_active` | no | |
