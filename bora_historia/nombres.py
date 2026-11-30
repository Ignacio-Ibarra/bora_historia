"""Normalización y comparación de nombres de sociedades.

El timeline responde con búsquedas amplias (p. ej. "F&C SERVICIOS S.A.S." devolvió 82
sociedades), así que hay que quedarse solo con las que realmente coinciden. Y hay
nombres que la API no resuelve bien tal cual vienen, ver `variantes_consulta`.
"""
from __future__ import annotations

import re
import unicodedata

# Carácter de reemplazo (U+FFFD): en los textos extraídos del BORA aparece donde se
# perdió una tilde o una eñe. Al comparar equivale a exactamente una letra.
ROTO = "�"


def normalizar(nombre: str) -> str:
    """Mayúsculas, sin tildes, solo [A-Z0-9&]: "S.A.S." == "SAS" == "S A S".

    Conserva el carácter roto para tratarlo como comodín en `coincide`.
    """
    s = unicodedata.normalize("NFKD", nombre or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).upper()
    return "".join(c for c in s if (c.isascii() and c.isalnum()) or c in "&" + ROTO)


def coincide(consulta: str, nombre: str) -> bool:
    """¿`nombre` es el mismo nombre que `consulta`, ignorando mayúsculas, tildes y puntuación?"""
    q, n = normalizar(consulta), normalizar(nombre)
    if ROTO in q:
        return re.fullmatch(re.escape(q).replace(ROTO, "."), n) is not None
    return q == n


def variantes_consulta(nombre: str) -> list[str]:
    """Formas de pedir el mismo nombre a la API, de la más fiel a la más transformada.

    Se observó que el timeline falla con:
      - guiones: "FULL-ARG S.A.S." devuelve 100 sociedades sin la buscada, mientras que
        "FULL ARG S.A.S." devuelve exactamente una.
      - la palabra "AND": "SPIRITS AND CORP S.A." devuelve 0, "SPIRITS & CORP S.A." la encuentra.
    """
    base = " ".join(nombre.split())
    sin_guion = " ".join(base.replace("-", " ").split())
    con_ampersand = re.sub(r"\bAND\b", "&", base, flags=re.IGNORECASE)
    ambas = re.sub(r"\bAND\b", "&", sin_guion, flags=re.IGNORECASE)
    unicas: list[str] = []
    for v in (base, sin_guion, con_ampersand, ambas):
        if v and v not in unicas:
            unicas.append(v)
    return unicas


# Formas societarias que el registro de CUIT puede omitir del nombre ("PIZZA DEL SUR" vs
# "PIZZA DEL SUR S.R.L."), ya normalizadas con `normalizar`.
_FORMAS_SOCIETARIAS = frozenset({
    "SA", "SAU", "SAS", "SRL", "SCA", "SCS", "SC", "SH", "SE", "SACI", "SAIC", "SACIF", "SACIFI",
    "SACYF", "SAICYF", "SOCIEDADANONIMA", "SOCIEDADDERESPONSABILIDADLIMITADA",
    "SOCIEDADPORACCIONESSIMPLIFICADA", "COOPERATIVALIMITADA", "LIMITADA",
})
_ABREVIATURAS = {"LTDO": "LIMITADO", "LTDA": "LIMITADA", "LTD": "LIMITADO"}


def expandir_abreviaturas(nombre: str) -> str:
    """Expande abreviaturas que el registro usa y el timeline escribe completas ("LTDO" -> "LIMITADO")."""
    return re.sub(
        r"\b(" + "|".join(_ABREVIATURAS) + r")\b\.?",
        lambda m: _ABREVIATURAS[m.group(1).upper()],
        nombre,
        flags=re.IGNORECASE,
    )


def coincide_flexible(consulta: str, nombre: str) -> bool:
    """Como `coincide`, pero tolera abreviaturas expandidas y una forma societaria que falte en `consulta`.

    "PIZZA DEL SUR" coincide con "PIZZA DEL SUR S.R.L." y "BANCO X LTDO" con "BANCO X LIMITADO".
    No tolera cualquier sufijo: solo una forma societaria conocida.
    """
    if coincide(expandir_abreviaturas(consulta), expandir_abreviaturas(nombre)):
        return True
    q, n = normalizar(expandir_abreviaturas(consulta)), normalizar(expandir_abreviaturas(nombre))
    return bool(q) and ROTO not in q and n.startswith(q) and n[len(q):] in _FORMAS_SOCIETARIAS
