"""Mejora un registro ya armado: título legible, rubro, experiencia, requisitos, contacto y resumen.

Se aplica en cada corrida también a lo ya guardado: al mejorar una regla se
corrige todo el catálogo sin volver a bajar ningún aviso. Por eso cada función
debe dar lo mismo si se aplica dos veces.
"""

import re
import unicodedata
from typing import Any, Dict, List, Optional

from . import clasificar as cl
from .texto import norm

SIGLAS = {norm(x): x for x in (
    "KAM TI IT TIC CIO CEO CFO CTO COO SAP CRM ERP SEO SQL QA UX UI BI RRHH POS SRL S.R.L. S.A. ONG B2B B2C SIN AFP CV GPS CNC HVAC SMS "
    "SAFCO ISO HSE SSO SEDES API PYME II III IV").split() if x not in ("SIN",)} | {"iphone": "iPhone", "youtube": "YouTube"}
PROPIOS = {norm(c): c for cs in cl.LUGARES.values() for c in cs} | {"bolivia": "Bolivia", "excel": "Excel", "autocad": "AutoCAD"}
_PROPIOS = sorted(PROPIOS.items(), key=lambda x: -len(x[0]))


def _sin_emojis(t: str) -> str:
    return "".join(c for c in t if unicodedata.category(c) not in ("So", "Sk", "Cs", "Co", "Cn", "Cf") and not 0xFE00 <= ord(c) <= 0xFE0F)


def _patron(nombre: str) -> str:
    """Encuentra "potosi" y "Potosí" por igual."""
    return "".join({"a": "[aá]", "e": "[eé]", "i": "[ií]", "o": "[oó]", "u": "[uú]", " ": r"\s+"}.get(c, re.escape(c)) for c in nombre)


_RE_PROPIOS = [(re.compile(rf"\b{_patron(n)}\b", re.I), c) for n, c in _PROPIOS]


_TILDES = {norm(p): p for p in (
    "médico médica técnico técnica logística área áreas prácticas líder almacén tecnología tecnologías mecánico mecánica electromecánico eléctrico "
    "eléctrica gráfico gráfica básico público pública crédito créditos auditoría contaduría ingeniería asesoría pasantía categoría informática "
    "jurídico jurídica clínica farmacéutico farmacéutica bioquímico bioquímica química químico alimentaria tráfico mercadería cafetería librería "
    "panadería pastelería lavandería telefónica electrónica electrónico odontólogo psicólogo agrónomo topógrafo diseño niñera señorita señoritas").split()}


def _con_tilde(palabra: str) -> str:
    """En mayúsculas se suelen omitir las tildes: "ATENCION" es "atención"."""
    def cambio(m):
        p = m[0]
        return _TILDES.get(norm(p)) or re.sub(r"([cs])ion$", r"\1ión", p)
    return re.sub(r"[^\W\d_]+", cambio, palabra)


def _palabra(p: str) -> str:
    return re.sub(r"[^\W_][\w.&]*", lambda m: SIGLAS.get(norm(m[0])) or _con_tilde(m[0].lower()), p)


def titulo(t: str) -> str:
    """"SUPERVISOR DE TI - SUCRE" pasa a "Supervisor de TI - Sucre". Lo que ya está bien no se toca."""
    t = re.sub(r"\s+", " ", _sin_emojis(t)).strip(" .,;:-–|*¡!")
    letras = [c for c in t if c.isalpha()]
    if not letras:
        return t
    if sum(c.isupper() for c in letras) / len(letras) > 0.6 and len(letras) > 4:
        t = " ".join(_palabra(p) for p in t.split(" "))
        for patron, nombre in _RE_PROPIOS:
            t = patron.sub(nombre, t)
    # Códigos internos: la sucursal adelante ("SC - Oficial") y "(e)" de encargado atrás.
    t = re.sub(r"^(?:LP|EA|SCZ?|CB|CBBA|OR|ON|PT|TJ|BN|CH|PD)(?: - ?| ?- )(?=\w{4})", "", t, flags=re.I)
    t = re.sub(r"\s*\(e\)$", "", t, flags=re.I)
    # "Cajer@" y "Cajero (a)" se leen mejor igual en todos lados.
    t = re.sub(r"(\w)@(?=\W|$)", r"\1o/a", t)
    t = re.sub(r"\s*\((as?|os?|es)\)", lambda m: "/" + m[1].lower(), t, flags=re.I)
    return t[:1].upper() + t[1:]


