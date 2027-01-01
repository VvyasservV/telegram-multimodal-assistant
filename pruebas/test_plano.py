"""El bot de Make, probado sin Make: a quién atiende, qué guarda y qué contesta."""

import copy
import json
from pathlib import Path

import pytest

from herramientas.plano import HOY, USUARIO, abrir, limpiar, modulos, preparar, revisar, simular

RUTA = Path(__file__).parents[1] / "make/gastos-telegram.blueprint.json"
VOZ, FOTO, ENTIENDE, RESPONDE = 12, 22, 32, 74  # módulos de Gemini
GASTO = {"fecha": "2026-12-31", "hora": "10:00", "tienda": "Tienda Inventada", "descripcion": "café", "total": "45", "categoria": "Alimentación"}
ACCIONES = ["gasto", "consulta", "recordatorio", "agenda", "corregir", "borrar", "ayuda", "conversar"]
TICKET = {"result": "TICKET\nTienda Inventada, 45 pesos"}


@pytest.fixture
def plano():
    return abrir(RUTA)


def mensaje(tipo="texto", de=USUARIO, chat="private", numero=7, **extra):
    cuerpo = {"texto": {"text": "hola"}, "voz": {"attachment": {"type": "Voice"}}, "foto": {"attachment": {"type": "Photo"}}}[tipo]
    return {"message_id": numero, "from": {"id": de}, "chat": {"id": "1", "type": chat}, **cuerpo, **extra}


def entiende(accion, **mas):
    campos = {**GASTO, "id": "T7", "periodo": "2026-12", "respuesta": "Hola, ¿qué necesitas?", "inicio": "2027-01-02T09:00:00", "fin": "2027-01-02T09:30:00", **mas}
    return {VOZ: {"result": "algo dicho"}, FOTO: TICKET, ENTIENDE: {"result": {"accion": accion, **campos}}, RESPONDE: {"result": "Gastaste 45."}}


def fila(id="T7", fecha="2026-12-31", tienda="Tienda Inventada", total="45", categoria="Alimentación"):
    return {"0": id, "1": fecha, "2": "10:00", "3": tienda, "4": "café", "5": total, "6": categoria, "7": "-"}


def test_el_escenario_pasa_la_revision(plano):
    assert revisar(plano) == []


def test_los_limites_de_busqueda_son_numeros(plano):
    limites = {m.id: m.mapa["limit"] for m in modulos(plano["flow"]) if "limit" in m.mapa}
    assert limites and all(type(v) is int for v in limites.values()), limites


def test_solo_usa_modelos_gratuitos_de_gemini(plano):
    usados = {m.mapa["model"] for m in modulos(plano["flow"]) if "model" in m.mapa}
    assert usados == {"gemini-3.5-flash-lite", "gemini-3.6-flash"}
    assert "openai" not in json.dumps(plano)
    for malo in ("gpt-6-luna", "gemini-4-carbon", "gemini-3.1-flash-lite"):
        otro = copy.deepcopy(plano)
        next(m for m in modulos(otro["flow"]) if m.id == ENTIENDE).datos["mapper"]["model"] = malo
        assert any(malo in f for f in revisar(otro))


@pytest.mark.parametrize("tipo", ["texto", "voz", "foto"])
@pytest.mark.parametrize(("de", "chat"), [("999", "private"), (USUARIO, "group"), (USUARIO, "supergroup")])
def test_a_un_extranio_o_un_grupo_no_lo_atiende(plano, tipo, de, chat):
    r = simular(plano, mensaje(tipo, de, chat), entiende("consulta"))
    assert r.corrieron == [1] and r.respuestas == []


@pytest.mark.parametrize("tipo", ["texto", "voz", "foto"])
@pytest.mark.parametrize("accion", [*ACCIONES, "GASTO", "", "otra cosa"])
def test_cada_mensaje_recibe_una_respuesta(plano, tipo, accion):
    for filas in ([], [fila()]):
        respuestas = simular(plano, mensaje(tipo), entiende(accion), filas).respuestas
        assert len(respuestas) == 1 and respuestas[0].strip()


@pytest.mark.parametrize("adjunto", ["Document", "Video", "Sticker", "Location"])
def test_lo_que_no_sabe_leer_tambien_se_contesta(plano, adjunto):
    msj = mensaje()
    del msj["text"]
    r = simular(plano, {**msj, "attachment": {"type": adjunto}}, entiende("gasto"))
    assert len(r.respuestas) == 1 and r.llamadas == 0 and r.filas == []


@pytest.mark.parametrize(("tipo", "llamadas"), [("texto", 1), ("voz", 2), ("foto", 2)])
def test_el_mismo_gasto_se_guarda_una_vez(plano, tipo, llamadas):
    filas = []
    for vuelta in range(3):
        r = simular(plano, mensaje(tipo, numero=7 + vuelta), entiende("gasto"), filas)
        filas = r.filas
        assert len(filas) == 1 and len(r.respuestas) == 1 and r.llamadas == llamadas
        assert ("ya estaba" in r.respuestas[0]) == (vuelta > 0)
    assert filas[0]["0"] == "T7" and filas[0]["2"] == "10:00" and filas[0]["5"] == "45"


