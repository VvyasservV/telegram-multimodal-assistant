"""El bot de Make, probado sin Make: a quién atiende, qué guarda y qué contesta."""

import copy
import json
from pathlib import Path

import pytest

from herramientas.plano import USUARIO, abrir, limpiar, modulos, preparar, revisar, simular

RUTA = Path(__file__).parents[1] / "make/gastos-telegram.blueprint.json"
GASTO = {"fecha": "2026-12-31", "hora": "10:00", "tienda": "Tienda Inventada", "descripcion": "café", "total": 45, "categoria": "Alimentación"}
CLASIFICA = {"texto": 36, "voz": 53}
EXTRAE = {"texto": 62, "voz": 77}


@pytest.fixture
def plano():
    return abrir(RUTA)


def mensaje(tipo="texto", de=USUARIO, chat="private", **extra):
    cuerpo = {"texto": {"text": "hola"}, "voz": {"attachment": {"type": "Voice"}}, "foto": {"attachment": {"type": "Photo"}}}[tipo]
    return {"from": {"id": de}, "chat": {"id": "1", "type": chat}, **cuerpo, **extra}


def intencion(tipo, etiqueta, **mas):
    return {24: {"text": "algo"}, CLASIFICA[tipo]: {"intencion": etiqueta}, EXTRAE[tipo]: GASTO, **mas}


def test_el_escenario_pasa_la_revision(plano):
    assert revisar(plano) == []


@pytest.mark.parametrize("tipo", ["texto", "voz", "foto"])
@pytest.mark.parametrize(("de", "chat"), [("999", "private"), (USUARIO, "group"), (USUARIO, "supergroup")])
def test_a_un_extranio_o_un_grupo_no_lo_atiende(plano, tipo, de, chat):
    r = simular(plano, mensaje(tipo, de, chat), intencion(tipo, "CONSULTA") if tipo != "foto" else {})
    assert r.corrieron == [1] and r.respuestas == []


@pytest.mark.parametrize("tipo", ["texto", "voz"])
@pytest.mark.parametrize("etiqueta", ["CONVERSACION", "conversacion", "", "OTRA COSA", "RECORDATORIO", "GASTO_MANUAL", "GASTO", "CONSULTA"])
def test_cada_mensaje_recibe_una_respuesta(plano, tipo, etiqueta):
    assert len(simular(plano, mensaje(tipo), intencion(tipo, etiqueta)).respuestas) == 1


@pytest.mark.parametrize("etiqueta", ["ticket", "recibo", "factura", "apunte", "ejercicio", "random", "ilustracion", "", "paisaje"])
def test_cada_foto_recibe_una_respuesta(plano, etiqueta):
    assert len(simular(plano, mensaje("foto"), {32: {"parametro": etiqueta}, 3: {"result": "x"}, 4: GASTO}).respuestas) == 1


@pytest.mark.parametrize("adjunto", ["Document", "Video", "Sticker", "Location"])
def test_lo_que_no_sabe_leer_tambien_se_contesta(plano, adjunto):
    r = simular(plano, {"from": {"id": USUARIO}, "chat": {"id": "1", "type": "private"}, "attachment": {"type": adjunto}})
    assert len(r.respuestas) == 1 and r.llamadas == 0


@pytest.mark.parametrize("tipo", ["texto", "voz"])
def test_el_mismo_gasto_se_guarda_una_vez(plano, tipo):
    filas = []
    for vuelta in range(4):
        r = simular(plano, mensaje(tipo), intencion(tipo, "GASTO"), filas)
        filas = r.filas
        assert len(filas) == 1 and len(r.respuestas) == 1
        assert ("ya" in r.respuestas[0]) == (vuelta > 0)
    assert filas[0]["2"] == "10:00"


def test_si_ya_habia_repetidos_avisa_una_vez(plano):
    fila = {"1": "2026-12-31", "3": "Tienda Inventada", "5": "45"}
    r = simular(plano, mensaje(), intencion("texto", "GASTO"), [fila, fila])
    assert len(r.filas) == 2 and len(r.respuestas) == 1