def empresa(e: Optional[str]) -> Optional[str]:
    """"BANCO FORTALEZA S.A." pasa a "Banco Fortaleza S.A."; las siglas cortas quedan."""
    if not e or not e.isupper() or len(e) < 6:
        return e
    menores = {"DE", "DEL", "LA", "LAS", "LOS", "EL", "Y", "E", "EN", "PARA"}
    r = " ".join(
        p.lower() if i and p in menores else p if len(p) <= 3 and p not in menores or "." in p.rstrip(".") or re.search(r"\d", p) else p.capitalize()
        for i, p in enumerate(e.split()))
    for patron, nombre in _RE_PROPIOS:
        r = patron.sub(nombre, r)
    return r


GENERICO = re.compile(r"^(?:urgente\W*)?(?:requerimiento|contrataci[oó]n|b[uú]squeda|convocatoria|oferta|oportunidad|se (?:busca|requiere|necesita))"
                      r"(?: (?:de|para|laboral|personal|trabajo|empleo|vacantes?))*$", re.I)


def titulo_de(texto: str) -> str:
    """Primera frase del aviso, sin teléfonos y con un largo de título."""
    t = re.split(r"\.\s|\n|\b(?:cel|telf?|ref|whatsapp|wsp|informes|interesad\w+)\b", texto, maxsplit=1, flags=re.I)[0]
    t = re.split(r"\s*[-–(,]*\s*\d{7,}", t)[0].strip(" ,.;:-")
    if len(t) > 90:
        t = t[:90].rsplit(" ", 1)[0].rstrip(" ,.;:-") + "…"
    if len(t) < 12:
        return ""
    t = t.lower()
    for patron, nombre in _RE_PROPIOS:
        t = patron.sub(nombre, t)
    return t[:1].upper() + t[1:]


# Lo que sigue al aviso en la página del sitio no es parte del aviso.
_COLA = re.compile(r"\n(?:Comparte este trabajo|Trabajos relacionados|Empleos similares|Explora más empleos)\b.*", re.S)


def descripcion(d: str) -> str:
    return _COLA.sub("", d or "").strip()


