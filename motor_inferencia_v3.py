# -*- coding: utf-8 -*-
"""
Tablero semántico (tableaux) a partir de reglas en español.

Uso:
    pip install streamlit plotly pandas
    streamlit run tablero_semantico.py

Flujo:
    texto en español -> proposiciones simples (p, q, r...) -> fórmulas (¬ ∧ ∨ → ↔)
    -> tablero semántico (se supone que TODAS las reglas son verdaderas)
    -> ramas abiertas (modelos) / ramas cerradas (✕)
"""

import heapq
import re
import unicodedata

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

# ----------------------------------------------------------------------------
# 1. FÓRMULAS (árbol sintáctico con tuplas)
#    ('atomo', 'p') | ('no', f) | ('y', a, b) | ('o', a, b) | ('si', a, b) | ('sii', a, b)
# ----------------------------------------------------------------------------
SIMBOLOS = {"y": "∧", "o": "∨", "si": "→", "sii": "↔"}
PRIORIDAD = {"sii": 1, "si": 2, "o": 3, "y": 4, "no": 5, "atomo": 6}


def a_texto(f):
    """Convierte una fórmula a texto, con paréntesis solo cuando hacen falta."""
    tipo = f[0]
    if tipo == "atomo":
        return f[1]
    if tipo == "no":
        hijo = f[1]
        if hijo[0] in ("atomo", "no"):
            return "¬" + a_texto(hijo)
        return "¬(" + a_texto(hijo) + ")"

    def envolver(h):
        if h[0] in ("atomo", "no"):
            return a_texto(h)
        if h[0] == tipo and tipo in ("y", "o"):  # asociativos: p ∧ q ∧ r
            return a_texto(h)
        return "(" + a_texto(h) + ")"  # cualquier otra combinación: paréntesis explícitos

    return f"{envolver(f[1])} {SIMBOLOS[tipo]} {envolver(f[2])}"


def evaluar(f, asignacion):
    tipo = f[0]
    if tipo == "atomo":
        return asignacion.get(f[1], False)
    if tipo == "no":
        return not evaluar(f[1], asignacion)
    a, b = evaluar(f[1], asignacion), evaluar(f[2], asignacion)
    return {"y": a and b, "o": a or b, "si": (not a) or b, "sii": a == b}[tipo]


# ----------------------------------------------------------------------------
# 2. ANALIZADOR DE LENGUAJE NATURAL (español)
# ----------------------------------------------------------------------------
LETRAS = list("pqrstuvwxyzabcdefghijklmno")


def sin_acentos(texto):
    """Quita acentos carácter por carácter (conserva la longitud)."""
    salida = []
    for c in texto:
        base = "".join(x for x in unicodedata.normalize("NFD", c) if not unicodedata.combining(x))
        salida.append(base[0] if base else c)
    return "".join(salida)


def limpiar(texto):
    texto = texto.strip().strip(".,;:!¡?¿").strip()
    return re.sub(r"\s+", " ", texto)


class TablaAtomos:
    """Misma idea escrita igual -> mismo átomo (se ignoran mayúsculas, acentos y puntuación)."""

    def __init__(self):
        self.por_clave = {}  # clave -> letra
        self.significado = {}  # letra -> texto original

    def obtener(self, texto):
        texto = limpiar(texto)
        if not texto:
            raise ValueError("Hay una proposición vacía (revisa conectores sobrantes).")
        clave = sin_acentos(texto).lower()
        if clave not in self.por_clave:
            n = len(self.por_clave)
            letra = LETRAS[n] if n < len(LETRAS) else f"p{n - len(LETRAS) + 1}"
            self.por_clave[clave] = letra
            self.significado[letra] = texto[0].upper() + texto[1:]
        return self.por_clave[clave]


PAT_SII = r"\s+(?:si\s+y\s+(?:solo|solamente)\s+si|sii)\s+"
PAT_SI = r"^(?:si\s+)?(.+?)\s*,?\s+entonces\s+(.+)$"
PAT_SI_COMA = r"^si\s+(.+?)\s*,\s+(.+)$"
PAT_NO_CIERTO = r"^no\s+es\s+(?:cierto|verdad|el\s+caso)\s+que\s+(.+)$"


def _dividir(texto, plano, patron):
    """Divide `texto` en las posiciones donde `patron` coincide en `plano`."""
    partes, inicio = [], 0
    for m in re.finditer(patron, plano):
        partes.append(texto[inicio:m.start()])
        inicio = m.end()
    partes.append(texto[inicio:])
    return partes


def _unir(tipo, formulas):
    resultado = formulas[0]
    for f in formulas[1:]:
        resultado = (tipo, resultado, f)
    return resultado