def test_los_centavos_no_duplican_el_gasto_ni_cambian_al_corregir(plano):
    primero = simular(plano, mensaje(), entiende("gasto", total="12.50"))
    otra_vez = simular(plano, mensaje(numero=8), entiende("gasto", total="12.50"), primero.filas)
    assert len(otra_vez.filas) == 1 and "ya estaba" in otra_vez.respuestas[0]
    nada = dict.fromkeys(GASTO, "")
    r = simular(plano, mensaje(), entiende("corregir", **{**nada, "tienda": "Otra"}), primero.filas)
    assert (r.filas[0]["3"], r.filas[0]["5"]) == ("Otra", "12.5")
    r = simular(plano, mensaje(), entiende("corregir", **{**nada, "total": "54.50"}), primero.filas)
    assert r.filas[0]["5"] == "54.5" and "$54.5" in r.respuestas[0]


def test_el_ticket_guarda_su_foto_y_lo_escrito_no(plano):
    assert simular(plano, mensaje("foto"), entiende("gasto")).filas[0]["7"] == "https://drive.example/foto"
    assert simular(plano, mensaje("texto"), entiende("gasto")).filas[0]["7"] == "-"


@pytest.mark.parametrize("total", ["", "0"])
def test_un_gasto_sin_monto_no_se_guarda(plano, total):
    r = simular(plano, mensaje(), entiende("gasto", total=total))
    assert r.filas == [] and len(r.respuestas) == 1 and "cuánto" in r.respuestas[0]


def test_una_foto_que_no_es_ticket_se_contesta_y_no_guarda_nada(plano):
    r = simular(plano, mensaje("foto"), {**entiende("gasto"), FOTO: {"result": "La respuesta es 4."}})
    assert r.respuestas == ["La respuesta es 4."]
    assert (r.filas, r.subidas, r.llamadas) == ([], 0, 1)


def test_el_total_lo_suma_el_escenario_y_no_el_modelo(plano):
    filas = [fila("T1", total="100.5"), fila("T2", total="20", categoria="Transporte"), fila("T3", "2026-11-30", total="900"), fila("BORRADO", total="0")]
    for categoria, total in (("todas", "120.5"), ("Alimentación", "100.5"), ("Transporte", "20")):
        r = simular(plano, mensaje(), entiende("consulta", categoria=categoria), filas)
        assert f"Total ya calculado: {total}\n" in r.pedidos[RESPONDE]
        assert "900" not in r.pedidos[RESPONDE]


def test_sin_gastos_lo_dice(plano):
    assert "Total ya calculado: 0\n" in simular(plano, mensaje(), entiende("consulta")).pedidos[RESPONDE]


def test_borrar_saca_el_gasto_de_la_suma_y_deja_registrarlo_otra_vez(plano):
    r = simular(plano, mensaje(), entiende("borrar"), [fila(), fila("T8", tienda="Otra")])
    assert [f["0"] for f in r.filas] == ["BORRADO", "T8"] and r.filas[0]["5"] == "0"
    assert "45" in r.respuestas[0]  # dice qué borró
    assert len(simular(plano, mensaje(numero=9), entiende("gasto"), r.filas).filas) == 3


def test_corregir_cambia_solo_lo_que_se_pidio(plano):
    nada = dict.fromkeys(GASTO, "")
    r = simular(plano, mensaje(), entiende("corregir", **{**nada, "total": "54"}), [fila(), fila("T8", tienda="Otra")])
    assert r.filas == [fila(total="54"), fila("T8", tienda="Otra")] and "54" in r.respuestas[0]


@pytest.mark.parametrize("accion", ["borrar", "corregir"])
@pytest.mark.parametrize("numero", ["T99", "", "BORRADO"])
def test_un_numero_que_no_existe_no_toca_nada(plano, accion, numero):
    filas = [fila(), fila("BORRADO", total="0"), fila("")]
    r = simular(plano, mensaje(), entiende(accion, id=numero, total="1"), filas)
    assert r.filas == filas and len(r.respuestas) == 1 and "No encontré" in r.respuestas[0]


def test_agenda_con_y_sin_eventos(plano):
    eventos = [{"summary": "Dentista", "start": "2027-01-02T09:00:00"}, {"summary": "Junta", "start": "2027-01-02T12:00:00"}]
    r = simular(plano, mensaje(), entiende("agenda"), eventos=eventos)
    assert len(r.respuestas) == 1 and "Dentista" in r.respuestas[0] and "Junta" in r.respuestas[0]
    assert "No tienes nada" in simular(plano, mensaje(), entiende("agenda")).respuestas[0]


def test_el_recordatorio_se_crea_y_gemini_sabe_que_dia_es(plano):
    r = simular(plano, mensaje(), entiende("recordatorio"))
    assert r.eventos == 1 and HOY in r.pedidos[ENTIENDE]


