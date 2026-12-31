"""Interpreta un aviso: rubro, lugar, modalidad, salario y señales de estafa.

Regla general: lo que el aviso no dice queda en None. No se inventan datos.
"""

import re
from typing import Any, Dict, List, Optional, Tuple

from .texto import norm

CATEGORIAS = [
    ("tecnologia", "Tecnología", "programador programadora desarrollador desarrolladora developer software sistemas informatica informatico backend frontend fullstack devops data datos qa engineer technology technical tecnologia sre kubernetes postgresql pentester analytics cloud sap erp oracle salesforce crm coupa hubspot blockchain scrum ciberseguridad telecomunicaciones ti|soporte tecnico|soporte de ti|automatizacion|help desk|machine learning|ethical hacker|mobile application|product owner|product manager|head of product|cyber security|security program"),
    ("salud", "Salud", "medico medica enfermera enfermero enfermeria farmacia farmaceutico farmaceutica bioquimico bioquimica odontologo odontologa fisioterapeuta nutricionista clinica hospital instrumentista laboratorista acupunturista psicologo psicologa nurse therapist medical patient clinical pharmacist"),
    ("educacion", "Educación", "docente profesor profesora maestro maestra educador educadora tutor tutora pedagogo catedratico parvularia teacher instructor instructora coach curriculum lecturer|onboarding specialist"),
    ("ventas", "Ventas y comercial", "asesor asesora ventas vendedor vendedora comercial promotor promotora mercaderista preventista sales televentas admisiones reponedor reponedora repositor impulsadora impulsador account kam closer setter bdr sdr tienda tiendas distribuidor licoreria libreria ferreteria inmobiliaria|ejecutivo de cuentas|oficial de negocios|relationship manager|business development|vip lead|appointment setting|cold caller"),
    ("atencion_cliente", "Atención al cliente", "cajero cajera recepcionista recepcion azafata azafato anfitriona|atencion al cliente|atencion cliente|call center|contact center|atencion telefonica|customer support|servicio al cliente|customer service|customer success|customer onboarding|customer implementation|customer experience|virtual assistant|follow-up specialist|live chat|chatter"),
    ("contabilidad", "Contabilidad y finanzas", "contador contadora contable contabilidad auditor auditora auditoria tributario finanzas financiero tesoreria creditos cobranza facturacion caja accountant finance trader costos banca siniestro seguros accounting bookkeeper payroll billing biller compliance actuarial cfo fp&a tax collections|private equity|investment banking"),
    ("marketing", "Marketing y diseño", "marketing publicidad disenador disenadora diseno designer community audiovisual editor writer copywriter redactor redactora creative creativo comunicacion fotografo podcast seo ppc illustrator animator brand video videos music linguist translator localization traductor traductora|media buyer|paid media|content creator|content director|social media|user acquisition|demand generation|redes sociales|productor ejecutivo"),
    ("ingenieria", "Ingeniería y construcción", "ingeniero ingeniera arquitecto arquitecta construccion topografo geologo geologa electricista albanil soldador soldadora minero mineria petrolero retroexcavadora plomero pintor pintado refaccion ambiental|maestro de obra|residente de obra|obras civiles|obra civil|medio ambiente|estructura metalica"),
    ("logistica", "Logística y transporte", "chofer conductor conductora almacen logistica repartidor repartidora delivery mensajero montacarguista distribucion inventarios inventario abastecimiento estibador volqueta courier|planificador de demanda"),
    ("gastronomia", "Gastronomía y turismo", "cocinero cocinera cocina gastronomia chef mesero mesera garzon garzona barista bartender hotel restaurante panadero panadera pastelero pastelera turismo brostero cafeteria parrillero fileteador"),
    ("legal", "Legal", "abogado abogada juridico juridica|asesor legal|asesora legal|asesoria legal|legal counsel|general counsel|legal research|legal assistant|procurador"),
    ("rrhh", "Recursos humanos", "rrhh reclutador reclutadora recruiter|recursos humanos|talento humano|desarrollo humano|desarrollo organizacional|human resources|hr business partner|recruitment coordinator|talent acquisition"),
    ("agro", "Agro y veterinaria", "agropecuario agropecuaria agronomo agronoma agronomia ganado ganaderia veterinario veterinaria agricola consignatario avicola"),
    ("belleza", "Belleza y bienestar", "peluquero peluquera peinadora estilista barbero manicurista maquilladora cosmetologa spa masajista"),
    ("administracion", "Administración", "administrador administradora administrativo administrativa administracion secretaria secretario asistente auxiliar gerente gerencia supervisor supervisora encargado encargada jefe jefa coordinador coordinadora analista assistant manager operations coo office oficina director directora responsable"),
    ("produccion", "Producción y mantenimiento", "operario operaria operador operadora produccion inocuidad mecanico mecanica electromecanico mantenimiento planta costurera confeccion tecnico tecnica instalador fabrica industrial frialero frialera carpintero armador soladora aparadora|control de calidad|area de calidad|control de procesos"),
    ("seguridad_limpieza", "Seguridad, limpieza y hogar", "guardia seguridad vigilante limpieza portero portera porter sereno niñera hogar domestica lavanderia mucama"),
    ("social", "Proyectos y consultorías", "consultor consultora consultoria proyecto ong cooperacion facilitador facilitadora"),
]
ETIQUETAS = {k: e for k, e, _ in CATEGORIAS} | {"otros": "Otros"}
# Dicen el cargo, no el oficio: solo cuentan si no hay nada más específico.
GENERICAS = {"administracion", "social", "produccion"}