_NUM = {"un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6}
_N = r"(\d{1,2}|un[ao]?|dos|tres|cuatro|cinco|seis)\s*\+?\s*(?:\([^)]{1,10}\)\s*)?(?:o m[aá]s\s+)?(a[ñn]o|mes|year)\w*"
_SIN_EXP = re.compile(r"\b(?:con o |c/)?sin (?:necesidad de )?experiencia|\bc/s experiencia|no (?:se )?(?:requiere|necesita|es necesari[ao])[^.\n]{0,20}experiencia"
                      r"|experiencia no (?:es )?(?:necesaria|requerida|indispensable)|no experience (?:required|needed)", re.I)
_EXP = [re.compile(r"\b(\d{1,2})\s*\+?\s*(?:(?:-|–|to)\s*\d{1,2}\s*\+?\s*)?(year)s?\b[^.\n]{0,60}?\bexperience", re.I),
        re.compile(rf"\b{_N}\s+(?:de\s+|of\s+)?(?:\w+\s+){{0,2}}?experienc", re.I),
        re.compile(rf"\bexperiencia\b[^.\n\d]{{0,70}}?\b{_N}", re.I)]


def experiencia(texto: str) -> Optional[int]:
    """Meses de experiencia que pide el aviso. 0 si acepta gente sin experiencia."""
    if _SIN_EXP.search(texto):
        return 0
    halladas = []
    for patron in _EXP:
        for m in patron.finditer(texto):
            # "20 años de experiencia en el mercado" habla de la empresa.
            if re.search(r"mercado|trayectoria|nuestra empresa|somos", texto[max(0, m.start() - 60):m.end() + 40], re.I):
                continue
            n = _NUM.get(m[1].lower()) or int(m[1])
            meses = n if m[2].lower() == "mes" else n * 12
            if 0 < meses <= 120:
                halladas.append(meses)
    return min(halladas) if halladas else None


def etiqueta_experiencia(meses: Optional[int]) -> Optional[str]:
    if meses is None:
        return None
    if meses == 0:
        return "Sin experiencia"
    if meses < 12:
        return "1 mes de experiencia" if meses == 1 else f"{meses} meses de experiencia"
    a = meses // 12
    return "1 año de experiencia" if a == 1 else f"{a} años de experiencia"


def _marcas(reglas) -> List:
    return [(e, re.compile(p, re.I)) for e, p in reglas]


REQUISITOS = _marcas([
    ("Licencia de conducir", r"licencia (?:de conducir|de conduccion|de conducción|profesional|categor[ií]a|para (?:auto|moto))|brevet"),
    ("Moto o vehículo propio", r"(?:moto(?:cicleta)?|veh[ií]culo|movilidad|auto) propi[ao]"),
    ("Título profesional", r"licenciatura en|licenciad[oa]s? en|t[ií]tulo (?:profesional|en provisi[oó]n|acad[eé]mico|universitario)|egresad[oa]s? (?:de|en)"),
    ("Técnico superior", r"t[eé]cnico (?:superior|medio) en"),
    ("Bachiller", r"\bbachiller"),
    ("Universitarios", r"estudiantes? (?:universitari|de [uú]ltim)|universitari[oa]s\b"),
    ("Inglés", r"\bingl[eé]s\b|\benglish\b"),
    ("Excel", r"\bexcel\b"),
    ("Office", r"\b(?:microsoft|ms) office\b|paquetes? office|office b[aá]sico"),
    ("SAP", r"\bsap\b"),
    ("AutoCAD", r"\bautocad\b"),
    ("Disponibilidad para viajar", r"disponibilidad (?:de|para) (?:viaj|traslad)"),
    ("Horario rotativo", r"turnos? rotativ|horarios? rotativ"),
])
BENEFICIOS = _marcas([
    ("Beneficios de ley", r"beneficios (?:de|seg[uú]n) (?:la )?ley|beneficios sociales"),
    ("Seguro de salud", r"seguro (?:m[eé]dico|de salud|social)|caja (?:nacional|petrolera|de salud)"),
    ("Comisiones", r"\bcomisi[oó]n(?:es)? (?:por|atractiv|sin|sobre|de venta)|(?:m[aá]s|\+|y) comisiones"),
    ("Bonos", r"\bbonos?\b (?:por|de|mensual)|(?:m[aá]s|\+|y) bonos?\b"),
    ("Capacitación", r"(?:ofrecemos|brindamos|incluye|te)[^.]{0,80}capacitaci[oó]n|capacitaci[oó]n (?:constante|continua|pagada|permanente)"),
    ("Alimentación", r"alimentaci[oó]n incluida|(?:incluye|m[aá]s|con|\+) (?:almuerzo|alimentaci[oó]n|refrigerio)"),
    ("Transporte", r"(?:incluye|m[aá]s|bono de) (?:transporte|pasajes)|transporte (?:incluido|de personal)"),
    ("Estabilidad laboral", r"estabilidad laboral|contrato indefinido"),
    ("Crecimiento", r"(?:oportunidad|posibilidad)\w* de (?:crecimiento|desarrollo|ascenso)|plan de carrera"),
])


def marcas(reglas, texto: str, maximo: int = 6) -> List[str]:
    return [e for e, p in reglas if p.search(texto)][:maximo]


_CELULAR = re.compile(r"(?<![\d.,])(?:\+?591[\s-]?)?([67]\d{2}[\s-]?\d{2}[\s-]?\d{3}|[67]\d{3}[\s-]\d{4})(?![\d])")
_CORREO = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}", re.I)