def analizar(texto, atomos):
    """Convierte una oración en español a fórmula. Precedencia (de menor a mayor):
    «si y solo si» < «si… entonces» < «o» < «y» < «no»."""
    texto = limpiar(texto)
    plano = sin_acentos(texto).lower()

    # «si y solo si»  ->  ↔
    partes = _dividir(texto, plano, PAT_SII)
    if len(partes) == 2:
        return ("sii", analizar(partes[0], atomos), analizar(partes[1], atomos))
    if len(partes) > 2:
        raise ValueError(f"Demasiados «si y solo si» en una misma regla: «{texto}»")

    # «si A entonces B»  ->  →
    m = re.match(PAT_SI, plano)
    if m:
        a = texto[m.start(1):m.end(1)]
        b = texto[m.start(2):m.end(2)]
        return ("si", analizar(a, atomos), analizar(b, atomos))
    m = re.match(PAT_SI_COMA, plano)
    if m:
        a = texto[m.start(1):m.end(1)]
        b = texto[m.start(2):m.end(2)]
        return ("si", analizar(a, atomos), analizar(b, atomos))
    if re.match(r"^si\s", plano):
        raise ValueError(f"Falta «entonces» (o una coma) en: «{texto}»")

    # «no es cierto que ...»  ->  ¬ de toda la oración
    m = re.match(PAT_NO_CIERTO, plano)
    if m:
        return ("no", analizar(texto[m.start(1):m.end(1)], atomos))

    # «o»  ->  ∨
    partes = _dividir(texto, plano, r"\s+o\s+")
    if len(partes) > 1:
        return _unir("o", [analizar(p, atomos) for p in partes])

    # «y»  ->  ∧
    partes = _dividir(texto, plano, r"\s+y\s+")
    if len(partes) > 1:
        return _unir("y", [analizar(p, atomos) for p in partes])

    # «no ...»  ->  ¬
    if re.match(r"^no\s+\S", plano):
        return ("no", analizar(texto[3:], atomos))

    return ("atomo", atomos.obtener(texto))


def separar_reglas(texto):
    """Una regla por línea (también se aceptan ';' o '.' como separador)."""
    reglas = []
    for linea in re.split(r"[\n;]+", texto):
        if linea.strip().startswith("#"):  # comentario
            continue
        for trozo in re.split(r"\.(?:\s+|$)", linea):
            if trozo.strip():
                reglas.append(trozo.strip())
    return reglas


# ----------------------------------------------------------------------------
# 3. TABLERO SEMÁNTICO
# ----------------------------------------------------------------------------
class Nodo:
    __slots__ = ("idx", "formula", "fid", "padre", "hijos", "etiqueta", "aplicada",
                 "cerrada", "contradiccion", "n_ab", "literal")

    def __init__(self, idx, formula, fid, padre, etiqueta):
        self.idx = idx
        self.formula = formula
        self.fid = fid  # identificador único de la fórmula (para comparar rápido)
        self.padre = padre
        self.hijos = []
        self.etiqueta = etiqueta  # "R1", "R2"... solo en la base de conocimiento
        self.aplicada = None  # número de paso en el que se desarrolló (✓)
        self.cerrada = False  # hoja cerrada (✕)
        self.contradiccion = None  # texto "p y ¬p"
        self.n_ab = 1  # ramas abiertas en el subárbol de este nodo
        self.literal = es_literal(formula)


def es_literal(f):
    return f[0] == "atomo" or (f[0] == "no" and f[1][0] == "atomo")


def neg(f):
    return ("no", f)


def clasificar(f):
    """Devuelve (tipo, nombre_regla, ramas). Cada rama es una lista de fórmulas en cadena.
    alfa: una sola rama | beta: varias ramas. None si es literal."""
    if es_literal(f):
        return None
    if f[0] == "y":
        return "alfa", "∧", [[f[1], f[2]]]
    if f[0] == "o":
        return "beta", "∨", [[f[1]], [f[2]]]
    if f[0] == "si":
        return "beta", "→", [[neg(f[1])], [f[2]]]
    if f[0] == "sii":
        return "beta", "↔", [[f[1], f[2]], [neg(f[1]), neg(f[2])]]
    # f = ¬g con g compuesta
    g = f[1]
    if g[0] == "no":
        return "alfa", "¬¬", [[g[1]]]
    if g[0] == "o":
        return "alfa", "¬∨", [[neg(g[1]), neg(g[2])]]
    if g[0] == "si":
        return "alfa", "¬→", [[g[1], neg(g[2])]]
    if g[0] == "y":
        return "beta", "¬∧", [[neg(g[1])], [neg(g[2])]]
    if g[0] == "sii":
        return "beta", "¬↔", [[g[1], neg(g[2])], [neg(g[1]), g[2]]]
    raise ValueError("Fórmula desconocida")