def raices(texto: Optional[str]) -> str:
    """Normaliza y pasa a singular: "COCINEROS", "Cocinero(a)" y "cocinero" son lo mismo."""
    def singular(p: str) -> str:
        if len(p) > 5 and re.search(r"[rlndz]es$", p):
            return p[:-2]
        return p[:-1] if len(p) > 4 and p.endswith("s") else p
    return " ".join(map(singular, norm((texto or "").replace("@", "o")).split()))


def _terminos(crudo: str) -> List[str]:
    """Antes del primer '|' cada palabra vale sola; después son frases enteras."""
    sueltas, *frases = crudo.split("|")
    return list(dict.fromkeys(raices(x) for x in sueltas.split() + frases))


REGLAS = [(k, _terminos(p)) for k, _, p in CATEGORIAS]


def _contiene(texto_norm: str, termino: str) -> bool:
    return f" {termino} " in f" {texto_norm} "


def _primera(texto: str) -> Optional[Tuple[bool, int, str]]:
    t = f" {raices(texto)} "
    halladas = []
    for clave, terminos in REGLAS:
        pos = [t.find(f" {x} ") for x in terminos if f" {x} " in t]
        if pos:
            halladas.append((clave in GENERICAS, min(pos), clave))
    return min(halladas) if halladas else None


def categoria(titulo: str, descripcion: str = "") -> str:
    """Manda el título, y en él el término que aparece primero: en "Auxiliar
    contable para clínica" importa el puesto, no el lugar.

    La descripción nombra de todo, así que solo desempata: si es corta (un
    clasificado) se lee igual que un título; si es larga, hacen falta dos
    términos distintos del mismo rubro.
    """
    por_titulo = _primera(titulo)
    if por_titulo and not por_titulo[0]:
        return por_titulo[2]
    if len(descripcion) < 260:
        por_texto = _primera(descripcion)
        if por_texto and (por_titulo is None or not por_texto[0]):
            return por_texto[2]
    elif por_titulo is None:
        t = raices(descripcion[:900])
        puntos = [(sum(_contiene(t, x) for x in terminos), clave not in GENERICAS, clave) for clave, terminos in REGLAS]
        mejor = max(puntos, key=lambda p: p[:2])
        if mejor[0] >= 2:
            return mejor[2]
    return por_titulo[2] if por_titulo else "otros"


LUGARES: Dict[str, List[str]] = {
    "La Paz": ["La Paz", "El Alto", "Viacha", "Caranavi", "Achocalla"],
    "Santa Cruz": ["Santa Cruz de la Sierra", "Santa Cruz", "Montero", "Warnes", "La Guardia", "Porongo", "Cotoca", "Camiri", "Puerto Suárez", "San Ignacio de Velasco"],
    "Cochabamba": ["Cochabamba", "Quillacollo", "Sacaba", "Tiquipaya", "Colcapirhua", "Villa Tunari", "Punata"],
    "Chuquisaca": ["Sucre", "Chuquisaca", "Monteagudo"],
    "Oruro": ["Oruro", "Huanuni"],
    "Potosí": ["Potosí", "Uyuni", "Villazón", "Tupiza", "Llallagua"],
    "Tarija": ["Tarija", "Yacuiba", "Bermejo", "Villamontes"],
    "Beni": ["Trinidad", "Riberalta", "Guayaramerín", "Beni", "Rurrenabaque"],
    "Pando": ["Cobija", "Pando"],
}
_LUGARES = sorted(((norm(c), c, d) for d, cs in LUGARES.items() for c in cs), key=lambda x: -len(x[0]))


