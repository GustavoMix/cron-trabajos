"""Interpreta un aviso: rubro, lugar, modalidad, salario y señales de estafa.

Regla general: lo que el aviso no dice queda en None. No se inventan datos.
"""

import re
from typing import Any, Dict, List, Optional, Tuple

from .texto import norm

CATEGORIAS = [
    ("tecnologia", "Tecnología", "programador desarrollador developer software sistemas informatica informatico backend frontend fullstack devops data datos qa engineer|soporte tecnico|soporte de ti|soporte ti|automatizacion|help desk|redes y telecomunicaciones|telecomunicaciones|ciberseguridad"),
    ("salud", "Salud", "medico medica enfermera enfermero enfermeria farmacia farmaceutico bioquimico odontologo fisioterapeuta nutricionista clinica hospital"),
    ("educacion", "Educación", "docente profesor profesora maestro maestra educador educadora tutor pedagogo catedratico"),
    ("ventas", "Ventas y comercial", "asesor asesora ventas vendedor vendedora comercial promotor promotora mercaderista preventista sales televentas admisiones|ejecutivo de cuentas"),
    ("atencion_cliente", "Atención al cliente", "cajero cajera recepcionista azafata azafato|atencion al cliente|atencion cliente|call center|customer support|servicio al cliente|customer service"),
    ("contabilidad", "Contabilidad y finanzas", "contador contadora contable contabilidad auditor auditora auditoria tributario finanzas financiero tesoreria creditos cobranzas facturacion caja accountant finance trader"),
    ("marketing", "Marketing y diseño", "marketing publicidad disenador disenadora diseno designer community audiovisual editor writer redactor|redes sociales"),
    ("ingenieria", "Ingeniería y construcción", "ingeniero ingeniera arquitecto arquitecta construccion topografo geologo geologa electricista albanil soldador minero mineria petrolero|maestro de obra|residente de obra"),
    ("logistica", "Logística y transporte", "chofer conductor almacen almacenes logistica repartidor delivery mensajero montacarguista distribucion inventarios"),
    ("gastronomia", "Gastronomía y turismo", "cocinero cocinera cocina gastronomia chef mesero mesera meseros meseras garzon barista bartender hotel restaurante panadero pastelero turismo"),
    ("legal", "Legal", "abogado abogada juridico juridica|asesor legal|asesora legal|asesoria legal|legal counsel"),
    ("rrhh", "Recursos humanos", "rrhh reclutador reclutadora|recursos humanos|talento humano"),
    ("administracion", "Administración", "administrador administradora administrativo administrativa secretaria secretario asistente auxiliar gerente"),
    ("produccion", "Producción y mantenimiento", "operario operaria produccion inocuidad mecanico mantenimiento planta costurera confeccion tecnico|control de calidad"),
    ("seguridad_limpieza", "Seguridad, limpieza y hogar", "guardia seguridad limpieza portero sereno niñera hogar"),
    ("social", "Proyectos y consultorías", "consultor consultora consultoria proyecto proyectos ong cooperacion facilitador"),
]
ETIQUETAS = {k: e for k, e, _ in CATEGORIAS} | {"otros": "Otros"}


def _terminos(crudo: str) -> List[str]:
    """Antes del primer '|' cada palabra vale sola; después son frases enteras."""
    sueltas, *frases = crudo.split("|")
    return [norm(x) for x in sueltas.split() + frases]


REGLAS = [(k, _terminos(p)) for k, _, p in CATEGORIAS]


def _contiene(texto_norm: str, termino: str) -> bool:
    return f" {termino} " in f" {texto_norm} "


def categoria(titulo: str) -> str:
    """Se decide solo por el título: las descripciones nombran de todo.

    Gana el término que aparece primero: en "Auxiliar contable para clínica"
    lo que manda es el puesto, no el lugar. "Auxiliar", "asistente" y similares
    son genéricos y solo cuentan si no hay nada más específico.
    """
    t = f" {norm(titulo)} "
    genericas = {"administracion", "social", "produccion"}
    halladas = []
    for clave, terminos in REGLAS:
        pos = [t.find(f" {x} ") for x in terminos if f" {x} " in t]
        if pos:
            halladas.append((clave in genericas, min(pos), clave))
    return min(halladas)[2] if halladas else "otros"


LUGARES: Dict[str, List[str]] = {
    "La Paz": ["La Paz", "El Alto", "Viacha", "Caranavi", "Achocalla"],
    "Santa Cruz": ["Santa Cruz de la Sierra", "Santa Cruz", "Montero", "Warnes", "La Guardia", "Camiri", "Puerto Suárez", "San Ignacio de Velasco"],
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
            return {"min": a, "max": b, "currency": moneda}
    if m := _SALARIO_ATRAS.search(texto or ""):
        a, moneda = _numero(m[1]), "BOB" if m[2].lower().startswith("b") else "USD"
        if a and (1000 if moneda == "BOB" else 150) <= a <= 100000:
            return {"min": a, "max": None, "currency": moneda}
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