class Tablero:
    """Tablero semántico.

    - Una rama se CIERRA (✕) en cuanto aparece una fórmula y su negación: ahí se deja de dibujar.
    - eficiente=True no repite la expansión de una fórmula que la rama ya satisface
      (útil con muchas reglas); con eficiente=False se aplican las reglas «de libro».
    """

    MAX_NODOS = 20000

    def __init__(self, formulas, limite_pasos=None, eficiente=False, max_nodos=None):
        self.nodos = []
        self.pasos = []
        self.truncado = False
        self.completo = False
        self.raiz = None
        self.eficiente = eficiente
        self.max_nodos = max_nodos or self.MAX_NODOS
        self.reglas_dibujadas = 0
        self._ids = {}
        self._formulas = []
        self._alfa = []  # montículos de candidatos (ordenados por orden de creación)
        self._beta = []
        self._beta_lista = []  # mismos candidatos β, en orden (estrategia eficiente)

        # Base de conocimiento: una cadena R1, R2, ... que se detiene si ya hay contradicción
        cadena, ultimo = [], None
        for i, f in enumerate(formulas):
            ultimo = self._nuevo(f, ultimo, etiqueta=f"R{i + 1}")
            cadena.append(ultimo)
            self.reglas_dibujadas = i + 1
            if self._cerrar_si_contradice(ultimo):
                break
        valor = 0 if ultimo.cerrada else 1
        for n in cadena:
            n.n_ab = valor

        while True:
            if limite_pasos is not None and len(self.pasos) >= limite_pasos:
                break
            if len(self.nodos) > self.max_nodos:
                self.truncado = True
                break
            elegido = self._elegir()
            if elegido is None:
                self.completo = True
                break
            self._aplicar(elegido)
            if self.truncado:
                break

    # --- utilidades -----------------------------------------------------
    def _fid(self, f):
        i = self._ids.get(f)
        if i is None:
            i = len(self._formulas)
            self._ids[f] = i
            self._formulas.append(f)
        return i

    def _nuevo(self, formula, padre, etiqueta=""):
        nodo = Nodo(len(self.nodos) + 1, formula, self._fid(formula), padre, etiqueta)
        self.nodos.append(nodo)
        if padre is None:
            self.raiz = nodo
        else:
            padre.hijos.append(nodo)
        if not nodo.literal:
            tipo = clasificar(formula)[0]
            heapq.heappush(self._alfa if tipo == "alfa" else self._beta, nodo.idx)
            if tipo == "beta":
                self._beta_lista.append(nodo.idx)
        return nodo

    def _cerrar_si_contradice(self, nodo):
        """Cierra la rama si en el camino hay una fórmula contraria a la de `nodo`."""
        f = nodo.formula
        contrarios = set()
        if f[0] == "no":
            i = self._ids.get(f[1])
            if i is not None:
                contrarios.add(i)
        i = self._ids.get(("no", f))
        if i is not None:
            contrarios.add(i)
        if not contrarios:
            return False
        n = nodo.padre
        while n is not None:
            if n.fid in contrarios:
                pos = f if n.formula == ("no", f) else n.formula
                nodo.cerrada = True
                nodo.contradiccion = f"{a_texto(pos)} y {a_texto(('no', pos))}"
                return True
            n = n.padre
        return False

    def _hojas_abiertas(self, nodo):
        hojas, pila = [], [nodo]
        while pila:
            n = pila.pop()
            if n.n_ab <= 0:
                continue
            if not n.hijos:
                hojas.append(n)
            else:
                pila.extend(reversed(n.hijos))
        return hojas

    def _elegir(self):
        """Primero reglas α (no ramifican), luego β; dentro de cada tipo, de arriba hacia abajo.
        En la estrategia eficiente, entre las β se prefiere la que cierra una rama al instante."""
        monticulo = self._alfa
        while monticulo:
            nodo = self.nodos[monticulo[0] - 1]
            if nodo.aplicada is not None or nodo.n_ab <= 0:
                heapq.heappop(monticulo)
                continue
            return nodo
        if self.eficiente:
            return self._elegir_beta_eficiente()
        monticulo = self._beta
        while monticulo:
            nodo = self.nodos[monticulo[0] - 1]
            if nodo.aplicada is not None or nodo.n_ab <= 0:
                heapq.heappop(monticulo)
                continue
            return nodo
        return None

    VENTANA_FRENTE = 150
    VENTANA_COLA = 150

    def _contrarios(self, f):
        ids = set()
        if f[0] == "no":
            i = self._ids.get(f[1])
            if i is not None:
                ids.add(i)
        i = self._ids.get(("no", f))
        if i is not None:
            ids.add(i)
        return ids

    def _es_decisiva(self, nodo, cache):
        """¿Alguna alternativa de esta β se cierra al instante (o ya está satisfecha) en su primera rama abierta?"""
        hoja = nodo
        while hoja.hijos:
            hoja = next(h for h in hoja.hijos if h.n_ab > 0)
        camino = cache.get(hoja.idx)
        if camino is None:
            camino, x = set(), hoja
            while x is not None:
                camino.add(x.fid)
                x = x.padre
            cache[hoja.idx] = camino
        for cadena in clasificar(nodo.formula)[2]:
            if all(self._ids.get(f) in camino for f in cadena):
                return True
            for f in cadena:
                if self._contrarios(f) & camino:
                    return True
        return False

    def _elegir_beta_eficiente(self):
        """Revisa las β más antiguas y las más recientes; devuelve la primera «decisiva»
        (cierra una rama al instante) o, si no hay, la más antigua."""
        lista, cache = self._beta_lista, {}
        vivos, primero, i = [], None, 0
        while i < len(lista) and len(vivos) < self.VENTANA_FRENTE:
            nodo = self.nodos[lista[i] - 1]
            i += 1
            if nodo.aplicada is not None or nodo.n_ab <= 0:
                continue  # se descarta de la lista
            vivos.append(nodo.idx)
            if primero is None:
                primero = nodo
            if self._es_decisiva(nodo, cache):
                lista[:i] = vivos
                return nodo
        lista[:i] = vivos
        j, revisados = len(lista) - 1, 0
        while j >= len(vivos) and revisados < self.VENTANA_COLA:
            nodo = self.nodos[lista[j] - 1]
            if nodo.aplicada is not None or nodo.n_ab <= 0:
                if j == len(lista) - 1:
                    lista.pop()
                j -= 1
                continue
            revisados += 1
            if self._es_decisiva(nodo, cache):
                return nodo
            j -= 1
        return primero

    def _extender(self, hoja, cadena):
        """Cuelga una cadena de fórmulas bajo `hoja`; se detiene si aparece una contradicción."""
        actual, creados = hoja, []
        for f in cadena:
            actual = self._nuevo(f, actual)
            creados.append(actual)
            if self._cerrar_si_contradice(actual):
                break
        valor = 0 if actual.cerrada else 1
        for n in creados:
            n.n_ab = valor
        return actual

    def _ya_satisfecha(self, hoja, ramas):
        presentes, n = set(), hoja
        while n is not None:
            presentes.add(n.fid)
            n = n.padre
        for cadena in ramas:
            if all(self._ids.get(f) in presentes for f in cadena):
                return True
        return False

    def _aplicar(self, nodo):
        tipo, regla, ramas = clasificar(nodo.formula)
        paso = len(self.pasos) + 1
        hojas = self._hojas_abiertas(nodo)
        for hoja in hojas:
            if self.eficiente and self._ya_satisfecha(hoja, ramas):
                continue
            finales = [self._extender(hoja, cadena) for cadena in ramas]
            delta = sum(1 for e in finales if not e.cerrada) - 1
            if delta:
                n = hoja
                while n is not None:
                    n.n_ab += delta
                    n = n.padre
            if len(self.nodos) > self.max_nodos:
                self.truncado = True
                break
        nodo.aplicada = paso
        self.pasos.append({
            "paso": paso,
            "fórmula": (nodo.etiqueta + ": " if nodo.etiqueta else "") + a_texto(nodo.formula),
            "regla": regla,
            "tipo": "α (no ramifica)" if tipo == "alfa" else "β (ramifica)",
            "ramas afectadas": len(hojas),
        })

    # --- resultados -------------------------------------------------------
    def hojas(self):
        """Hojas de izquierda a derecha (mismo orden que el dibujo)."""
        resultado, pila = [], [self.raiz]
        while pila:
            n = pila.pop()
            if not n.hijos:
                resultado.append(n)
            else:
                pila.extend(reversed(n.hijos))
        return resultado

    def ramas_abiertas(self):
        return [h for h in self.hojas() if not h.cerrada]

    def ramas_cerradas(self):
        return [h for h in self.hojas() if h.cerrada]

    @staticmethod
    def literales(hoja):
        valores = {}
        n = hoja
        while n is not None:
            f = n.formula
            if f[0] == "atomo":
                valores[f[1]] = True
            elif f[0] == "no" and f[1][0] == "atomo":
                valores[f[1][1]] = False
            n = n.padre
        return valores