def lugar(*textos: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    """(departamento, ciudad). Los textos van del más al menos confiable."""
    for texto in textos:
        t = norm(texto)
        for clave, ciudad, depto in _LUGARES:
            if _contiene(t, clave):
                if ciudad in ("Chuquisaca", "Beni", "Pando"):  # departamento, no ciudad
                    return depto, None
                return depto, "Santa Cruz de la Sierra" if ciudad == "Santa Cruz" else ciudad
    return None, None


def modalidad(texto: str, remoto: bool = False) -> Optional[str]:
    t = norm(texto)
    if any(_contiene(t, x) for x in ("hibrido", "hibrida", "semipresencial", "hybrid")):
        return "hibrido"
    if remoto or any(_contiene(t, x) for x in ("remoto", "remota", "teletrabajo", "home office", "telecommute", "remote")):
        return "remoto"
    return "presencial" if _contiene(t, "presencial") else None


def jornada(texto: str) -> Optional[str]:
    t = norm(texto)
    for clave, terminos in (
        ("pasantia", ("pasantia", "pasante", "pasantes", "practicante", "intern", "internship")),
        ("medio_tiempo", ("medio tiempo", "part time", "media jornada")),
        ("consultoria", ("consultoria", "contractor", "freelance", "por producto")),
        ("tiempo_completo", ("tiempo completo", "full time", "jornada completa")),
    ):
        if any(_contiene(t, x) for x in terminos):
            return clave
    return None


def _numero(s: str) -> Optional[float]:
    """'3.500' y '3,500' son tres mil quinientos; '3.500,50' lleva decimales."""
    s = s.strip(".,")
    if m := re.fullmatch(r"(\d{1,3}(?:[.,]\d{3})+|\d+)(?:[.,](\d{1,2}))?", s):
        return float(re.sub(r"[.,]", "", m[1]) + "." + (m[2] or "0"))
    return None


_MONTO = r"(\d[\d.,]*)"
# "3.500 Bs": solo con separador de miles o la palabra sueldo cerca se confía.
_SALARIO_ATRAS = re.compile(r"(?:sueldo|salario|pago|ganancia|haber b[aá]sico)[^\d\n]{0,25}(\d[\d.,]*)\s*(bs\b|bob\b|bolivianos|usd\b|\$us|d[oó]lares)", re.I)
_SUELDO_SUELTO = re.compile(r"(?:sueldo|salario)(?:\s+(?:de|l[ií]quido|mensual|b[aá]sico|fijo))*\s*:?\s*(\d{1,2}[.,]\d{3})(?![\d.,]\d)|(?<![\d.,])(\d{1,2}[.,]\d{3})\s*(?:bs\b|bolivianos)", re.I)
_SALARIO = re.compile(
    rf"(?P<m>\bbs\.?|\bbob\b|\$us\.?|\busd\b|us\$)\s*{_MONTO}(?:\s*(?:-|–|a|hasta)\s*(?:bs\.?|bob|\$us\.?|usd|us\$)?\s*{_MONTO})?", re.I)


def salario(texto: str) -> Dict[str, Any]:
    """Solo montos plausibles como sueldo; "Bs 20" suele ser otra cosa."""
    for m in _SALARIO.finditer(texto or ""):
        moneda = "BOB" if m["m"].lower().startswith("b") else "USD"
        a, b = _numero(m[2]), _numero(m[3]) if m[3] else None
        piso, techo = (1000, 100000) if moneda == "BOB" else (150, 400000)
        if a and piso <= a <= techo:
            b = b if b and a <= b <= techo else None
            if moneda == "USD" and a >= 15000:  # anual: acá todo se muestra por mes
                a, b = round(a / 12), round(b / 12) if b else None
            return {"min": a, "max": b, "currency": moneda}
    if m := _SALARIO_ATRAS.search(texto or ""):
        a, moneda = _numero(m[1]), "BOB" if m[2].lower().startswith("b") else "USD"
        if a and (1000 if moneda == "BOB" else 150) <= a <= 100000:
            return {"min": a, "max": None, "currency": moneda}
    # "sueldo 3.030.-" y "1.900 bs": sin moneda o al revés, se exige el punto de los miles.
    if m := _SUELDO_SUELTO.search(texto or ""):
        a = _numero(m[1] or m[2])
        if a and 1000 <= a <= 30000:
            return {"min": a, "max": None, "currency": "BOB"}
    return {"min": None, "max": None, "currency": None}


def etiqueta_salario(s: Dict[str, Any]) -> str:
    if not s.get("min"):
        return "Salario a convenir"
    simbolo = {"BOB": "Bs", "USD": "$us"}.get(s["currency"], s["currency"] or "")
    f = lambda n: f"{n:,.0f}".replace(",", ".")
    return f"{simbolo} {f(s['min'])}" + (f" - {f(s['max'])}" if s.get("max") else "")


ESTAFA = [
    (r"dep[oó]sit\w+ (?:previo|de garant[ií]a|para (?:iniciar|reservar))", "Pide un depósito"),
    (r"(?:pag(?:o|ar|ue)|costo) (?:de |por )?(?:la )?(?:inscripci[oó]n|capacitaci[oó]n|uniforme|tr[aá]mite)", "Pide un pago al postulante"),
    (r"inversi[oó]n (?:inicial|m[ií]nima)", "Pide una inversión"),
    (r"se[ñn]oritas?\b.{0,60}(?:masaj|\bspa\b|lounge|night|boliche)|\b(?:spa|masajes|lounge|night ?club|boliche)\b.{0,40}se[ñn]oritas?", "Oferta dudosa: verificá antes de ir"),
    (r"gana (?:hasta )?(?:bs|\$|usd).{0,20}(?:al d[ií]a|diarios?)", "Promete ganancias diarias"),
]


def alertas(texto: str) -> List[str]:
    """Señales típicas de aviso engañoso. Avisan; no eliminan el aviso."""
    return [msg for patron, msg in ESTAFA if re.search(patron, texto or "", re.I | re.S)]