@pytest.mark.parametrize("accion", ["recordatorio", "agenda"])
def test_el_calendario_recibe_fechas_en_hora_de_mexico(plano, accion):
    assert simular(plano, mensaje(), entiende(accion)).horario == ("2027-01-02T15:00:00Z", "2027-01-02T15:30:00Z")


def test_las_respuestas_de_gemini_salen_sin_negritas_de_markdown(plano):
    consulta = entiende("consulta") | {RESPONDE: {"result": "Llevas 45.\n**Detalle:**\n* café 45\n**Fin**"}}
    casos = [
        (mensaje(), consulta),
        (mensaje(), entiende("conversar", respuesta="**Hola**, son 3*4")),
        (mensaje("foto"), entiende("gasto") | {FOTO: {"result": "**Paso 1:** 3*4 = 12"}}),
    ]
    for entrada, modelo in casos:
        respuesta = simular(plano, entrada, modelo).respuestas[0]
        assert "**" not in respuesta and "*" in respuesta


def test_el_texto_que_empieza_con_igual_no_llega_como_formula(plano):
    r = simular(plano, mensaje(), entiende("gasto", tienda="=IMPORTXML(1)", descripcion="+1"))
    assert len(r.filas) == 1 and all(not str(v).startswith(("=", "+", "@")) for v in r.filas[0].values())


def test_ningun_fallo_apaga_el_bot_ni_deja_sin_respuesta(plano):
    casos = [(mensaje(t), entiende(a)) for t in ("texto", "voz", "foto") for a in ACCIONES]
    casos += [(mensaje("foto"), {FOTO: {"result": "Es un paisaje."}})]
    tipos = {m.id: m.tipo for m in modulos(plano["flow"])}
    probados = set()
    for msj, salidas in casos:
        for filas in ([], [fila()]):
            corrieron = simular(plano, msj, salidas, filas).corrieron
            assert len(corrieron) > 3
            for falla in corrieron[1:]:
                if tipos[falla].startswith(("builtin:", "util:")):
                    continue
                probados.add(falla)
                r = simular(plano, msj, salidas, filas, fallan={falla})
                assert not r.apagado, falla
                assert len(r.respuestas) == (0 if tipos[falla] == "telegram:SendReplyMessage" else 1), falla
    assert len(probados) >= 20


def test_limpiar_quita_lo_de_quien_exporta(plano):
    sucio = copy.deepcopy(plano)
    for m in modulos(sucio["flow"]):
        for clave in m.datos.get("parameters") or {}:
            if clave.startswith("__IMT"):
                m.datos["parameters"][clave] = 123456
        for campo in ("spreadsheetId", "folderId", "calendar"):
            if campo in m.mapa:
                m.datos["mapper"][campo] = "persona@inventada.example"
    sucio["flow"][1]["filter"]["conditions"][0][0]["b"] = "123456789"
    assert revisar(sucio) != []
    limpio = limpiar(sucio)
    assert "inventada" not in json.dumps(limpio) and "123456" not in json.dumps(limpio)
    assert revisar(limpio) == []


def vivo_de_prueba(plano):
    vivo = copy.deepcopy(plano)
    numero = {}
    propios = {"spreadsheetId": "hoja-propia", "folderId": "carpeta-propia", "calendar": "calendario-propio"}
    for m in modulos(vivo["flow"]):
        for p in [p for p in m.datos["metadata"].get("parameters") or [] if p["name"].startswith("__IMT")]:
            m.datos["parameters"][p["name"]] = numero.setdefault(p["type"], 11 * (len(numero) + 1))
        for campo in propios.keys() & m.mapa.keys():
            m.datos["mapper"][campo] = propios[campo]
    vivo["flow"][1].pop("filter", None)  # el escenario publicado todavía no filtra
    return vivo, numero


def test_preparar_repone_lo_propio_y_limpiar_lo_vuelve_a_quitar(plano):
    vivo, numero = vivo_de_prueba(plano)
    listo = preparar(copy.deepcopy(plano), vivo, "987654321")
    assert "YOUR_" not in json.dumps(listo)
    for m in modulos(listo["flow"]):
        for p in [p for p in m.datos["metadata"].get("parameters") or [] if p["name"].startswith("__IMT")]:
            assert m.datos["parameters"][p["name"]] == numero[p["type"]], m.id
    salidas = entiende("ayuda")
    assert simular(listo, mensaje(de="987654321"), salidas).respuestas and not simular(listo, mensaje(), salidas).respuestas
    assert limpiar(listo) == limpiar(copy.deepcopy(plano))


def test_preparar_explica_que_falta_la_conexion_de_gemini(plano):
    vivo, _ = vivo_de_prueba(plano)
    for m in modulos(vivo["flow"]):
        if m.tipo.startswith("gemini"):
            m.datos["parameters"] = {"__IMTCONN__": None}
    with pytest.raises(ValueError, match="Gemini"):
        preparar(copy.deepcopy(plano), vivo, "987654321")


def test_preparar_pide_un_id_numerico(plano):
    with pytest.raises(ValueError, match="número"):
        preparar(copy.deepcopy(plano), plano, "@usuario")