# ----------------------------------------------------------------------------
# 3b. SALIDA EN TEXTO
# ----------------------------------------------------------------------------
def modelo_texto(letras, valores):
    return ", ".join(f"{l} = {'V' if valores[l] else 'F'}" if l in valores else f"{l} = libre"
                     for l in letras)


def frase_modelo(significado, letras, valores):
    partes = []
    for l in letras:
        if l in valores:
            t = significado[l]
            t = t[0].lower() + t[1:]
            partes.append(t if valores[l] else "no " + t)
    return "; ".join(partes) if partes else "sin restricciones"


def _etiqueta_texto(n):
    t = (n.etiqueta + ": " if n.etiqueta else "") + a_texto(n.formula)
    return t + (" ✓" if n.aplicada is not None else "")


def lineas_arbol(raiz):
    """Árbol en texto (├── / └──), sin recursión para soportar árboles muy profundos."""
    salida, pila = [], [(raiz, "", "")]
    while pila:
        nodo, p1, p2 = pila.pop()
        actual, primero = nodo, True
        while True:
            salida.append((p1 if primero else p2) + _etiqueta_texto(actual))
            primero = False
            if len(actual.hijos) == 1:
                actual = actual.hijos[0]
                continue
            break
        if not actual.hijos:
            if actual.cerrada:
                salida.append(p2 + f"✕ rama cerrada ({actual.contradiccion})")
            else:
                salida.append(p2 + "● rama abierta")
        else:
            hs = actual.hijos
            for i in reversed(range(len(hs))):
                ultimo = i == len(hs) - 1
                pila.append((hs[i], p2 + ("└── " if ultimo else "├── "),
                             p2 + ("    " if ultimo else "│   ")))
    return salida