def contacto(texto: str) -> Optional[Dict[str, Optional[str]]]:
    """Lo que el propio aviso publica para postular."""
    cel, correo = _CELULAR.search(texto), _CORREO.search(texto)
    if not cel and not correo:
        return None
    return {"phone": "591" + re.sub(r"\D", "", cel[1]) if cel else None, "email": correo[0].lower() if correo else None}


def resumen(tit: str, d: str, largo: int = 150) -> Optional[str]:
    """Primeras líneas útiles del aviso, sin repetir el título ni mostrar teléfonos."""
    partes = []
    for linea in _sin_emojis(d).split("\n"):
        linea = re.sub(r"\s+", " ", linea).strip(" -•*·:")
        n = norm(linea)
        if re.match(r"(?:URL|Headquarters|Location|Empresa|Cargo|Puesto|Lugar|Ciudad|Modalidad)\s*:", linea, re.I):
            continue
        if len(n) < 25 or n in norm(tit) or norm(tit) in n and len(n) < len(norm(tit)) + 15:
            continue
        partes.append(linea)
        if sum(map(len, partes)) > largo:
            break
    t = " ".join(partes)
    t = re.sub(r"[\s,.:;-]*\+?\d[\d\s-]{6,}\d", "", t).strip()
    if len(norm(t)) < 25 or norm(t)[:30] == norm(tit)[:30]:
        return None
    if len(t) > largo:
        t = t[:largo].rsplit(" ", 1)[0].rstrip(" ,.;:-") + "…"
    if sum(c.isupper() for c in t) > 0.6 * max(1, sum(c.isalpha() for c in t)):
        t = titulo(t)
    return t[:1].upper() + t[1:]


def en_ingles(d: str) -> bool:
    """Un aviso escrito en inglés pide inglés, aunque no lo aclare."""
    p = norm(d[:1500]).split()
    return len(p) > 30 and sum(x in {"the", "and", "you", "with", "our", "for", "we", "of", "to"} for x in p) > len(p) * 0.12


def enriquecer(j: Dict[str, Any]) -> Dict[str, Any]:
    d = j["description"] = descripcion(j["description"])
    partes = j["title"].split(" · ")
    if len(partes) == 3 and not j["company"]:  # "Puesto · Empresa · Ciudad"
        j["title"], j["company"] = partes[:2]
    j["title"], j["company"] = titulo(j["title"]), empresa(j["company"])
    if GENERICO.match(j["title"]) and d:
        d_util = "\n".join(x for x in d.split("\n") if not re.match(r"\W*(?:descripci[oó]n|requisitos|funciones|perfil|cargo|empresa|sobre)\b", x, re.I))
        cuerpo = re.sub(rf"^\W*{re.escape(j['title'])}\W*", "", _sin_emojis(d_util), flags=re.I)
        j["title"] = titulo_de(cuerpo) or j["title"]
    todo = f"{j['title']}\n{d}"
    j["category"] = cl.categoria(j["title"], d)
    j["category_label"] = cl.ETIQUETAS[j["category"]]
    meses = experiencia(todo)
    j["experience_months"], j["experience_label"] = meses, etiqueta_experiencia(meses)
    j["requirements"], j["benefits"] = marcas(REQUISITOS, todo), marcas(BENEFICIOS, todo)
    if en_ingles(d) and "Inglés" not in j["requirements"]:
        j["requirements"] = ["Inglés", *j["requirements"]][:6]
    j["contact"] = None if j["modality"] == "remoto" and not j["department"] else contacto(d)
    j["summary"] = resumen(j["title"], d)
    j.setdefault("vacancies", None)
    j["alerts"] = cl.alertas(todo)
    if j["salary_min"] is None and (sal := cl.salario(todo))["min"]:
        j.update(salary_min=sal["min"], salary_max=sal["max"], salary_currency=sal["currency"], salary_label=cl.etiqueta_salario(sal))
    return j
