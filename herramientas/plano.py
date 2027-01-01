"""Lee, revisa y simula el escenario de Make sin abrir Make ni llamar a ningún servicio.

    python herramientas/plano.py revisar make/gastos-telegram.blueprint.json
    python herramientas/plano.py limpiar EXPORT.json make/gastos-telegram.blueprint.json
    python herramientas/plano.py preparar MI_ESCENARIO.json make/gastos-telegram.blueprint.json gastos.privado.json MI_ID_DE_TELEGRAM
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

# Gratuitos y sin fecha de apagado: https://ai.google.dev/gemini-api/docs/pricing, consultado el 1-ene-2027
GRATUITOS = {"gemini-3.5-flash-lite", "gemini-3.6-flash"}
DATOS = {
    "correo": re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
    "token de Telegram": re.compile(r"\b\d{8,10}:[\w-]{35}\b"),
    "llave de Gemini": re.compile(r"\bAIza[\w-]{30,}"),
    "ID de Google": re.compile(r"(?<![\w-])(?=[\w-]*\d)(?=[\w-]*[A-Z])[\w-]{33,}(?![\w-])"),
}
MARCADORES = {"spreadsheetId": "YOUR_SPREADSHEET_ID", "folderId": "YOUR_DRIVE_FOLDER_ID", "calendar": "YOUR_CALENDAR_ID"}
USUARIO = "YOUR_TELEGRAM_USER_ID"
REFERENCIA = re.compile(r"(?<![\w.`\"-])(\d+)\.(?=[a-z`])")


@dataclass
class Modulo:
    datos: dict
    antes: tuple[int, ...]  # módulos que ya corrieron cuando le toca a este
    en_error: bool = False

    @property
    def id(self) -> int:
        return self.datos["id"]

    @property
    def tipo(self) -> str:
        return self.datos["module"]

    @property
    def mapa(self) -> dict:
        return self.datos.get("mapper") or {}


def abrir(ruta: str | Path) -> dict:
    return json.loads(Path(ruta).read_text(encoding="utf8"))


def modulos(flujo: list[dict], antes: tuple[int, ...] = (), en_error: bool = False) -> Iterator[Modulo]:
    for m in flujo:
        yield Modulo(m, antes, en_error)
        yield from modulos(m.get("onerror") or [], (*antes, m["id"]), True)
        antes = (*antes, m["id"])
        for ruta in m.get("routes") or []:
            yield from modulos(ruta["flow"], antes, en_error)


def sale_a_la_red(m: Modulo) -> bool:
    return not m.tipo.startswith(("builtin:", "util:")) and m.tipo != "telegram:WatchUpdates"


# --- revisar ----------------------------------------------------------------------------------------


def revisar(plano: dict) -> list[str]:
    todos = list(modulos(plano["flow"]))
    fallas, vistos = [], set()
    for m in todos:
        def falla(texto: str, m: Modulo = m) -> None:
            fallas.append(f"módulo {m.id} ({m.tipo}): {texto}")

        if m.id in vistos:
            falla("el id está repetido")
        vistos.add(m.id)
        if any(v is not None for k, v in (m.datos.get("parameters") or {}).items() if k.startswith("__IMT")):
            falla("conserva la conexión de quien lo exportó")
        for campo, marcador in MARCADORES.items():
            if campo in m.mapa and m.mapa[campo] != marcador:
                falla(f"{campo} debe ser {marcador}")
        if (modelo := m.mapa.get("model")) and modelo not in GRATUITOS:
            falla(f"{modelo} no está entre los modelos gratuitos de Gemini")
        if m.mapa.get("parseMode"):
            falla("Telegram rechaza el mensaje si el formato viene mal cerrado")
        if re.search(r"año actual es|siempre 20\d\d", json.dumps(m.mapa, ensure_ascii=False)):
            falla("tiene el año escrito a mano")
        if "fecha" in _campos(m) and "now" not in json.dumps(m.mapa.get("contents")):
            falla("pide una fecha sin decirle al modelo qué día es")
        if sale_a_la_red(m) and not m.en_error and not m.datos.get("onerror"):
            falla("sin manejador de errores: un fallo apaga el bot")
        for ruta in m.datos.get("routes") or []:
            if not (ruta["flow"][0].get("filter") or {}).get("conditions"):
                falla(f"la ruta del módulo {ruta['flow'][0]['id']} no tiene filtro, así que corre siempre")
        usados = {int(n) for n in REFERENCIA.findall(json.dumps([m.datos.get("mapper"), m.datos.get("filter")], ensure_ascii=False))}
        if sobran := sorted(usados - set(m.antes)):
            falla(f"usa datos de {sobran}, que no corre antes")
    entrada = plano["flow"][1].get("filter") or {}
    if USUARIO not in json.dumps(entrada) or "chat.type" not in json.dumps(entrada):
        fallas.append("la entrada no limita quién puede usar el bot")
    texto = json.dumps(plano, ensure_ascii=False)
    fallas += [f"parece haber un dato privado: {que}" for que, patron in DATOS.items() if patron.search(texto)]
    return fallas


def _campos(m: Modulo) -> set[str]:
    return {p["property_name"] for p in m.mapa.get("responseSchema") or []}


# --- limpiar ----------------------------------------------------------------------------------------


def limpiar(plano: dict) -> dict:
    """Quita de un export lo que identifica a quien lo hizo. Lo que no reconoce lo señala `revisar`."""
    for m in modulos(plano["flow"]):
        restaurar = (m.datos.get("metadata") or {}).get("restore") or {}
        for parametros in (m.datos.get("parameters"), restaurar.get("parameters")):
            for clave in parametros or {}:
                if clave.startswith("__IMT"):
                    parametros[clave] = None
        for campo, marcador in MARCADORES.items():
            if campo in m.mapa:
                m.datos["mapper"][campo] = marcador
            (restaurar.get("expect") or {}).pop(campo, None)
    for grupo in (plano["flow"][1].get("filter") or {}).get("conditions") or []:
        for c in grupo:
            if "from.id" in c["a"]:
                c["b"] = USUARIO
    return plano


# --- preparar ---------------------------------------------------------------------------------------


def _conexiones(m: Modulo) -> list[dict]:
    return [p for p in (m.datos.get("metadata") or {}).get("parameters") or [] if p["name"].startswith("__IMT")]


def preparar(plano: dict, vivo: dict, usuario: str) -> dict:
    """Pone en el escenario del repositorio las conexiones y los ID del tuyo. El resultado es privado."""
    if not usuario.isdigit():
        raise ValueError("el ID de Telegram es un número, no el nombre de usuario")
    conexiones, propios = {}, {}
    for m in modulos(vivo["flow"]):
        for p in _conexiones(m):
            if (valor := (m.datos.get("parameters") or {}).get(p["name"])) is not None:
                conexiones.setdefault(p["type"], valor)
        for campo in MARCADORES.keys() & m.mapa.keys():
            propios.setdefault(campo, m.mapa[campo])
    for m in modulos(plano["flow"]):
        for p in _conexiones(m):
            if p["type"] not in conexiones:
                que = "Gemini" if "gemini" in p["type"] else p["type"]
                raise ValueError(f"tu escenario no tiene una conexión de {que}; agrégala a cualquier módulo en Make y expórtalo otra vez")
            m.datos["parameters"][p["name"]] = conexiones[p["type"]]
        for campo in MARCADORES.keys() & m.mapa.keys():
            m.datos["mapper"][campo] = propios[campo]
    for c in plano["flow"][1]["filter"]["conditions"][0]:
        if "from.id" in c["a"]:
            c["b"] = usuario
    return plano


# --- simular ----------------------------------------------------------------------------------------

HOY = "2026-12-31"
FICHA = re.compile(r'\s*(?:"(?P<texto>[^"]*)"|(?P<ref>\d+(?:\.(?:`[^`]*`|\w+)(?:\[\])?)+)|(?P<numero>\d+)|(?P<nombre>\w+)|(?P<signo>[();=]))')


@dataclass
class Resultado:
    corrieron: list[int] = field(default_factory=list)
    respuestas: list[str] = field(default_factory=list)
    filas: list[dict] = field(default_factory=list)
    pedidos: dict[int, str] = field(default_factory=dict)  # lo que recibió cada módulo de Gemini
    variables: dict[str, str] = field(default_factory=dict)
    subidas: int = 0
    eventos: int = 0
    horario: tuple[str, str] | None = None  # inicio y fin que recibió Calendar
    llamadas: int = 0
    apagado: bool = False


class _Apagado(Exception):
    pass


@dataclass
class _Mundo:
    r: Resultado
    modelo: dict[int, dict]
    eventos: list[dict]
    fallan: set[int]


def simular(
    plano: dict, mensaje: dict, modelo: dict[int, dict] | None = None, filas: list[dict] = (), eventos: list[dict] = (), fallan: set[int] = frozenset()
) -> Resultado:
    """Recorre el escenario con salidas de Gemini puestas a mano.

    Supone que una búsqueda sin coincidencias entrega un paquete de longitud 0.
    """
    r = Resultado(filas=[dict(f) for f in filas])
    try:
        _correr(plano["flow"], {1: {"message": mensaje}}, _Mundo(r, modelo or {}, list(eventos), fallan))
    except _Apagado:
        r.apagado = True
    return r


def _correr(flujo: list[dict], datos: dict, w: _Mundo) -> None:
    for i, m in enumerate(flujo):
        if not _pasa(m.get("filter"), datos):
            return
        w.r.corrieron.append(m["id"])
        if m["id"] in w.fallan:
            if not m.get("onerror"):
                raise _Apagado
            _correr(m["onerror"], datos, w)
            return
        if m["module"] == "builtin:BasicRouter":
            for ruta in m["routes"]:
                _correr(ruta["flow"], datos, w)
            return
        salidas, resto = _ejecutar(m, datos, w), flujo[i + 1 :]
        if resto and resto[0]["module"] in ("util:TextAggregator", "util:FunctionAggregator2"):
            agrega, resto = resto[0], resto[1:]
            w.r.corrieron.append(agrega["id"])
            valores = [_valor(agrega["mapper"]["value"], {**datos, m["id"]: s}) for s in salidas]
            unido = {"text": "\n".join(valores)} if "Text" in agrega["module"] else {"result": f"{sum(float(v or 0) for v in valores):g}"}
            datos, salidas, m = {k: v for k, v in datos.items() if k != m["id"]}, [unido], agrega
        for salida in salidas:
            _correr(resto, {**datos, m["id"]: salida}, w)
        return


def _ejecutar(m: dict, datos: dict, w: _Mundo) -> list[dict]:
    tipo, mapa, r = m["module"], m.get("mapper") or {}, w.r
    if "contents" in mapa:
        r.llamadas += 1
        r.pedidos[m["id"]] = "\n".join(_valor(p["text"], datos) for c in mapa["contents"] for p in c["parts"] if "text" in p)
        return [w.modelo.get(m["id"], {"result": "ok"})]
    if tipo == "util:SetVariables":
        r.variables |= {v["name"]: _valor(v["value"], datos) for v in mapa["variables"]}
    elif tipo == "util:GetVariables":
        return [{n: r.variables.get(n) for n in mapa["variables"]}]
    elif tipo == "telegram:SendReplyMessage":
        r.respuestas.append(_valor(mapa["text"], datos))
    elif tipo == "google-drive:uploadAFile":
        r.subidas += 1
        return [{"webViewLink": "https://drive.example/foto"}]
    elif tipo == "google-calendar:createAnEvent":
        r.eventos += 1
        r.horario = (_fecha(mapa["start"], datos), _fecha(mapa["end"], datos))
    elif tipo == "google-calendar:searchEvents":
        r.horario = (_fecha(mapa["timeMin"], datos), _fecha(mapa["timeMax"], datos))
        return [{**e, "__IMTLENGTH__": len(w.eventos)} for e in w.eventos] or [{"__IMTLENGTH__": 0}]
    elif tipo == "google-sheets:addRow":
        r.filas.append({k: _valor(v, datos) for k, v in mapa["values"].items()})
    elif tipo == "google-sheets:updateRow":
        r.filas[int(_valor(mapa["rowNumber"], datos)) - 2] |= {k: _valor(v, datos) for k, v in mapa["values"].items()}
    elif tipo == "google-sheets:filterRows":
        con_formato = mapa["valueRenderOption"] == "FORMATTED_VALUE"  # una hoja en español muestra 12,5
        leidas = [{**f, "5": _texto(f["5"]).replace(".", ",")} if con_formato else f for f in r.filas]
        halladas = [{**f, "__ROW_NUMBER__": n} for n, f in enumerate(leidas, 2) if _coincide(f, mapa["filter"], datos)][: int(mapa["limit"])]
        return [{**f, "__IMTLENGTH__": len(halladas)} for f in halladas] or [{"__IMTLENGTH__": 0}]
    return [datos.get(m["id"], {})]


def _coincide(fila: dict, filtro: list[list[dict]], datos: dict) -> bool:
    celda = {0: {str(k): v for k, v in fila.items()}}
    return any(all(_cumple({**c, "a": f"{{{{0.`{ord(c['a']) - 65}`}}}}"}, {**datos, **celda}) for c in grupo) for grupo in filtro)


def _valor(plantilla: object, datos: dict) -> str:
    """Resuelve una plantilla de Make. Cubre solo las funciones que usa este escenario."""
    return re.sub(r"\{\{(.+?)\}\}", lambda m: _texto(_expresion(_fichas(m[1]), datos)), str(plantilla))


def _texto(v: object) -> str:
    return "" if v is None else f"{v:g}" if isinstance(v, float) else str(v)


def _fecha(plantilla: str, datos: dict) -> str:
    """Calendar rechaza el texto suelto: pide una fecha ya convertida, que Make muestra en UTC."""
    valor = _valor(plantilla, datos)
    if not valor.endswith("Z"):
        raise ValueError(f"{valor!r} no es una fecha válida para Calendar")
    return valor


def _leer_fecha(texto: object, formato: str, zona: str) -> str:
    if formato != "YYYY-MM-DDTHH:mm:ss":
        raise ValueError(f"no conozco el formato {formato!r}")
    local = datetime.strptime(_texto(texto), "%Y-%m-%dT%H:%M:%S").replace(tzinfo=ZoneInfo(zona))
    return local.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _reemplazar(texto: object, patron: str, por: str) -> str:
    regla, _, marcas = patron.removeprefix("/").rpartition("/")
    return re.sub(regla, por, _texto(texto), count=0 if "g" in marcas else 1)


def _fichas(codigo: str) -> list[tuple[str, str]]:
    fichas, pos = [], 0
    while pos < len(codigo.rstrip()):
        if not (m := FICHA.match(codigo, pos)):
            raise ValueError(f"no entiendo la fórmula {codigo!r}")
        fichas.append((m.lastgroup, m[m.lastgroup]))
        pos = m.end()
    return fichas


def _expresion(fichas: list[tuple[str, str]], datos: dict) -> object:
    clase, texto = fichas.pop(0)
    if clase == "ref":
        modulo, *partes = re.findall(r"`[^`]*`|\w+", texto)
        valor: object = datos.get(int(modulo), {})
        for parte in partes:
            valor = valor.get(parte.strip("`")) if isinstance(valor, dict) else None
    elif clase == "nombre" and fichas and fichas[0] == ("signo", "("):
        fichas.pop(0)
        args = [_expresion(fichas, datos)]
        while fichas.pop(0) == ("signo", ";"):
            args.append(_expresion(fichas, datos))
        valor = FUNCIONES[texto](*args)
    else:
        valor = HOY if texto == "now" else texto
    if fichas and fichas[0] == ("signo", "="):
        fichas.pop(0)
        return _texto(valor) == _texto(_expresion(fichas, datos))
    return valor


FUNCIONES = {
    "if": lambda si, a, b: a if si else b,
    "ifempty": lambda a, b: b if a in (None, "") else a,
    "get": lambda a, k: (a or {}).get(k),
    "last": lambda a: (a or [None])[-1],
    "trim": lambda a: _texto(a).strip(),
    "lower": lambda a: _texto(a).lower(),
    "upper": lambda a: _texto(a).upper(),
    "substring": lambda a, desde, hasta: _texto(a)[int(desde) : int(hasta)],
    "parseNumber": lambda a: float(_texto(a) or 0),
    "formatDate": lambda a, *_: a,
    "parseDate": _leer_fecha,
    "replace": lambda a, patron, por: _reemplazar(a, patron, por) if patron.startswith("/") else _texto(a).replace(patron, por, 1),
}


def _pasa(filtro: dict | None, datos: dict) -> bool:
    grupos = (filtro or {}).get("conditions") or []
    return not grupos or any(all(_cumple(c, datos) for c in grupo) for grupo in grupos)


def _cumple(c: dict, datos: dict) -> bool:
    a, b, o = _valor(c["a"], datos), _valor(c.get("b", ""), datos), c["o"]
    if o in ("exist", "notexist"):
        return (a != "") == (o == "exist")
    if o == "number:greater":
        return float(a or 0) > float(b)
    if o.endswith(":ci"):
        a, b, o = a.lower(), b.lower(), o[:-3]
    return {"text:equal": a == b, "text:notequal": a != b, "text:contain": b in a, "text:notcontain": b not in a}[o]


def _guardar(plano: dict, ruta: str) -> None:
    Path(ruta).write_text(json.dumps(plano, ensure_ascii=False, indent=2), encoding="utf8", newline="\r\n")  # como lo exporta Make


def principal(argumentos: list[str]) -> int:
    match argumentos:
        case ["revisar", ruta]:
            fallas = revisar(abrir(ruta))
        case ["limpiar", origen, destino]:
            plano = limpiar(abrir(origen))
            _guardar(plano, destino)
            fallas = revisar(plano)
        case ["preparar", vivo, origen, destino, usuario]:
            try:
                _guardar(preparar(abrir(origen), abrir(vivo), usuario), destino)
            except ValueError as e:
                print(f"No se pudo preparar: {e}.")
                return 1
            print(f"Listo para importar en Make: {destino}. Tiene tus ID; no lo subas al repositorio.")
            return 0
        case _:
            print(__doc__)
            return 2
    print("\n".join(fallas) or "Sin problemas.")
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