def informe_texto(atomos, tablero):
    letras = list(atomos.significado)
    lineas = ["=== ÁRBOL SEMÁNTICO ===", "(✓ fórmula aplicada, ✕ rama cerrada, ● rama abierta)", ""]
    lineas += lineas_arbol(tablero.raiz)
    abiertas, cerradas = tablero.ramas_abiertas(), tablero.ramas_cerradas()
    lineas += ["", "=== RESULTADO ==="]
    if not abiertas:
        lineas.append(f"La base es INCONSISTENTE: las {len(cerradas)} rama(s) se cierran. "
                      "Ninguna asignación hace verdaderas todas las reglas.")
    else:
        lineas.append(f"La base es CONSISTENTE: {len(abiertas)} rama(s) abierta(s) y {len(cerradas)} cerrada(s).")
        for i, hoja in enumerate(abiertas, 1):
            v = Tablero.literales(hoja)
            lineas += ["", f"Rama abierta {i}: {modelo_texto(letras, v)}",
                       f"Todas las reglas se cumplen cuando: {frase_modelo(atomos.significado, letras, v)}."]
    return "\n".join(lineas)


# ----------------------------------------------------------------------------
# 4. VISUALIZACIÓN CON PLOTLY
# ----------------------------------------------------------------------------
VERDE, ROJO, GRIS, AZUL = "#2e7d32", "#c62828", "#78909c", "#1565c0"
LIMITE_CAJAS_NODOS = 300  # por encima se usa el dibujo compacto
LIMITE_CAJAS_HOJAS = 40


def _posiciones(tablero):
    """Coordenadas (x, -nivel) de cada nodo, sin recursión. x = promedio de sus hijos."""
    orden, nivel, pila = [], {}, [(tablero.raiz, 0)]
    while pila:
        n, nv = pila.pop()
        orden.append(n)
        nivel[n.idx] = nv
        for h in reversed(n.hijos):
            pila.append((h, nv + 1))
    x, contador = {}, 0
    for n in orden:
        if not n.hijos:
            x[n.idx] = contador
            contador += 1
    for n in reversed(orden):
        if n.hijos:
            xs = [x[h.idx] for h in n.hijos]
            x[n.idx] = sum(xs) / len(xs)
    pos = {i: (x[i], -nivel[i]) for i in x}
    return pos, max(contador, 1), max(nivel.values())


def _etiqueta_nodo(n):
    texto = (n.etiqueta + ": " if n.etiqueta else "") + a_texto(n.formula)
    if n.aplicada is not None:
        texto += f"  ✓{n.aplicada}"
    return texto


def _aristas(tablero, pos):
    ex, ey = [], []
    for n in tablero.nodos:
        for h in n.hijos:
            ex += [pos[n.idx][0], pos[h.idx][0], None]
            ey += [pos[n.idx][1], pos[h.idx][1], None]
    return ex, ey


def _figura_compacta(tablero, pos, n_hojas, nivel_max):
    """Para árboles grandes: puntos con la fórmula al pasar el cursor (zoom y arrastre)."""
    ex, ey = _aristas(tablero, pos)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=ex, y=ey, mode="lines", line=dict(color="#b0bec5", width=1),
                             hoverinfo="skip", showlegend=False))
    grupos = {"reglas": ([], [], []), "internos": ([], [], []),
              "abiertas": ([], [], []), "cerradas": ([], [], [])}
    for n in tablero.nodos:
        x, y = pos[n.idx]
        if n.cerrada:
            g, extra = "cerradas", f"<br>✕ {n.contradiccion}"
        elif not n.hijos:
            g, extra = "abiertas", "<br>● rama abierta"
        elif n.etiqueta:
            g, extra = "reglas", ""
        else:
            g, extra = "internos", ""
        grupos[g][0].append(x)
        grupos[g][1].append(y)
        grupos[g][2].append(_etiqueta_nodo(n) + extra)
    estilos = {
        "reglas": ("regla de la base", dict(size=8, color=AZUL, symbol="square")),
        "internos": ("fórmula derivada", dict(size=6, color=GRIS, symbol="circle")),
        "abiertas": ("rama abierta ●", dict(size=10, color=VERDE, symbol="circle")),
        "cerradas": ("rama cerrada ✕", dict(size=10, color=ROJO, symbol="x")),
    }
    for clave, (xs, ys, textos) in grupos.items():
        nombre, marcador = estilos[clave]
        if xs:
            fig.add_trace(go.Scatter(x=xs, y=ys, mode="markers", name=nombre, marker=marcador,
                                     text=textos, hovertemplate="%{text}<extra></extra>"))
    fig.update_layout(
        height=int(min(1800, max(520, (nivel_max + 2) * 16))),
        margin=dict(l=10, r=10, t=10, b=10), dragmode="pan", hovermode="closest",
        xaxis=dict(visible=False), yaxis=dict(visible=False),
        plot_bgcolor="white", paper_bgcolor="white",
        legend=dict(orientation="h", y=1.02, x=0),
    )
    return fig


