# cron-trabajos

Junta ofertas de trabajo para Bolivia 5 veces al día con GitHub Actions y publica JSON listos para la app.

```
bolsas de empleo ──▶ leer ──▶ interpretar ──▶ unir duplicados ──▶ historial ──▶ data/*.json
```

Corre a las 06:23, 10:23, 14:23, 18:23 y 22:23 (hora de Bolivia). GitHub solo ejecuta el horario desde la
**rama por defecto** del repositorio. A mano: *Actions → Actualizar trabajos → Run workflow*.

## Archivos

| Archivo | Para qué |
|---|---|
| `data/trabajos_lite.json` | Lista de la app: solo los campos de una tarjeta |
| `data/trabajos.json` | Detalle: descripción, sueldo en números, todas las fuentes |
| `data/estadisticas.json` | Empleos por día, sueldo típico por rubro y empresas que más publican |
| `data/estado_fuentes.json` | Qué fuente respondió, cuál falló y por qué, y cuál trajo mucho menos que lo normal |
| `data/_interno/historial.json` | Memoria entre corridas; la app no lo usa |

Los campos están en [docs/FORMATO_JSON.md](docs/FORMATO_JSON.md).

## Fuentes

| Fuente | Qué se lee |
|---|---|
| Trabajito | Listado completo y cada aviso (hasta 350 nuevos por corrida) |
| TrabajAhora! | Listado nacional y de 13 ciudades. La descripción viene recortada por el sitio |
| Clasificados Los Tiempos | 4 páginas, sin los que ofrecen servicios. Son de Cochabamba |
| Trabajópolis | Solo los destacados de la portada: el resto pide verificación anti-robot |
| TopTrabajos | Avisos de Bolivia |
| Remotive, We Work Remotely | Remotos que aceptan gente en Bolivia |
| Computrabajo | Desactivada: rechaza a todos los bots |

El lector se identifica, respeta `robots.txt` y `Crawl-delay`, y si un sitio lo bloquea no insiste.

## Reglas

- **Si una fuente se cae, sus avisos no desaparecen.** Siguen hasta su fecha límite, o 30 días si no la dicen.
- **No se inventan datos.** Lo que el aviso no dice queda en `null`.
- **Los duplicados se unen** si coinciden puesto, empresa y lugar, o si es el mismo texto en el mismo lugar.
- **Lo retirado se quita.** Si un aviso deja de figurar por más de un día en un listado leído completo, se da por cerrado.
- **Las mejoras valen para atrás.** Rubro, experiencia, requisitos, contacto y resumen (`trabajos/enriquecer.py`) se
  recalculan en cada corrida para todo el catálogo, sin volver a bajar nada.
- **`alerts` marca avisos sospechosos** (piden depósito, inversión, etc.), pero no los borra. Es una ayuda por
  palabras clave: que un aviso no tenga alertas no garantiza que sea confiable.

## Uso local

```bash
pip install -r requirements.txt
python main.py                              # corrida completa
python main.py --solo trabajito --out /tmp/prueba
python -m unittest discover -s tests -t .
```

Para agregar un sitio, sumá un bloque en `config/sources.yaml`; ahí se explica cada tipo.