@pytest.mark.parametrize("lectura", ["No es un ticket.", ""])
def test_una_foto_que_no_es_ticket_no_guarda_nada(plano, lectura):
    r = simular(plano, mensaje("foto"), {32: {"parametro": "ticket"}, 3: {"result": lectura}, 4: GASTO})
    assert (r.filas, r.subidas, len(r.respuestas)) == ([], 0, 1)


def test_un_ejercicio_usa_solo_las_llamadas_necesarias(plano):
    assert simular(plano, mensaje("foto"), {32: {"parametro": "ejercicio"}}).llamadas == 3


def test_ningun_fallo_apaga_el_bot_ni_deja_sin_respuesta(plano):
    casos = [(mensaje(t), intencion(t, e)) for t in ("texto", "voz") for e in ("RECORDATORIO", "GASTO", "CONSULTA", "CONVERSACION")]
    casos += [(mensaje("foto"), {32: {"parametro": p}, 3: {"result": "x"}, 4: GASTO}) for p in ("ticket", "ejercicio", "random")]
    tipos = {m.id: m.tipo for m in modulos(plano["flow"])}
    for msj, salidas in casos:
        corrieron = simular(plano, msj, salidas).corrieron
        assert len(corrieron) > 3
        for falla in corrieron[1:]:
            if tipos[falla].startswith("builtin:") or tipos[falla].startswith("util:"):
                continue
            r = simular(plano, msj, salidas, fallan={falla})
            assert not r.apagado, falla
            assert len(r.respuestas) == (0 if tipos[falla] == "telegram:SendReplyMessage" else 1), falla


def test_limpiar_quita_lo_de_quien_exporta(plano):
    sucio = copy.deepcopy(plano)
    for m in modulos(sucio["flow"]):
        for clave in m.datos.get("parameters") or {}:
            if clave.startswith("__IMT"):
                m.datos["parameters"][clave] = 123456
        for campo in ("spreadsheetId", "folderId", "calendar"):
            if campo in m.mapa:
                m.datos["mapper"][campo] = "persona@inventada.example"
    if sucio["flow"][1].get("filter"):
        sucio["flow"][1]["filter"]["conditions"][0][0]["b"] = "123456789"
    assert revisar(sucio) != []
    limpio = limpiar(sucio)
    assert "inventada" not in json.dumps(limpio) and "123456" not in json.dumps(limpio)
    assert revisar(limpio) == []


def test_preparar_repone_lo_propio_y_limpiar_lo_vuelve_a_quitar(plano):
    vivo = copy.deepcopy(plano)
    numero = {"account:telegram": 11, "account:openai-gpt-3": 22, "account:google-restricted": 33, "hook:telegramapi": 44}
    propios = {"spreadsheetId": "hoja-propia", "folderId": "carpeta-propia", "calendar": "calendario-propio"}
    for m in modulos(vivo["flow"]):
        for p in [p for p in m.datos["metadata"].get("parameters") or [] if p["name"].startswith("__IMT")]:
            m.datos["parameters"][p["name"]] = numero.setdefault(p["type"], 55)
        for campo in propios.keys() & m.mapa.keys():
            m.datos["mapper"][campo] = propios[campo]
    vivo["flow"][1].pop("filter", None)  # el escenario publicado todavía no filtra

    listo = preparar(copy.deepcopy(plano), vivo, "987654321")
    texto = json.dumps(listo)
    assert "YOUR_" not in texto.replace("YOUR_GOOGLE_ACCOUNT_EMAIL", "")
    for m in modulos(listo["flow"]):
        for p in [p for p in m.datos["metadata"].get("parameters") or [] if p["name"].startswith("__IMT")]:
            assert m.datos["parameters"][p["name"]] == numero[p["type"]], m.id
    assert simular(listo, mensaje(de="987654321")).respuestas and not simular(listo, mensaje()).respuestas
    assert limpiar(listo) == limpiar(copy.deepcopy(plano))


def test_preparar_avisa_si_al_escenario_le_falta_una_conexion(plano):
    with pytest.raises(ValueError, match="no tiene una conexión"):
        preparar(copy.deepcopy(plano), plano, "987654321")


def test_preparar_pide_un_id_numerico(plano):
    with pytest.raises(ValueError, match="número"):
        preparar(copy.deepcopy(plano), plano, "@usuario")