def _figura_cajas(tablero, pos, n_hojas, nivel_max, ancho_rama, alto_nivel):
    ex, ey = _aristas(tablero, pos)
    etiquetas = [_etiqueta_nodo(n) + "99" for n in tablero.nodos]
    ancho_rama = max(ancho_rama, int(max(len(e) for e in etiquetas) * 7.6) + 36)

    fig = go.Figure()
    fig.add_trace(go.Scatter(x=ex, y=ey, mode="lines", line=dict(color=GRIS, width=1.5),
                             hoverinfo="skip", showlegend=False))
    anotaciones = []
    for n in tablero.nodos:
        x, y = pos[n.idx]
        if n.hijos:
            fondo, borde = ("#e3f2fd" if n.etiqueta else "#f5f5f5"), (AZUL if n.etiqueta else GRIS)
        elif n.cerrada:
            fondo, borde = "#ffebee", ROJO
        else:
            fondo, borde = "#e8f5e9", VERDE
        anotaciones.append(dict(x=x, y=y, text=_etiqueta_nodo(n), showarrow=False, bgcolor=fondo,
                                bordercolor=borde, borderwidth=1.5, borderpad=4,
                                font=dict(size=12, color="#111111")))
        if not n.hijos:
            if n.cerrada:
                marca, color = f"✕ ({n.contradiccion})", ROJO
            else:
                marca, color = "● abierta", VERDE
            anotaciones.append(dict(x=x, y=y - 0.62, text=f"<b>{marca}</b>", showarrow=False,
                                    font=dict(size=12, color=color)))
    for nombre, color in (("fórmula / regla", AZUL), ("rama abierta", VERDE), ("rama cerrada ✕", ROJO)):
        fig.add_trace(go.Scatter(x=[None], y=[None], mode="markers", name=nombre,
                                 marker=dict(size=11, color=color, symbol="square")))
    fig.update_layout(
        annotations=anotaciones,
        width=max(900, int(n_hojas * ancho_rama + 120)),
        height=int((nivel_max + 2.4) * alto_nivel),
        margin=dict(l=10, r=10, t=10, b=10),
        xaxis=dict(visible=False, range=[-0.7, n_hojas - 0.3]),
        yaxis=dict(visible=False, range=[-(nivel_max + 1.5), 0.6]),
        plot_bgcolor="white", paper_bgcolor="white",
        legend=dict(orientation="h", y=1.0, x=0),
    )
    return fig


def figura_arbol(tablero, ancho_rama=190, alto_nivel=62, modo="auto"):
    """Devuelve (figura, es_compacta). modo: 'auto' | 'cajas' | 'compacto'."""
    pos, n_hojas, nivel_max = _posiciones(tablero)
    compacto = modo == "compacto" or (
        modo == "auto" and (len(tablero.nodos) > LIMITE_CAJAS_NODOS or n_hojas > LIMITE_CAJAS_HOJAS))
    if compacto:
        return _figura_compacta(tablero, pos, n_hojas, nivel_max), True
    return _figura_cajas(tablero, pos, n_hojas, nivel_max, ancho_rama, alto_nivel), False


def mostrar_figura(fig, compacto):
    """Compatible con versiones antiguas y nuevas de Streamlit."""
    config = {"scrollZoom": True, "displaylogo": False}
    if compacto:
        try:
            st.plotly_chart(fig, width="stretch", config=config)
        except TypeError:
            st.plotly_chart(fig, use_container_width=True, config=config)
    else:
        try:
            st.plotly_chart(fig, width="content", config=config)
        except TypeError:
            st.plotly_chart(fig, use_container_width=False, config=config)


# ----------------------------------------------------------------------------
# 5. INTERFAZ STREAMLIT
# ----------------------------------------------------------------------------
EJEMPLOS = {
    "Día / lluvia / trabajo": (
        "Si es de día, entonces voy a trabajar\n"
        "Si llueve, entonces no voy a trabajar\n"
        "Es de día"
    ),
    "Inconsistente": (
        "Si llueve, entonces me mojo\n"
        "Llueve\n"
        "No me mojo"
    ),
    "Todos los conectivos": (
        "Si estudio entonces apruebo\n"
        "Apruebo si y solo si no repruebo\n"
        "Estudio o juego\n"
        "No es cierto que juego y estudio"
    ),
}


