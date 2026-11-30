"""Búsquedas por persona y por texto, y consulta sin interpretar."""
import pytest

from bora_historia import Estado, Sociedad
from tests.conftest import FakeSession, aviso, sociedad


def _sociedades():
    return [
        sociedad("ACME S.A.", [aviso("A1", "09-10-2026", denominacion="ACME S.A.")]),
        sociedad("OTRA S.R.L.", [aviso("A2", "10-10-2026", asuntos=("CONTRATO",), denominacion="OTRA S.R.L.")], tipo="SRL", indice=2),
    ]


def test_buscar_persona_devuelve_sociedades_tipadas_sin_filtrar(cliente):
    sesion = FakeSession({"20123456789": _sociedades()})
    r = cliente(sesion).buscar_persona("20123456789")
    assert all(isinstance(s, Sociedad) for s in r)
    assert [s.razon_social for s in r] == ["ACME S.A.", "OTRA S.R.L."]  # ninguna se descarta
    assert sesion.posts[0]["searchtext_type"] == "person"
    assert sesion.posts[0]["searchtext_person"] == "20123456789"
    assert sesion.posts[0]["searchtext_society"] == ""


def test_buscar_texto_envia_el_tipo_y_max_length(cliente):
    sesion = FakeSession({"fusion por absorcion": _sociedades()[:1]})
    r = cliente(sesion).buscar_texto("fusion por absorcion", max_length=5000)
    assert [s.razon_social for s in r] == ["ACME S.A."]
    assert sesion.posts[0]["searchtext_type"] == "text"
    assert sesion.posts[0]["searchtext_text"] == "fusion por absorcion"
    assert sesion.posts[0]["max_length"] == "5000"


def test_buscar_texto_sin_max_length_no_envia_el_parametro(cliente):
    sesion = FakeSession()
    cliente(sesion).buscar_texto("algo")
    assert "max_length" not in sesion.posts[0]


def test_consultar_devuelve_lo_que_responde_el_timeline_sin_filtrar(cliente):
    crudo = _sociedades()
    r = cliente(FakeSession({"ACME S.A.": crudo})).consultar("society", "ACME S.A.")
    assert r == crudo  # dicts tal cual, sin pasar por los modelos


# -- por CUIT ---------------------------------------------------------------

CUIT_ACME = "30571421352"  # CUIT válido (dígito verificador correcto)


def test_normalizar_cuit_acepta_guiones_y_rechaza_invalidos():
    from bora_historia.client import normalizar_cuit

    assert normalizar_cuit("30-57142135-2") == CUIT_ACME
    for malo in ("123", "30571421353", "abcdefghijk"):
        with pytest.raises(ValueError):
            normalizar_cuit(malo)


def test_buscar_por_cuit_obtiene_el_nombre_y_busca_por_nombre(cliente):
    acme = sociedad("ACME S.A.", [aviso("A1", "09-10-2026")])
    sesion = FakeSession({"ACME S.A.": [acme]}, por_cuit={CUIT_ACME: "ACME S.A."})
    r = cliente(sesion).buscar_por_cuit(CUIT_ACME)
    assert r.estado is Estado.ENCONTRADA and r.sociedad.razon_social == "ACME S.A."
    assert sesion.urls[0].endswith("obtener_sociedad_por_cuit")
    assert sesion.posts[0] == {"cuit": CUIT_ACME}


def test_buscar_por_cuit_desconocido_es_no_encontrada_sin_buscar_por_nombre(cliente):
    sesion = FakeSession()
    r = cliente(sesion).buscar_por_cuit(CUIT_ACME)
    assert r.estado is Estado.NO_ENCONTRADA and r.consulta == CUIT_ACME
    assert len(sesion.posts) == 1  # solo la consulta del CUIT


def test_nombre_por_cuit_none_si_el_timeline_no_lo_conoce(cliente):
    assert cliente(FakeSession()).nombre_por_cuit(CUIT_ACME) is None


def test_buscar_por_cuit_con_cuit_invalido_no_consulta(cliente):
    sesion = FakeSession()
    with pytest.raises(ValueError):
        cliente(sesion).buscar_por_cuit("123")
    assert sesion.posts == []


def test_buscar_por_cuit_tolera_que_el_registro_omita_la_forma_societaria(cliente):
    pizza = sociedad("PIZZA DEL SUR S.R.L.", [aviso("A1", "09-10-2026", denominacion="PIZZA DEL SUR S.R.L.")], tipo="SRL")
    sesion = FakeSession({"PIZZA DEL SUR": [pizza]}, por_cuit={CUIT_ACME: "PIZZA DEL SUR"})
    r = cliente(sesion).buscar_por_cuit(CUIT_ACME)
    assert r.estado is Estado.ENCONTRADA and r.sociedad.razon_social == "PIZZA DEL SUR S.R.L."


def test_buscar_por_cuit_expande_abreviaturas_del_registro(cliente):
    banco = sociedad("BANCO X COOPERATIVO LIMITADO", [aviso("A1", "09-10-2026", denominacion="BANCO X COOPERATIVO LIMITADO")])
    sesion = FakeSession({"BANCO X COOPERATIVO LIMITADO": [banco]}, por_cuit={CUIT_ACME: "BANCO X COOPERATIVO LTDO"})
    r = cliente(sesion).buscar_por_cuit(CUIT_ACME)
    assert r.estado is Estado.ENCONTRADA and r.sociedad.razon_social == "BANCO X COOPERATIVO LIMITADO"


def test_buscar_por_cuit_no_acepta_nombres_distintos(cliente):
    otra = sociedad("PIZZA DEL SUR NORTE S.A.", [aviso("A1", "09-10-2026", denominacion="PIZZA DEL SUR NORTE S.A.")])
    sesion = FakeSession({"PIZZA DEL SUR": [otra]}, por_cuit={CUIT_ACME: "PIZZA DEL SUR"})
    r = cliente(sesion).buscar_por_cuit(CUIT_ACME)
    assert r.estado is Estado.NO_ENCONTRADA and r.candidatas == ["PIZZA DEL SUR NORTE S.A."]


def test_buscar_por_cuit_desambigua_homonimos_con_tags_cuit(cliente):
    def con_cuit(indice, cuit):
        a = aviso(f"A{indice}", "09-10-2026", denominacion="ACME S.A.")
        a["tags"]["cuit"] = [cuit]
        return sociedad("ACME S.A.", [a], indice=indice)

    sesion = FakeSession(
        {"ACME S.A.": [con_cuit(1, "30-71526854-6"), con_cuit(2, "20-12345678-6")]},
        por_cuit={CUIT_ACME: "ACME S.A."},
    )
    r = cliente(sesion).buscar_por_cuit(CUIT_ACME)
    assert r.estado is Estado.AMBIGUA and r.n_coincidentes == 2  # ningún tag trae este CUIT: no se descarta nada

    sesion = FakeSession(
        {"ACME S.A.": [con_cuit(1, "30-57142135-2"), con_cuit(2, "20-12345678-6")]},
        por_cuit={CUIT_ACME: "ACME S.A."},
    )
    r = cliente(sesion).buscar_por_cuit(CUIT_ACME)
    assert r.estado is Estado.ENCONTRADA and r.sociedad.avisos[0].id_aviso == "A1"