def decodificar(datos):
    """Lee bytes de un .txt (UTF-8 con o sin BOM; si falla, Windows-1252)."""
    for codificacion in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return datos.decode(codificacion)
        except UnicodeDecodeError:
            continue
    return datos.decode("utf-8", errors="replace")


def _cargar_ejemplo():
    nombre = st.session_state.get("ejemplo")
    if nombre in EJEMPLOS:
        st.session_state["texto_reglas"] = EJEMPLOS[nombre]


def _cargar_archivo():
    archivo = st.session_state.get("archivo_reglas")
    if archivo is not None:
        st.session_state["texto_reglas"] = decodificar(archivo.getvalue())


@st.cache_resource(show_spinner=False, max_entries=6)
def construir_tablero(formulas, limite_pasos, eficiente):
    """Se guarda en caché para no reconstruir el tablero al mover controles."""
    return Tablero(list(formulas), limite_pasos=limite_pasos, eficiente=eficiente)


MAX_FILAS_TABLA = 500
MAX_LINEAS_TEXTO = 1500


def main():
    st.set_page_config(page_title="Tablero semántico", page_icon="🌳", layout="wide")
    st.title("🌳 Tablero semántico a partir de reglas en español")
    st.caption("Escribe una regla o hecho por línea. Se supone que **todas** son verdaderas "
               "y se buscan las condiciones en las que se cumplen.")

    with st.sidebar:
        st.header("Opciones")
        st.selectbox("Cargar ejemplo", ["(escribir el mío)"] + list(EJEMPLOS),
                     key="ejemplo", on_change=_cargar_ejemplo)
        st.file_uploader("Importar reglas (.txt)", type=["txt"], key="archivo_reglas",
                         on_change=_cargar_archivo,
                         help="Una regla o hecho por línea, en UTF-8. Las líneas que empiezan con # se ignoran.")
        estrategia = st.radio(
            "Estrategia del tablero",
            ["Estándar", "Eficiente"],
            help="Estándar: todas las reglas de expansión, sin omitir nada. "
                 "Eficiente: no repite la expansión de una fórmula que la rama ya cumple; "
                 "da el mismo resultado con árboles mucho más pequeños (recomendado con muchas reglas).")
        dibujo = st.radio("Dibujo del árbol", ["Automático", "Cajas", "Compacto"],
                          help="Cajas: texto en cada nodo (árboles pequeños). "
                               "Compacto: puntos con zoom y la fórmula al pasar el cursor (árboles grandes).")
        ancho_rama = st.slider("Ancho por rama (px)", 120, 400, 190, 10)
        alto_nivel = st.slider("Alto por nivel (px)", 40, 120, 62, 2)
        st.markdown(
            "**Conectores reconocidos**\n\n"
            "- «y» → ∧\n- «o» → ∨\n- «no» → ¬\n- «si … entonces …» → →\n- «si y solo si» ↔\n\n"
            "También: «no es cierto que …» → ¬ de toda la oración."
        )

    if "texto_reglas" not in st.session_state:
        st.session_state["texto_reglas"] = EJEMPLOS["Día / lluvia / trabajo"]
    texto = st.text_area("Base de conocimiento (una regla por línea)", height=170, key="texto_reglas")
    st.download_button("Exportar reglas (.txt)", data=texto, file_name="reglas.txt",
                       mime="text/plain", disabled=not texto.strip())

    reglas_texto = separar_reglas(texto)
    if not reglas_texto:
        st.info("Escribe al menos una regla.")
        return

    # --- análisis -----------------------------------------------------------
    atomos = TablaAtomos()
    try:
        formulas = [analizar(r, atomos) for r in reglas_texto]
    except ValueError as e:
        st.error(str(e))
        return
    st.caption(f"{len(formulas)} regla(s) y {len(atomos.significado)} átomo(s).")

    col1, col2 = st.columns([1, 2])
    with col1:
        st.subheader("1. Átomos")
        st.dataframe(pd.DataFrame({"Letra": list(atomos.significado),
                                   "Significado": list(atomos.significado.values())}),
                     hide_index=True)
    with col2:
        st.subheader("2. Reglas y fórmulas")
        st.dataframe(pd.DataFrame({
            "Regla": [f"R{i + 1}" for i in range(len(formulas))],
            "Texto": reglas_texto,
            "Fórmula": [f"R{i + 1}: {a_texto(f)}" for i, f in enumerate(formulas)],
        }), hide_index=True)

    # --- tablero ------------------------------------------------------------
    formulas_t = tuple(formulas)
    eficiente = estrategia == "Eficiente"
    cambio_auto = False
    with st.spinner("Construyendo el tablero…"):
        completo = construir_tablero(formulas_t, None, eficiente)
        if completo.truncado and not eficiente:
            alterno = construir_tablero(formulas_t, None, True)
            if not alterno.truncado:
                completo, eficiente, cambio_auto = alterno, True, True

    st.subheader("3. Tablero semántico")
    if cambio_auto:
        st.info("El tablero estándar es demasiado grande, así que se usó la estrategia **eficiente** "
                "(mismo resultado, sin repetir expansiones que la rama ya cumple).")
    if completo.truncado:
        st.warning(f"El tablero superó los {Tablero.MAX_NODOS:,} nodos y se detuvo antes de terminar. "
                   "El número de ramas crece de forma exponencial cuando hay muchas reglas «o» o «si… entonces» "
                   "independientes. No se puede concluir nada de un tablero incompleto.")
    if completo.reglas_dibujadas < len(formulas):
        k = completo.reglas_dibujadas
        st.info(f"La rama se cerró en R{k} (hay una contradicción): las reglas R{k + 1} a R{len(formulas)} "
                "ya no se dibujan.")

    total = len(completo.pasos)
    if total > 0:
        mostrar_pasos = st.slider("Pasos del desarrollo a mostrar", 0, total, total,
                                  help="0 = solo la base de conocimiento; el máximo es el tablero terminado.")
    else:
        mostrar_pasos = 0
    if mostrar_pasos == total:
        tablero = completo
    else:
        tablero = construir_tablero(formulas_t, mostrar_pasos, eficiente)

    modo = {"Automático": "auto", "Cajas": "cajas", "Compacto": "compacto"}[dibujo]
    fig, compacto = figura_arbol(tablero, ancho_rama, alto_nivel, modo)
    mostrar_figura(fig, compacto)
    if len(tablero.nodos) <= 3000:
        st.download_button("Descargar árbol (HTML interactivo)",
                           fig.to_html(include_plotlyjs="cdn"), file_name="tablero.html", mime="text/html")
    st.caption(f"{len(tablero.nodos):,} nodos · ✓n = fórmula desarrollada en el paso n · "
               "✕ = rama cerrada (fórmula y su negación) · ● = rama abierta")

    with st.expander("Ver pasos de expansión"):
        if tablero.pasos:
            st.dataframe(pd.DataFrame(tablero.pasos), hide_index=True)
        else:
            st.write("Todavía no se aplica ninguna regla.")

    # --- resultado ----------------------------------------------------------
    st.subheader("4. Resultado")
    if completo.truncado:
        st.warning("Sin resultado: el tablero no se pudo terminar (ver el aviso de arriba). "
                   "Prueba la estrategia «Eficiente» o divide la base en partes más pequeñas.")
        return
    if mostrar_pasos < total:
        st.info(f"Mostrando {mostrar_pasos} de {total} pasos. Mueve el control al máximo para ver el resultado final.")
        return

    abiertas = completo.ramas_abiertas()
    cerradas = completo.ramas_cerradas()
    letras = list(atomos.significado)
    st.write(f"Ramas cerradas: **{len(cerradas):,}** · Ramas abiertas: **{len(abiertas):,}**")

    if not abiertas:
        st.error("Todas las ramas se cierran: la base de conocimiento es **inconsistente** "
                 "(contradictoria). No existe ninguna asignación de valores que haga verdaderas todas las reglas.")
    else:
        st.success("La base de conocimiento es **consistente**. Condiciones en las que todas las reglas se cumplen:")
        filas = []
        for i, hoja in enumerate(abiertas[:MAX_FILAS_TABLA], 1):
            valores = Tablero.literales(hoja)
            asign = {l: valores.get(l, False) for l in letras}
            ok = all(evaluar(f, asign) for f in formulas)
            filas.append({
                "Rama abierta": i,
                "Asignación": modelo_texto(letras, valores),
                "Se cumple cuando": frase_modelo(atomos.significado, letras, valores),
                "Verificación": "✔ todas las reglas son V" if ok else "✘ revisar",
            })
        st.dataframe(pd.DataFrame(filas), hide_index=True)
        if len(abiertas) > MAX_FILAS_TABLA:
            st.caption(f"Se muestran las primeras {MAX_FILAS_TABLA} ramas abiertas; "
                       "el informe descargable las incluye todas.")
        st.caption("«libre» = el átomo no aparece en la rama: puede valer V o F sin afectar a las reglas.")

    with st.expander("Salida en texto (para copiar)"):
        informe = informe_texto(atomos, completo)
        lineas = informe.split("\n")
        if len(lineas) > MAX_LINEAS_TEXTO:
            st.caption(f"Vista previa de las primeras {MAX_LINEAS_TEXTO} de {len(lineas):,} líneas; "
                       "el archivo descargable está completo.")
            st.code("\n".join(lineas[:MAX_LINEAS_TEXTO]), language=None)
        else:
            st.code(informe, language=None)
        st.download_button("Descargar informe (.txt)", data=informe,
                           file_name="informe_tablero.txt", mime="text/plain")


if __name__ == "__main__":
    main()