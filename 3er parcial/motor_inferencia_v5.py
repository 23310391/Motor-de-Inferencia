# -*- coding: utf-8 -*-
"""
Inferencia con reglas en español: tablero semántico, encadenamiento hacia adelante y hacia atrás.

Uso:
    pip install streamlit plotly pandas
    streamlit run tablero_semantico.py

Flujo:
    texto en español -> proposiciones simples (p, q, r...) -> fórmulas (¬ ∧ ∨ → ↔)
    -> tablero semántico (se supone que TODAS las reglas son verdaderas)
    -> ramas abiertas (modelos) / ramas cerradas (✕)
"""

import heapq
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import wave
from collections import defaultdict
from types import SimpleNamespace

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
# 4b. ENCADENAMIENTO HACIA ADELANTE Y HACIA ATRÁS
#     Hechos = literales (p, ¬p). Reglas = «condiciones → hecho» (condiciones unidas por ∧).
#     «Si A o B entonces C» se separa en dos reglas; «A si y solo si B» en dos implicaciones.
# ----------------------------------------------------------------------------
def contrario(lit):
    return lit[1] if lit[0] == "no" else ("no", lit)


def desc_lit(lit, significado):
    letra = lit[1][1] if lit[0] == "no" else lit[1]
    texto = significado.get(letra, letra)
    texto = texto[0].lower() + texto[1:]
    return f"{a_texto(lit)} ({'no ' + texto if lit[0] == 'no' else texto})"


def _nnf(f, negado=False):
    """Forma normal negativa: solo literales, ∧ y ∨ (sin → ni ↔)."""
    t = f[0]
    if t == "atomo":
        return ("no", f) if negado else f
    if t == "no":
        return _nnf(f[1], not negado)
    if t in ("y", "o"):
        a, b = _nnf(f[1], negado), _nnf(f[2], negado)
        return (("o" if t == "y" else "y") if negado else t, a, b)
    if t == "si":
        return _nnf(("o", ("no", f[1]), f[2]), negado)
    return _nnf(("y", ("si", f[1], f[2]), ("si", f[2], f[1])), negado)  # ↔


def _unir_conj(a, b):
    """Une dos conjunciones de literales; None si se contradicen."""
    res = list(a)
    for l in b:
        if l not in res:
            res.append(l)
    for l in res:
        if contrario(l) in res:
            return None
    return tuple(res)


def _dnf(g, limite=64):
    """Antecedente (en NNF) como lista de conjunciones de literales."""
    if es_literal(g):
        return [(g,)]
    if g[0] == "y":
        res = []
        for a in _dnf(g[1], limite):
            for b in _dnf(g[2], limite):
                c = _unir_conj(a, b)
                if c is not None and c not in res:
                    res.append(c)
    else:
        res = list(_dnf(g[1], limite))
        for c in _dnf(g[2], limite):
            if c not in res:
                res.append(c)
    if len(res) > limite:
        raise ValueError("antecedente demasiado complejo")
    return res


def conj_literales(g):
    """Lista de literales si g (en NNF) es una conjunción de literales; si no, None."""
    if es_literal(g):
        return [g]
    if g[0] == "y":
        a, b = conj_literales(g[1]), conj_literales(g[2])
        return None if a is None or b is None else a + b
    return None


def _extraer(f):
    """De una fórmula de la base saca (hechos, reglas[(premisas, conclusión)], ignoradas[(fórmula, motivo)])."""
    hechos, reglas, ignoradas, pila = [], [], [], [f]
    while pila:
        g = pila.pop()
        t = g[0]
        if es_literal(g):
            hechos.append(g)
        elif t == "y":
            pila.append(g[2])
            pila.append(g[1])
        elif t == "sii":
            pila.append(("si", g[2], g[1]))
            pila.append(("si", g[1], g[2]))
        elif t == "si":
            ant, cons = g[1], g[2]
            if cons[0] == "si":  # A → (B → C)  ≡  (A ∧ B) → C
                pila.append(("si", ("y", ant, cons[1]), cons[2]))
                continue
            conclusiones = conj_literales(_nnf(cons))
            if conclusiones is None:
                ignoradas.append((g, "el consecuente tiene una «o»: no es de la forma «condiciones → hecho»"))
                continue
            try:
                alternativas = _dnf(_nnf(ant))
            except ValueError:
                ignoradas.append((g, "el antecedente es demasiado complejo"))
                continue
            for prem in alternativas:
                for c in conclusiones:
                    if c not in prem:
                        reglas.append((prem, c))
        else:
            ignoradas.append((g, "una «o» o una negación compuesta no es un hecho ni una regla «si… entonces»"))
    return hechos, reglas, ignoradas


class Regla:
    __slots__ = ("id", "origen", "premisas", "conclusion")

    def __init__(self, id, origen, premisas, conclusion):
        self.id, self.origen, self.premisas, self.conclusion = id, origen, premisas, conclusion

    def texto(self):
        return " ∧ ".join(a_texto(p) for p in self.premisas) + " → " + a_texto(self.conclusion)


class BaseConocimiento:
    def __init__(self, formulas):
        self.hechos = []  # (literal, regla de origen)
        self.reglas = []
        self.ignoradas = []  # (regla de origen, fórmula, motivo)
        for i, f in enumerate(formulas, 1):
            origen = f"R{i}"
            hechos, reglas, ignoradas = _extraer(f)
            self.hechos += [(h, origen) for h in hechos]
            for k, (prem, conc) in enumerate(reglas, 1):
                self.reglas.append(Regla(origen if len(reglas) == 1 else f"{origen}.{k}", origen, prem, conc))
            self.ignoradas += [(origen, a_texto(g), motivo) for g, motivo in ignoradas]


# ---------------------------- hacia adelante ---------------------------------
class ResultadoAdelante:
    def __init__(self):
        self.conocidos = {}  # literal -> ("hecho", origen) | ("regla", Regla)
        self.orden = []
        self.pasos = []
        self.contradiccion = None  # (literal, contrario)
        self.detenido_por_meta = False


def _letra_valor(lit):
    return (lit[1][1], "F") if lit[0] == "no" else (lit[1], "V")


def razon_regla(r):
    """Ej.: «R2 se dispara porque p es V → q = V»."""
    conds = " y ".join(f"{a} es {v}" for a, v in map(_letra_valor, r.premisas))
    a, v = _letra_valor(r.conclusion)
    return f"{r.id} se dispara porque {conds} → {a} = {v}"


def encadenar_adelante(base, metas=None, parar_en_meta=True, significado=None):
    """Dirigido por los datos: parte de los hechos y dispara reglas hasta que no haya más.
    Resolución de conflictos: se dispara la regla aplicable que aparece primero en la base."""
    significado = significado or {}
    res = ResultadoAdelante()
    conocidos = res.conocidos

    def agregar(lit, origen):
        conocidos[lit] = origen
        res.orden.append(lit)
        if contrario(lit) in conocidos:
            res.contradiccion = (lit, contrario(lit))
            return False
        return True

    for lit, orig in base.hechos:
        if lit not in conocidos and not agregar(lit, ("hecho", orig)):
            return res

    por_premisa, faltan = defaultdict(list), []
    for i, r in enumerate(base.reglas):
        faltan.append(len(r.premisas))
        for p in r.premisas:
            por_premisa[p].append(i)
    listos = []

    def notificar(lit):
        for i in por_premisa.get(lit, ()):
            faltan[i] -= 1
            if faltan[i] == 0:
                heapq.heappush(listos, i)

    for lit in list(res.orden):
        notificar(lit)

    def meta_lograda():
        return bool(metas) and all(m in conocidos for m in metas)

    if parar_en_meta and meta_lograda():
        res.detenido_por_meta = True
        return res

    while listos:
        while listos and base.reglas[listos[0]].conclusion in conocidos:
            heapq.heappop(listos)
        if not listos:
            break
        conflicto = sorted(i for i in listos if base.reglas[i].conclusion not in conocidos)
        i = heapq.heappop(listos)  # es conflicto[0]
        r = base.reglas[i]
        res.pasos.append({
            "paso": len(res.pasos) + 1,
            "reglas aplicables": ", ".join(base.reglas[j].id for j in conflicto[:6]) + (" …" if len(conflicto) > 6 else ""),
            "regla disparada": f"{r.id}: {r.texto()}",
            "explicación": razon_regla(r),
            "hecho nuevo": desc_lit(r.conclusion, significado) if significado else a_texto(r.conclusion),
        })
        if not agregar(r.conclusion, ("regla", r)):
            break
        notificar(r.conclusion)
        if parar_en_meta and meta_lograda():
            res.detenido_por_meta = True
            break
    return res


def derivacion_texto(res, lit, significado):
    """Cómo se llegó a un hecho: lista de líneas con sangría."""
    lineas, pila, vistos = [], [(lit, 0)], set()
    while pila:
        l, prof = pila.pop()
        sangria = "    " * prof
        origen = res.conocidos[l]
        if l in vistos:
            lineas.append(f"{sangria}{desc_lit(l, significado)}  (ya explicado arriba)")
            continue
        vistos.add(l)
        if origen[0] == "hecho":
            lineas.append(f"{sangria}{desc_lit(l, significado)}  ← hecho dado ({origen[1]})")
        else:
            r = origen[1]
            lineas.append(f"{sangria}{desc_lit(l, significado)}  ← {r.id}: {r.texto()}")
            for p in reversed(r.premisas):
                pila.append((p, prof + 1))
    return lineas


# ---------------------------- hacia atrás ------------------------------------
class NodoBusqueda:
    __slots__ = ("idx", "texto", "tipo", "ok", "hijos", "dato")

    def __init__(self, idx, texto, tipo, ok=None, dato=None):
        self.idx, self.texto, self.tipo, self.ok, self.dato = idx, texto, tipo, ok, dato
        self.hijos = []


class ResultadoAtras:
    def __init__(self):
        self.raiz = None
        self.nodos = []
        self.ok = False
        self.hechos_usados = []
        self.reglas_usadas = []


def encadenar_atras(base, metas, significado, max_nodos=20000):
    """Dirigido por la meta: busca hechos o reglas cuya conclusión sea la meta y demuestra sus condiciones."""
    res = ResultadoAtras()
    hechos = {}
    for lit, orig in base.hechos:
        hechos.setdefault(lit, orig)
    por_conclusion = defaultdict(list)
    for r in base.reglas:
        por_conclusion[r.conclusion].append(r)
    demostrados, fallidos, en_curso, cortes = set(), set(), set(), [0]
    d = lambda lit: desc_lit(lit, significado)

    def nuevo(texto, tipo, ok=None, dato=None):
        if len(res.nodos) >= max_nodos:
            raise ValueError(f"El árbol de búsqueda supera los {max_nodos:,} nodos.")
        n = NodoBusqueda(len(res.nodos) + 1, texto, tipo, ok, dato)
        res.nodos.append(n)
        return n

    def demostrar(lit, etiqueta):
        n = nuevo(f"{etiqueta}: {d(lit)}", "meta", None, lit)
        if lit in hechos:
            n.tipo, n.ok = "hecho", True
            n.texto = f"{d(lit)} ✓ hecho dado ({hechos[lit]})"
        elif lit in demostrados:
            n.tipo, n.ok = "repetido", True
            n.texto = f"{d(lit)} ✓ ya demostrado antes"
        elif lit in fallidos:
            n.tipo, n.ok = "fallo", False
            n.texto = f"{d(lit)} ✕ ya se vio que no se puede demostrar"
        elif contrario(lit) in hechos:
            n.tipo, n.ok = "fallo", False
            n.texto = f"{d(lit)} ✕ se tiene el hecho contrario ({hechos[contrario(lit)]})"
        elif lit in en_curso:
            cortes[0] += 1
            n.tipo, n.ok = "ciclo", False
            n.texto = f"{d(lit)} ✕ ciclo: ya se está intentando demostrar"
        elif not por_conclusion.get(lit):
            n.tipo, n.ok = "fallo", False
            n.texto = f"{d(lit)} ✕ no es un hecho ni lo concluye ninguna regla"
            fallidos.add(lit)
        else:
            en_curso.add(lit)
            antes, exito = cortes[0], False
            for r in por_conclusion[lit]:
                nr = nuevo(f"{r.id}: {r.texto()}", "regla", None, r)
                n.hijos.append(nr)
                todo = True
                for p in r.premisas:
                    hp = demostrar(p, "Submeta")
                    nr.hijos.append(hp)
                    if not hp.ok:
                        todo = False
                        break
                nr.ok = todo
                nr.texto += " ✓" if todo else " ✕"
                if todo:
                    exito = True
                    break
            en_curso.discard(lit)
            n.ok = exito
            if exito:
                demostrados.add(lit)
                n.texto = f"{etiqueta}: {d(lit)} ✓ demostrado"
            else:
                n.texto = f"{etiqueta}: {d(lit)} ✕ no demostrable"
                if cortes[0] == antes:
                    fallidos.add(lit)
        return n

    limite_previo = sys.getrecursionlimit()
    sys.setrecursionlimit(max(limite_previo, 12000))
    try:
        if len(metas) == 1:
            res.raiz = demostrar(metas[0], "Meta")
            res.ok = bool(res.raiz.ok)
        else:
            res.raiz = nuevo("Demostrar todas las metas", "objetivo", None)
            for m in metas:
                res.raiz.hijos.append(demostrar(m, "Meta"))
            res.raiz.ok = all(h.ok for h in res.raiz.hijos)
            res.raiz.texto += " ✓" if res.raiz.ok else " ✕"
            res.ok = res.raiz.ok
    except RecursionError:
        raise ValueError("La cadena de reglas es demasiado larga para demostrarla.")
    finally:
        sys.setrecursionlimit(limite_previo)

    usados_h, usadas_r, pila, vistos_r = {}, [], [res.raiz], set()
    while pila:
        n = pila.pop()
        if not n.ok:
            continue
        if n.tipo == "hecho":
            usados_h.setdefault(n.dato, hechos[n.dato])
        elif n.tipo == "regla" and n.dato.id not in vistos_r:
            vistos_r.add(n.dato.id)
            usadas_r.append(n.dato)
        pila.extend(reversed(n.hijos))
    res.hechos_usados = list(usados_h.items())
    res.reglas_usadas = usadas_r
    return res


def lineas_busqueda(raiz):
    """Árbol de búsqueda en texto (├── / └──), sin recursión."""
    salida, pila = [raiz.texto], []
    for i, h in reversed(list(enumerate(raiz.hijos))):
        ultimo = i == len(raiz.hijos) - 1
        pila.append((h, "└── " if ultimo else "├── ", "    " if ultimo else "│   "))
    while pila:
        n, p1, p2 = pila.pop()
        salida.append(p1 + n.texto)
        for i in reversed(range(len(n.hijos))):
            ultimo = i == len(n.hijos) - 1
            pila.append((n.hijos[i], p2 + ("└── " if ultimo else "├── "),
                         p2 + ("    " if ultimo else "│   ")))
    return salida


# ---------------------------- dibujos ------------------------------------------
ESTILO_BUSQUEDA = {  # tipo, ok -> (fondo, borde)
    ("hecho", True): ("#c8e6c9", VERDE),
    ("repetido", True): ("#e8f5e9", VERDE),
    ("meta", True): ("#e8f5e9", VERDE),
    ("regla", True): ("#f1f8e9", VERDE),
    ("objetivo", True): ("#e8f5e9", VERDE),
    ("ciclo", False): ("#fff3e0", "#ef6c00"),
}
NARANJA = "#ef6c00"


def _estilo_busqueda(n):
    est = ESTILO_BUSQUEDA.get((n.tipo, n.ok))
    if est:
        return est
    if n.ok is False:
        return "#ffebee", ROJO
    return "#e3f2fd", AZUL


def figura_busqueda(res, ancho_rama=190, alto_nivel=62, modo="auto"):
    """Árbol Y/O de la búsqueda hacia atrás. Devuelve (figura, es_compacta)."""
    vista = SimpleNamespace(raiz=res.raiz, nodos=res.nodos)
    pos, n_hojas, nivel_max = _posiciones(vista)
    compacto = modo == "compacto" or (
        modo == "auto" and (len(res.nodos) > LIMITE_CAJAS_NODOS or n_hojas > LIMITE_CAJAS_HOJAS))
    ex, ey = _aristas(vista, pos)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=ex, y=ey, mode="lines", line=dict(color=GRIS, width=1.3),
                             hoverinfo="skip", showlegend=False))
    if compacto:
        grupos = {"demostrado": ([], [], []), "fallo": ([], [], []), "regla": ([], [], [])}
        for n in res.nodos:
            g = "regla" if n.tipo == "regla" else ("demostrado" if n.ok else "fallo")
            x, y = pos[n.idx]
            grupos[g][0].append(x)
            grupos[g][1].append(y)
            grupos[g][2].append(n.texto)
        estilos = {"demostrado": ("demostrado ✓", dict(size=9, color=VERDE, symbol="circle")),
                   "fallo": ("no demostrable ✕", dict(size=9, color=ROJO, symbol="x")),
                   "regla": ("regla probada", dict(size=7, color=AZUL, symbol="square"))}
        for clave, (xs, ys, textos) in grupos.items():
            if xs:
                nombre, marcador = estilos[clave]
                fig.add_trace(go.Scatter(x=xs, y=ys, mode="markers", name=nombre, marker=marcador,
                                         text=textos, hovertemplate="%{text}<extra></extra>"))
        fig.update_layout(height=int(min(1800, max(520, (nivel_max + 2) * 16))),
                          margin=dict(l=10, r=10, t=10, b=10), dragmode="pan",
                          xaxis=dict(visible=False), yaxis=dict(visible=False),
                          plot_bgcolor="white", paper_bgcolor="white",
                          legend=dict(orientation="h", y=1.02, x=0))
        return fig, True
    ancho_rama = max(ancho_rama, int(max(len(n.texto) for n in res.nodos) * 7.4) + 36)
    anotaciones = []
    for n in res.nodos:
        x, y = pos[n.idx]
        fondo, borde = _estilo_busqueda(n)
        anotaciones.append(dict(x=x, y=y, text=n.texto, showarrow=False, bgcolor=fondo,
                                bordercolor=borde, borderwidth=1.5, borderpad=4,
                                font=dict(size=12, color="#111111")))
    for nombre, color in (("demostrado ✓", VERDE), ("no demostrable ✕", ROJO),
                          ("ciclo", NARANJA), ("regla / en curso", AZUL)):
        fig.add_trace(go.Scatter(x=[None], y=[None], mode="markers", name=nombre,
                                 marker=dict(size=11, color=color, symbol="square")))
    fig.update_layout(annotations=anotaciones,
                      width=max(900, int(n_hojas * ancho_rama + 120)),
                      height=int((nivel_max + 1.6) * alto_nivel),
                      margin=dict(l=10, r=10, t=10, b=10),
                      xaxis=dict(visible=False, range=[-0.7, n_hojas - 0.3]),
                      yaxis=dict(visible=False, range=[-(nivel_max + 0.8), 0.6]),
                      plot_bgcolor="white", paper_bgcolor="white",
                      legend=dict(orientation="h", y=1.0, x=0))
    return fig, False


def figura_adelante(res, metas, significado, solo_necesario=True, ancho_col=250, alto_fila=58, modo="auto"):
    """Grafo de derivación (izquierda → derecha): hechos, reglas disparadas y hechos deducidos.
    Devuelve (figura, es_compacta, nº de hechos dibujados)."""
    conocidos = res.conocidos
    if solo_necesario and metas and all(m in conocidos for m in metas):
        necesarios, pila = set(), list(metas)
        while pila:
            l = pila.pop()
            if l in necesarios:
                continue
            necesarios.add(l)
            if conocidos[l][0] == "regla":
                pila.extend(conocidos[l][1].premisas)
        lits = [l for l in res.orden if l in necesarios]
    else:
        lits = list(res.orden)
    nivel = {}
    for l in lits:
        o = conocidos[l]
        nivel[l] = 0 if o[0] == "hecho" else 1 + max(nivel[p] for p in o[1].premisas)
    capas = defaultdict(list)
    for l in lits:
        capas[nivel[l]].append(l)
    pos = {}
    for k, capa in capas.items():
        for i, l in enumerate(capa):
            pos[l] = (k, (len(capa) - 1) / 2 - i)
    reglas = [(l, conocidos[l][1]) for l in lits if conocidos[l][0] == "regla"]
    pos_regla = {}
    for l, r in reglas:
        ys = [pos[p][1] for p in r.premisas] + [pos[l][1]]
        pos_regla[r.id] = (nivel[l] - 0.5, sum(ys) / len(ys))

    compacto = modo == "compacto" or (modo == "auto" and len(lits) > 120)
    ex, ey, flechas = [], [], []

    def arista(a, b):
        ex.extend([a[0], b[0], None])
        ey.extend([a[1], b[1], None])
        flechas.append((a, b))

    for l, r in reglas:
        for p in r.premisas:
            arista(pos[p], pos_regla[r.id])
        arista(pos_regla[r.id], pos[l])

    fig = go.Figure()
    fig.add_trace(go.Scatter(x=ex, y=ey, mode="lines", line=dict(color="#90a4ae", width=1.3),
                             hoverinfo="skip", showlegend=False))
    n_capas = max(capas) + 1 if capas else 1
    filas_max = max(len(c) for c in capas.values()) if capas else 1
    contradichos = set(res.contradiccion) if res.contradiccion else set()

    def estilo(l):
        if l in contradichos:
            return "#ffebee", ROJO
        if l in (metas or ()):
            return "#fff8e1", NARANJA
        return ("#e3f2fd", AZUL) if conocidos[l][0] == "hecho" else ("#e8f5e9", VERDE)

    if compacto:
        grupos = {"dado": ([], [], []), "deducido": ([], [], []), "meta": ([], [], [])}
        for l in lits:
            g = "meta" if l in (metas or ()) else ("dado" if conocidos[l][0] == "hecho" else "deducido")
            grupos[g][0].append(pos[l][0])
            grupos[g][1].append(pos[l][1])
            grupos[g][2].append(desc_lit(l, significado))
        estilos = {"dado": ("hecho dado", dict(size=9, color=AZUL)),
                   "deducido": ("hecho deducido", dict(size=9, color=VERDE)),
                   "meta": ("meta", dict(size=13, color=NARANJA, symbol="star"))}
        for clave, (xs, ys, textos) in grupos.items():
            if xs:
                nombre, marcador = estilos[clave]
                fig.add_trace(go.Scatter(x=xs, y=ys, mode="markers", name=nombre, marker=marcador,
                                         text=textos, hovertemplate="%{text}<extra></extra>"))
        if reglas:
            fig.add_trace(go.Scatter(x=[p[0] for p in pos_regla.values()], y=[p[1] for p in pos_regla.values()],
                                     mode="markers", name="regla disparada",
                                     marker=dict(size=6, color="#fbc02d", symbol="square"),
                                     text=[f"{r.id}: {r.texto()}" for _, r in reglas],
                                     hovertemplate="%{text}<extra></extra>"))
        fig.update_layout(height=int(min(1500, max(520, filas_max * 18 + 120))),
                          margin=dict(l=10, r=10, t=10, b=10), dragmode="pan",
                          xaxis=dict(visible=False), yaxis=dict(visible=False),
                          plot_bgcolor="white", paper_bgcolor="white",
                          legend=dict(orientation="h", y=1.02, x=0))
        return fig, True, len(lits)

    anot = []
    for l in lits:
        fondo, borde = estilo(l)
        x, y = pos[l]
        anot.append(dict(x=x, y=y, text=desc_lit(l, significado), showarrow=False, bgcolor=fondo,
                         bordercolor=borde, borderwidth=2 if l in (metas or ()) else 1.5, borderpad=4,
                         font=dict(size=12, color="#111111")))
    for (l, r) in reglas:
        x, y = pos_regla[r.id]
        anot.append(dict(x=x, y=y, text=r.id, showarrow=False, bgcolor="#fff9c4", bordercolor="#fbc02d",
                         borderwidth=1, borderpad=2, font=dict(size=11, color="#333333")))
    for a, b in flechas:  # puntas de flecha cortas, a media arista
        t0, t1 = 0.46, 0.56
        anot.append(dict(x=a[0] + (b[0] - a[0]) * t1, y=a[1] + (b[1] - a[1]) * t1,
                         ax=a[0] + (b[0] - a[0]) * t0, ay=a[1] + (b[1] - a[1]) * t0,
                         axref="x", ayref="y", xref="x", yref="y", text="", showarrow=True,
                         arrowhead=2, arrowsize=1.6, arrowwidth=1.3, arrowcolor="#607d8b"))
    for nombre, color in (("hecho dado", AZUL), ("hecho deducido", VERDE), ("meta", NARANJA),
                          ("regla disparada", "#fbc02d")):
        fig.add_trace(go.Scatter(x=[None], y=[None], mode="markers", name=nombre,
                                 marker=dict(size=11, color=color, symbol="square")))
    ancho_col = max(ancho_col, int(max((len(desc_lit(l, significado)) for l in lits), default=10) * 7.6) + 70)
    fig.update_layout(annotations=anot, width=int(n_capas * ancho_col + 80),
                      height=int(filas_max * alto_fila + 110),
                      margin=dict(l=10, r=10, t=10, b=10),
                      xaxis=dict(visible=False, range=[-0.6, n_capas - 0.4]),
                      yaxis=dict(visible=False, range=[-(filas_max - 1) / 2 - 0.8, (filas_max - 1) / 2 + 0.9]),
                      plot_bgcolor="white", paper_bgcolor="white",
                      legend=dict(orientation="h", y=1.0, x=0))
    return fig, False, len(lits)


# ----------------------------------------------------------------------------
# 4c. VOZ: voz → texto (SpeechRecognition), texto → voz (pyttsx3 o navegador)
#     y comandos hablados («agrega…», «pregunta…», «qué se deduce», «lee las reglas»)
# ----------------------------------------------------------------------------
try:
    import speech_recognition as sr
except ImportError:  # la aplicación funciona sin los módulos de voz
    sr = None

MOTOR_PY = "pyttsx3 (Python, sin internet)"
MOTOR_WEB = "Navegador (Web Speech API)"
AYUDA_VOZ = ("Puedes decir: agrega, seguido de un hecho o una regla. Pregunta, seguido de lo que quieres demostrar. "
             "Qué se deduce. O lee las reglas.")


def hay_pyttsx3():
    return importlib.util.find_spec("pyttsx3") is not None


def limpiar_para_voz(texto):
    """Quita símbolos que un sintetizador leería mal."""
    cambios = {"→": " entonces ", "↔": " si y solo si ", "∧": " y ", "∨": " o ", "¬": "no ",
               "✓": "", "✕": "", "●": "", "─": " ", "├": "", "└": "", "│": ""}
    for k, v in cambios.items():
        texto = texto.replace(k, v)
    return re.sub(r"\s+", " ", texto).strip()


# ---------------------------- texto → voz --------------------------------------
_SCRIPT_VOCES = """
import json, sys
import pyttsx3
e = pyttsx3.init()
salida = []
for v in e.getProperty("voices"):
    idiomas = []
    for i in (v.languages or []):
        idiomas.append(i.decode("latin-1") if isinstance(i, bytes) else str(i))
    salida.append({"id": v.id, "nombre": v.name, "idiomas": idiomas})
sys.stdout.write(json.dumps(salida, ensure_ascii=True))
"""

_SCRIPT_TTS = """
import json, sys
import pyttsx3
d = json.loads(sys.stdin.buffer.read().decode("utf-8"))
e = pyttsx3.init()
if d.get("voz"):
    e.setProperty("voice", d["voz"])
e.setProperty("rate", int(d.get("velocidad", 170)))
for texto, salida in zip(d["textos"], d["salidas"]):
    e.save_to_file(texto, salida)
    e.runAndWait()
"""


def dividir_texto(texto, maximo=120):
    """Parte un texto largo en fragmentos cortos (por frases): algunos motores de voz
    fallan en silencio con textos largos."""
    frases = re.split(r"(?<=[.!?;:])\s+", texto.strip())
    trozos = []
    for f in frases:
        while len(f) > maximo:  # frase demasiado larga: se corta en una coma o un espacio
            corte = max(f.rfind(",", 0, maximo), f.rfind(" ", 0, maximo))
            corte = corte if corte > 20 else maximo
            trozos.append(f[:corte].strip())
            f = f[corte:].lstrip(" ,")
        if f:
            trozos.append(f)
    fragmentos, actual = [], ""
    for t in trozos:
        if actual and len(actual) + 1 + len(t) > maximo:
            fragmentos.append(actual)
            actual = t
        else:
            actual = (actual + " " + t).strip()
    if actual:
        fragmentos.append(actual)
    return fragmentos or [texto]


def unir_wavs(lista):
    """Une audios WAV con los mismos parámetros en uno solo."""
    salida = io.BytesIO()
    with wave.open(salida, "wb") as destino:
        for i, datos in enumerate(lista):
            with wave.open(io.BytesIO(datos)) as w:
                if i == 0:
                    destino.setparams(w.getparams())
                destino.writeframes(w.readframes(w.getnframes()))
    return salida.getvalue()


def _correr_python(script, entrada=None, timeout=90):
    # pyttsx3 se ejecuta en un proceso aparte: así no choca con los hilos de Streamlit
    return subprocess.run([sys.executable, "-c", script], input=entrada, capture_output=True,
                          timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _ultima_linea(datos):
    lineas = datos.decode("utf-8", "replace").strip().splitlines()
    return lineas[-1] if lineas else "error desconocido"


def mime_audio(datos):
    if datos[:4] == b"RIFF":
        return "audio/wav"
    if datos[:4] == b"FORM":
        return "audio/aiff"
    if datos[:4] == b"OggS":
        return "audio/ogg"
    return "audio/mpeg"


def sintetizar_pyttsx3(texto, voz_id=None, velocidad=170):
    """Convierte texto en audio con pyttsx3. Devuelve (bytes_del_audio, error)."""
    if not hay_pyttsx3():
        return None, "pyttsx3 no está instalado (pip install pyttsx3)."
    carpeta = tempfile.mkdtemp(prefix="tts_")
    try:
        textos = dividir_texto(texto)
        salidas = [os.path.join(carpeta, f"voz_{i}.wav") for i in range(len(textos))]
        entrada = json.dumps({"textos": textos, "voz": voz_id, "velocidad": velocidad, "salidas": salidas})
        r = _correr_python(_SCRIPT_TTS, entrada.encode("utf-8"), timeout=60 + 10 * len(textos))
        audios = []
        for i, ruta in enumerate(salidas):
            if not os.path.exists(ruta) or os.path.getsize(ruta) == 0:
                return None, (f"pyttsx3 no pudo generar el audio (fragmento {i + 1} de {len(salidas)}): "
                              + _ultima_linea(r.stderr or r.stdout))
            with open(ruta, "rb") as f:
                audios.append(f.read())
        if len(audios) == 1:
            return audios[0], None
        if all(a[:4] == b"RIFF" for a in audios):
            return unir_wavs(audios), None
        return None, "El formato de audio de este sistema no permite unir los fragmentos de un texto largo."
    except subprocess.TimeoutExpired:
        return None, "pyttsx3 tardó demasiado en generar el audio."
    except (OSError, wave.Error) as e:
        return None, f"No se pudo generar el audio con pyttsx3: {e}"
    finally:
        shutil.rmtree(carpeta, ignore_errors=True)


def voces_pyttsx3():
    """Voces instaladas en el sistema. Devuelve (lista, error)."""
    if not hay_pyttsx3():
        return [], "pyttsx3 no está instalado."
    try:
        r = _correr_python(_SCRIPT_VOCES, timeout=60)
        if r.returncode != 0:
            return [], _ultima_linea(r.stderr or r.stdout)
        return json.loads(r.stdout.decode("utf-8")), None
    except Exception as e:
        return [], str(e)


def voz_es_espanol(v):
    cadena = (v["nombre"] + " " + " ".join(v["idiomas"]) + " " + v["id"]).lower()
    claves = ("spanish", "español", "espanol", "sabina", "helena", "pablo", "raul", "laura", "paulina",
              "jorge", "mexic")
    return any(k in cadena for k in claves) or re.search(r"\bes[-_]", cadena) is not None


def html_voz_navegador(texto, idioma="es-MX", velocidad=170):
    """Voz del navegador (Web Speech API). Incluye un botón porque algunos navegadores
    bloquean el audio automático."""
    t = json.dumps(texto, ensure_ascii=False).replace("</", "<\\/")
    lang = json.dumps(idioma)
    rate = max(0.5, min(2.0, velocidad / 170))
    return f"""
<div style="font-family:sans-serif">
  <button id="b" style="padding:6px 12px;border-radius:6px;border:1px solid #999;cursor:pointer">
    🔊 Escuchar respuesta</button>
  <span id="m" style="color:#666;font-size:13px;margin-left:8px"></span>
</div>
<script>
  const texto = {t}; const lang = {lang};
  function hablar() {{
    if (!('speechSynthesis' in window)) {{
      document.getElementById('m').textContent = 'Este navegador no tiene síntesis de voz.'; return; }}
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(texto);
    u.lang = lang; u.rate = {rate};
    const v = speechSynthesis.getVoices().find(x => x.lang && x.lang.toLowerCase().startsWith(lang.slice(0, 2).toLowerCase()));
    if (v) u.voice = v;
    speechSynthesis.speak(u);
  }}
  document.getElementById('b').onclick = hablar;
  setTimeout(hablar, 400);
</script>"""


def mostrar_html(html, alto=60):
    """st.iframe en versiones nuevas de Streamlit; components.html en las anteriores."""
    if hasattr(st, "iframe"):
        st.iframe(html, height=alto)
    else:
        import streamlit.components.v1 as components
        components.html(html, height=alto)


# ---------------------------- voz → texto --------------------------------------
def transcribir(datos_wav, idioma="es-MX"):
    """Convierte audio WAV en texto con SpeechRecognition (Google Web Speech, requiere internet).
    Devuelve (texto, error)."""
    if sr is None:
        return None, "Falta la librería SpeechRecognition (pip install SpeechRecognition)."
    reconocedor = sr.Recognizer()
    try:
        with sr.AudioFile(io.BytesIO(datos_wav)) as fuente:
            audio = reconocedor.record(fuente)
    except Exception as e:
        return None, f"No pude leer el audio grabado ({e})."
    try:
        return reconocedor.recognize_google(audio, language=idioma), None
    except sr.UnknownValueError:
        return None, "No te entendí. Intenta hablar más cerca del micrófono y un poco más despacio."
    except sr.RequestError as e:
        return None, f"No pude conectar con el servicio de reconocimiento de voz (se necesita internet): {e}"


# ---------------------------- comandos hablados ---------------------------------
_COMANDOS = [
    ("ayuda", r"^(ayuda|que puedo decir|comandos)\b"),
    ("leer", r"^(lee|leer|lectura de|dime)\s+(las\s+reglas|la\s+base|todas\s+las\s+reglas|los\s+hechos|el\s+conocimiento)\b"),
    ("deducir", r"^(que\s+se\s+(puede\s+)?(deduce|deducir|concluye|concluir)|que\s+(puedo|podemos)\s+(deducir|concluir)"
                r"|deduce(\s+todo)?|deducir\s+todo|hacia\s+adelante|encadenamiento\s+hacia\s+adelante)\b"),
    ("agregar", r"^(agrega|agregar|anade|anadir|inserta|insertar|dicta|regla|hecho)\b"),
    ("preguntar", r"^(pregunta|pregunto|preguntar|demuestra|demostrar|verifica|verificar|comprueba|comprobar|consulta)\b"),
]
_PREFIJOS_AGREGAR = r"^(?:la\s+siguiente\s+regla|el\s+siguiente\s+hecho|la\s+regla|el\s+hecho|que)\s+"
_PREFIJOS_PREGUNTA = (r"^(?:es\s+cierto\s+que|es\s+verdad\s+que|se\s+puede\s+demostrar\s+que|puedo\s+demostrar\s+que|"
                      r"es\s+posible\s+demostrar\s+que|se\s+cumple\s+que|demuestra\s+que|que)\s+")


def _quitar_prefijos(texto, patron):
    """Quita (varias veces) prefijos como «que», «es verdad que»…"""
    while True:
        m = re.match(patron, sin_acentos(texto).lower())
        if not m:
            return texto
        texto = texto[m.end():]


def interpretar_comando(texto, modo="agregar"):
    """Devuelve (acción, contenido). Si no empieza con una palabra de comando, usa `modo`."""
    t = limpiar(texto)
    plano = sin_acentos(t).lower()
    for accion, patron in _COMANDOS:
        m = re.match(patron, plano)
        if m:
            resto = t[m.end():].lstrip(" :,")
            if accion == "agregar":
                resto = _quitar_prefijos(resto, _PREFIJOS_AGREGAR)
            return accion, resto
    return modo, t


def pregunta_a_meta(contenido, atomos):
    """«¿voy a trabajar?» → (metas, texto de la meta). Las metas son literales."""
    t = _quitar_prefijos(limpiar(contenido), _PREFIJOS_PREGUNTA)
    plano = sin_acentos(t).lower()
    if re.match(r"^si\s", plano) and "entonces" not in plano and "," not in t:
        t = t[3:].lstrip()  # «pregunta si voy a trabajar»
    if not t:
        raise ValueError("No escuché qué quieres demostrar.")
    metas = conj_literales(_nnf(analizar(t, atomos)))
    if metas is None:
        raise ValueError("la pregunta debe ser un hecho, su negación o varios unidos con «y».")
    return metas, t[0].upper() + t[1:]


def id_hablado(id_regla):
    m = re.fullmatch(r"R(\d+)(?:\.(\d+))?", id_regla)
    if not m:
        return id_regla
    return f"la regla {m.group(1)}" + (f", parte {m.group(2)}" if m.group(2) else "")


def reglas_en_orden(res):
    """Reglas de la demostración, de las más básicas a la última (post-orden)."""
    orden, vistos, pila = [], set(), [(res.raiz, False)]
    while pila:
        n, visitado = pila.pop()
        if not n.ok:
            continue
        if visitado:
            if n.tipo == "regla" and n.dato.id not in vistos:
                vistos.add(n.dato.id)
                orden.append(n.dato)
        else:
            pila.append((n, True))
            for h in reversed(n.hijos):
                pila.append((h, False))
    return orden


def _razones_fallo(res, hechos, sig, metas, maximo=3):
    razones, pila = [], [res.raiz]
    while pila and len(razones) < maximo:
        n = pila.pop()
        if n.ok:
            continue
        if n.tipo in ("fallo", "ciclo") and n.dato is not None:
            l = n.dato
            if contrario(l) in hechos:
                r = f"se sabe lo contrario: {frase_lit(contrario(l), sig)}"
            elif n.tipo == "ciclo":
                r = f"para demostrar que {frase_lit(l, sig)} haría falta haberlo demostrado antes"
            elif l in metas:
                r = "no es un hecho ni lo concluye ninguna regla"
            else:
                r = f"falta demostrar que {frase_lit(l, sig)}, porque no es un hecho ni lo concluye ninguna regla"
            if r not in razones:
                razones.append(r)
        else:
            pila.extend(reversed(n.hijos))
    return razones


def explicar_atras_hablado(res, base, metas, sig):
    objetivo = " y ".join(frase_lit(m, sig) for m in metas)
    if res.ok:
        partes = [f"Sí, se puede demostrar que {objetivo}."]
        reglas = reglas_en_orden(res)
        if not reglas:
            partes.append("Es un hecho que ya se conoce.")
        for r in reglas:
            conds = " y ".join(frase_lit(p, sig) for p in r.premisas)
            partes.append(f"Por {id_hablado(r.id)}: como {conds}, entonces {frase_lit(r.conclusion, sig)}.")
        if res.hechos_usados:
            partes.append("Los hechos en que se apoya son: "
                          + "; ".join(frase_lit(h, sig) for h, _ in res.hechos_usados) + ".")
        return " ".join(partes)
    razones = _razones_fallo(res, {l for l, _ in base.hechos}, sig, metas)
    texto = f"No se puede demostrar que {objetivo}."
    if razones:
        texto += " " + ". ".join(r[0].upper() + r[1:] for r in razones) + "."
    return texto


def texto_hablado_adelante(res, base, metas, sig, maximo=8):
    partes = []
    if res.contradiccion:
        partes.append("Atención: se llegó a una contradicción, así que la base es inconsistente.")
    n = len(res.pasos)
    if n == 0:
        partes.append("Con los hechos dados no se puede disparar ninguna regla.")
    else:
        partes.append("Se disparó 1 regla." if n == 1 else f"Se dispararon {n} reglas.")
        k = 0
        for l in res.orden:
            origen = res.conocidos[l]
            if origen[0] != "regla":
                continue
            k += 1
            if k > maximo:
                partes.append(f"Y así sucesivamente hasta completar {n} pasos.")
                break
            r = origen[1]
            conds = " y ".join(frase_lit(p, sig) for p in r.premisas)
            partes.append(f"{id_hablado(r.id).capitalize()} se dispara porque {conds}, "
                          f"y se concluye que {frase_lit(l, sig)}.")
    for m in metas or []:
        if m in res.conocidos:
            partes.append(f"La meta se cumple: {frase_lit(m, sig)}.")
        else:
            partes.append(f"La meta no se pudo deducir: {frase_lit(m, sig)}.")
    return " ".join(partes)


def texto_hablado_tablero(abiertas, atomos, maximo=3):
    if not abiertas:
        return ("La base es inconsistente: todas las ramas se cierran, así que no existe ninguna situación "
                "en la que todas las reglas sean verdaderas.")
    letras = list(atomos.significado)
    partes = [f"La base es consistente. Hay {len(abiertas)} rama" + ("" if len(abiertas) == 1 else "s")
              + " abierta" + ("" if len(abiertas) == 1 else "s") + "."]
    for i, hoja in enumerate(abiertas[:maximo], 1):
        frase = frase_modelo(atomos.significado, letras, Tablero.literales(hoja)).replace("; ", " y ")
        partes.append(f"Rama {i}: no impone restricciones." if frase == "sin restricciones"
                      else f"Rama {i}: todas las reglas se cumplen cuando {frase}.")
    if len(abiertas) > maximo:
        partes.append("Las demás ramas están en pantalla.")
    return " ".join(partes)


def procesar_comando(texto, modo, texto_reglas):
    """Interpreta lo dicho (o escrito) y devuelve qué hacer:
    {'respuesta', 'texto_reglas', 'agregada', 'metodo', 'meta'}  (None = sin cambio)."""
    salida = {"respuesta": "", "texto_reglas": None, "agregada": None, "metodo": None, "meta": None}
    accion, contenido = interpretar_comando(texto, modo)
    lineas = separar_reglas(texto_reglas)
    if accion == "ayuda":
        salida["respuesta"] = AYUDA_VOZ
        return salida
    if accion == "leer":
        if not lineas:
            salida["respuesta"] = "La base está vacía."
        else:
            vistas = lineas[:15]
            salida["respuesta"] = (f"La base tiene {len(lineas)} línea" + ("" if len(lineas) == 1 else "s") + ". "
                                   + " ".join(f"Línea {i}: {l}." for i, l in enumerate(vistas, 1))
                                   + (" Hay más líneas en pantalla." if len(lineas) > 15 else ""))
        return salida

    atomos = TablaAtomos()
    try:
        formulas = [analizar(l, atomos) for l in lineas]
    except ValueError as e:
        salida["respuesta"] = f"La base actual tiene un error: {e}"
        return salida

    if accion == "agregar":
        if not contenido:
            salida["respuesta"] = "No escuché qué quieres agregar."
            return salida
        try:
            f = analizar(contenido, atomos)
        except ValueError as e:
            salida["respuesta"] = f"No pude interpretar eso como un hecho o una regla: {e}"
            return salida
        hechos, reglas, ignoradas = _extraer(f)
        tipo = "el hecho" if hechos and not reglas and not ignoradas else (
            "la regla" if reglas and not hechos and not ignoradas else "la fórmula")
        linea = limpiar(contenido)
        linea = linea[0].upper() + linea[1:]
        nuevo = (texto_reglas.rstrip("\n") + "\n" + linea) if texto_reglas.strip() else linea
        n = len(separar_reglas(nuevo))
        salida.update(texto_reglas=nuevo, agregada=linea,
                      respuesta=f"Agregué {tipo}: {linea}. Ahora hay {n} línea" + ("" if n == 1 else "s") + " en la base.")
        return salida

    base = BaseConocimiento(formulas)
    if accion == "preguntar":
        try:
            metas, meta_texto = pregunta_a_meta(contenido, atomos)
        except ValueError as e:
            salida["respuesta"] = f"No pude interpretar la pregunta: {e}"
            return salida
        res = encadenar_atras(base, metas, atomos.significado)
        salida.update(respuesta=explicar_atras_hablado(res, base, metas, atomos.significado),
                      metodo=METODOS[2], meta=meta_texto)
        return salida

    # deducir
    res = encadenar_adelante(base, None, False, atomos.significado)
    salida.update(respuesta=texto_hablado_adelante(res, base, None, atomos.significado),
                  metodo=METODOS[1], meta="")
    return salida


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
    "Encadenamiento: animales": (
        "Si tiene plumas entonces es un ave\n"
        "Si es un ave y no vuela entonces es un pingüino\n"
        "Si pone huevos y tiene pico entonces es un ave\n"
        "Tiene pico\n"
        "Pone huevos\n"
        "No vuela"
    ),
    "Encadenamiento: diagnóstico": (
        "Si hay fiebre y hay tos entonces hay gripe\n"
        "Si hay gripe o hay covid entonces se recomienda reposo\n"
        "Si se recomienda reposo y no hay gravedad entonces se queda en casa\n"
        "Hay fiebre\n"
        "Hay tos\n"
        "No hay gravedad"
    ),
}
EJEMPLOS_META = {
    "Día / lluvia / trabajo": "Voy a trabajar",
    "Inconsistente": "Me mojo",
    "Todos los conectivos": "Apruebo",
    "Encadenamiento: animales": "Es un pingüino",
    "Encadenamiento: diagnóstico": "Se queda en casa",
}
METODOS = ["Tablero semántico", "Encadenamiento hacia adelante", "Encadenamiento hacia atrás"]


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
        st.session_state["meta_ce"] = EJEMPLOS_META.get(nombre, "")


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


def frase_lit(lit, significado):
    letra = lit[1][1] if lit[0] == "no" else lit[1]
    texto = significado.get(letra, letra)
    texto = texto[0].lower() + texto[1:]
    return "no " + texto if lit[0] == "no" else texto


def _mostrar_base(base, sig):
    c1, c2 = st.columns([1, 2])
    with c1:
        st.markdown("**Hechos iniciales**")
        if base.hechos:
            vista = base.hechos[:MAX_FILAS_TABLA]
            st.dataframe(pd.DataFrame({"Hecho": [desc_lit(h, sig) for h, _ in vista],
                                       "Línea": [o for _, o in vista]}), hide_index=True)
        else:
            st.warning("No hay hechos: escribe al menos uno (por ejemplo «Es de día»).")
    with c2:
        st.markdown("**Reglas «si… entonces»**")
        if base.reglas:
            vista = base.reglas[:MAX_FILAS_TABLA]
            st.dataframe(pd.DataFrame({
                "Regla": [r.id for r in vista],
                "Forma": [r.texto() for r in vista],
                "En palabras": ["Si " + " y ".join(frase_lit(p, sig) for p in r.premisas)
                                + ", entonces " + frase_lit(r.conclusion, sig) for r in vista],
            }), hide_index=True)
        else:
            st.warning("No hay reglas «si… entonces».")
    if base.ignoradas:
        with st.expander(f"⚠ {len(base.ignoradas)} línea(s) que el encadenamiento no usa"):
            st.dataframe(pd.DataFrame({"Línea": [i[0] for i in base.ignoradas],
                                       "Fórmula": [i[1] for i in base.ignoradas],
                                       "Motivo": [i[2] for i in base.ignoradas]}), hide_index=True)
            st.caption("El encadenamiento solo trabaja con hechos y reglas «condiciones → hecho». "
                       "Para esas líneas usa el tablero semántico.")


def informe_adelante(base, res, metas, sig):
    L = ["=== ENCADENAMIENTO HACIA ADELANTE ===", "", "Hechos iniciales:"]
    L += [f"  {desc_lit(h, sig)}  ({o})" for h, o in base.hechos]
    L += ["", "Reglas:"] + [f"  {r.id}: {r.texto()}" for r in base.reglas]
    L += ["", "Pasos:"]
    L += [f"  {p['paso']}. {p['explicación']}   (regla {p['regla disparada']}; aplicables: {p['reglas aplicables']}; "
          f"hecho nuevo: {p['hecho nuevo']})" for p in res.pasos] or ["  (ninguna regla se pudo disparar)"]
    L += ["", "Hechos conocidos al final:"] + [f"  {desc_lit(l, sig)}" for l in res.orden]
    if res.contradiccion:
        L += ["", f"CONTRADICCIÓN: {desc_lit(res.contradiccion[0], sig)} y {desc_lit(res.contradiccion[1], sig)}."]
    for m in metas or []:
        L += ["", f"Meta {desc_lit(m, sig)}: " + ("DEMOSTRADA" if m in res.conocidos else "NO se pudo deducir")]
        if m in res.conocidos:
            L += ["  " + x for x in derivacion_texto(res, m, sig)]
    return "\n".join(L)


# ---------------------------- voz en la interfaz ----------------------------------
MODOS_VOZ = {"Agregar hecho o regla": "agregar",
             "Preguntar (hacia atrás)": "preguntar",
             "Qué se deduce (hacia adelante)": "deducir"}
IDIOMAS_VOZ = ["es-MX", "es-ES", "es-US", "es-AR", "en-US"]


@st.cache_data(show_spinner=False, max_entries=40, ttl=900)
def _audio_pyttsx3(texto, voz_id, velocidad):
    return sintetizar_pyttsx3(texto, voz_id, velocidad)


@st.cache_data(show_spinner=False, ttl=600)
def _voces_cache():
    return voces_pyttsx3()


def hablar(texto):
    """Dice `texto` en voz alta con el motor elegido en la barra lateral."""
    texto = limpiar_para_voz(texto)
    if not texto:
        return
    motor = st.session_state.get("voz_motor", MOTOR_PY if hay_pyttsx3() else MOTOR_WEB)
    velocidad = st.session_state.get("voz_velocidad", 170)
    idioma = st.session_state.get("voz_idioma", "es-MX")
    if motor == MOTOR_PY:
        with st.spinner("Generando la voz…"):
            datos, error = _audio_pyttsx3(texto, st.session_state.get("voz_id"), velocidad)
        if datos:
            try:
                st.audio(datos, format=mime_audio(datos), autoplay=True)
            except TypeError:  # Streamlit antiguo sin autoplay
                st.audio(datos, format=mime_audio(datos))
            return
        st.warning(f"{error} Se usa la voz del navegador.")
    mostrar_html(html_voz_navegador(texto, idioma, velocidad), 56)


def boton_leer(texto, clave):
    if st.button("🔊 Leer el resultado en voz alta", key=clave):
        st.session_state["voz_ultima"] = texto
        hablar(texto)


def _hablar_cb(texto):
    st.session_state["voz_ultima"] = texto
    st.session_state["voz_hablar"] = texto


def _voz_ejecutar(texto, origen):
    """Aplica un comando (dicho o escrito): cambia la base, la meta o el método y prepara la respuesta."""
    modo = MODOS_VOZ.get(st.session_state.get("voz_modo"), "agregar")
    r = procesar_comando(texto, modo, st.session_state.get("texto_reglas", ""))
    log = st.session_state.setdefault("voz_log", [])
    log.append(("tú", texto, origen))
    log.append(("sistema", r["respuesta"], ""))
    if r["texto_reglas"] is not None:
        st.session_state["texto_reglas"] = r["texto_reglas"]
        st.session_state["voz_deshacer"] = r["agregada"]
    if r["metodo"]:
        st.session_state["metodo"] = r["metodo"]
    if r["meta"] is not None:
        st.session_state["meta_ce"] = r["meta"]
    st.session_state["voz_ultima"] = r["respuesta"]
    if st.session_state.get("voz_activa", True):
        st.session_state["voz_hablar"] = r["respuesta"]


def _voz_audio_cb():
    clave = f"voz_audio_{st.session_state.get('voz_n', 0)}"
    archivo = st.session_state.get(clave)
    if archivo is None:
        return
    texto, error = transcribir(archivo.getvalue(), st.session_state.get("voz_idioma", "es-MX"))
    st.session_state["voz_n"] = st.session_state.get("voz_n", 0) + 1  # graba de nuevo con un widget limpio
    if error:
        st.session_state.setdefault("voz_log", []).append(("sistema", error, ""))
        if st.session_state.get("voz_activa", True) and error.startswith("No te entendí"):
            st.session_state["voz_hablar"] = "No te entendí. Intenta de nuevo."
        return
    _voz_ejecutar(texto, "voz")


def _voz_texto_cb():
    texto = st.session_state.get("voz_texto", "").strip()
    if texto:
        _voz_ejecutar(texto, "texto")
    st.session_state["voz_texto"] = ""


def _voz_deshacer():
    linea = st.session_state.get("voz_deshacer")
    texto = st.session_state.get("texto_reglas", "")
    if linea:
        lineas = texto.split("\n")
        for i in range(len(lineas) - 1, -1, -1):
            if lineas[i].strip() == linea.strip():
                del lineas[i]
                break
        st.session_state["texto_reglas"] = "\n".join(lineas)
        st.session_state.setdefault("voz_log", []).append(("sistema", f"Quité la línea: {linea}", ""))
    st.session_state["voz_deshacer"] = None


def ui_voz_config():
    """Opciones de voz en la barra lateral."""
    st.divider()
    st.subheader("🔊 Voz")
    st.checkbox("Responder en voz alta", value=True, key="voz_activa")
    st.radio("Motor de síntesis de voz", [MOTOR_PY, MOTOR_WEB], index=0 if hay_pyttsx3() else 1, key="voz_motor")
    if not hay_pyttsx3():
        st.caption("pyttsx3 no está instalado (`pip install pyttsx3`); se usa la voz del navegador.")
    st.selectbox("Idioma", IDIOMAS_VOZ, key="voz_idioma",
                 help="Idioma del reconocimiento de lo que dices y de la voz del navegador.")
    st.slider("Velocidad de la voz (palabras por minuto)", 100, 260, 170, 10, key="voz_velocidad")
    if st.session_state.get("voz_motor", MOTOR_PY) == MOTOR_PY and hay_pyttsx3():
        voces, error = _voces_cache()
        if voces:
            es = [v["id"] for v in voces if voz_es_espanol(v)]
            ids = es + [v["id"] for v in voces if v["id"] not in es]
            nombres = {v["id"]: v["nombre"] for v in voces}
            st.selectbox("Voz instalada", ids, format_func=lambda i: nombres[i], key="voz_id")
            if not es:
                st.caption("No hay voces en español instaladas en el sistema; instala una en la "
                           "configuración de voz de tu sistema operativo.")
        elif error:
            st.caption(f"No se pudieron listar las voces: {error}")
    st.button("🔊 Probar voz", on_click=_hablar_cb,
              args=("Hola. Soy el motor de inferencia y ya puedo hablar.",))


def ui_panel_voz():
    st.session_state.setdefault("voz_n", 0)
    st.session_state.setdefault("voz_log", [])
    with st.expander("🎤 Interfaz de voz: dicta hechos, reglas o preguntas", expanded=True):
        if sr is None:
            st.warning("Para dictar por micrófono falta instalar SpeechRecognition: `pip install SpeechRecognition`. "
                       "Mientras tanto puedes escribir los comandos abajo.")
        st.radio("Si no digo ningún comando, quiero…", list(MODOS_VOZ), horizontal=True, key="voz_modo")
        st.caption("Comandos: **«agrega** si llueve entonces me mojo**»**, **«hecho** es de día**»**, "
                   "**«pregunta** voy a trabajar**»**, **«qué se deduce»**, **«lee las reglas»**, **«ayuda»**. "
                   "Pulsa el micrófono, habla y vuelve a pulsar para terminar.")
        clave = f"voz_audio_{st.session_state['voz_n']}"
        if hasattr(st, "audio_input"):
            try:
                st.audio_input("Grabar", key=clave, sample_rate=16000, on_change=_voz_audio_cb,
                               label_visibility="collapsed")
            except TypeError:
                st.audio_input("Grabar", key=clave, on_change=_voz_audio_cb, label_visibility="collapsed")
        else:
            st.file_uploader("Sube un audio WAV con lo que quieres decir", type=["wav"], key=clave,
                             on_change=_voz_audio_cb)
        c1, c2 = st.columns([5, 1])
        with c1:
            st.text_input("O escríbelo", key="voz_texto", on_change=_voz_texto_cb, label_visibility="collapsed",
                          placeholder="…o escribe lo que dirías: pregunta voy a trabajar · agrega si llueve entonces me mojo")
        with c2:
            st.button("Enviar", on_click=_voz_texto_cb)
        for rol, txt, origen in st.session_state["voz_log"][-8:]:
            if rol == "tú":
                st.markdown(f"🧑 **Tú** ({'voz' if origen == 'voz' else 'texto'}): {txt}")
            else:
                st.markdown(f"🤖 **Sistema:** {txt}")
        b1, b2, b3 = st.columns(3)
        with b1:
            st.button("↩ Deshacer la última línea agregada", on_click=_voz_deshacer,
                      disabled=not st.session_state.get("voz_deshacer"))
        with b2:
            st.button("🔊 Repetir la última respuesta", on_click=_hablar_cb,
                      args=(st.session_state.get("voz_ultima", ""),),
                      disabled=not st.session_state.get("voz_ultima"))
        with b3:
            st.button("🗑 Borrar la conversación", on_click=lambda: st.session_state.update(voz_log=[]))
        pendiente = st.session_state.pop("voz_hablar", None)
        if pendiente:
            hablar(pendiente)


def ui_adelante(base, metas, atomos, dibujo, ancho_rama, alto_nivel):
    sig = atomos.significado
    st.subheader("3. Encadenamiento hacia adelante")
    st.caption("Parte de los hechos y dispara las reglas cuyas condiciones ya se cumplen "
               "(si hay varias, la que aparece primero en la base) hasta no deducir nada nuevo "
               "o llegar a la meta.")
    _mostrar_base(base, sig)
    parar = st.checkbox("Detenerse al alcanzar la meta", value=True, disabled=not metas)
    res = encadenar_adelante(base, metas, parar, sig)

    st.subheader("4. Resultado")
    if res.contradiccion:
        a, b = res.contradiccion
        st.error(f"**Contradicción:** se llegó a {desc_lit(a, sig)} y también a {desc_lit(b, sig)}. "
                 "La base es inconsistente.")
    if metas:
        faltan = [m for m in metas if m not in res.conocidos]
        if not faltan and res.contradiccion:
            st.warning("La meta aparece entre los hechos deducidos, pero la base es **inconsistente**, "
                       "así que ese resultado no es confiable.")
        elif not faltan:
            st.success("**Meta demostrada:** " + " y ".join(desc_lit(m, sig) for m in metas)
                       + (" (se detuvo al alcanzarla)." if res.detenido_por_meta else "."))
        else:
            extra = [f"se dedujo lo contrario de {desc_lit(m, sig)}" for m in faltan if contrario(m) in res.conocidos]
            st.warning("**La meta no se pudo deducir:** falta " + ", ".join(desc_lit(m, sig) for m in faltan)
                       + (f" ({'; '.join(extra)})" if extra else "") + ".")
    else:
        st.info("Sin meta: se calcularon todos los hechos que se pueden deducir.")
    deducidos = [l for l in res.orden if res.conocidos[l][0] == "regla"]
    st.write(f"Hechos dados: **{len(res.orden) - len(deducidos)}** · Hechos deducidos: **{len(deducidos)}** · "
             f"Reglas disparadas: **{len(res.pasos)}**")

    with st.expander("Traza paso a paso", expanded=True):
        if res.pasos:
            st.dataframe(pd.DataFrame(res.pasos[:2000]), hide_index=True)
            if len(res.pasos) > 2000:
                st.caption("Se muestran los primeros 2000 pasos; el informe descargable los incluye todos.")
        else:
            st.write("Ninguna regla pudo dispararse con los hechos dados.")
    with st.expander("Hechos deducidos"):
        if deducidos:
            vista = deducidos[:MAX_FILAS_TABLA]
            st.dataframe(pd.DataFrame({
                "Hecho": [desc_lit(l, sig) for l in vista],
                "Regla": [res.conocidos[l][1].id for l in vista],
                "Condiciones": [" ∧ ".join(a_texto(p) for p in res.conocidos[l][1].premisas) for l in vista],
            }), hide_index=True)
        else:
            st.write("No se dedujo ningún hecho nuevo.")

    if res.orden:
        st.subheader("5. Grafo de derivación")
        solo = False
        if metas and all(m in res.conocidos for m in metas):
            solo = st.checkbox("Mostrar solo lo necesario para la meta", value=True)
        modo = {"Automático": "auto", "Cajas": "cajas", "Compacto": "compacto"}[dibujo]
        fig, compacto, n = figura_adelante(res, metas, sig, solo, ancho_col=ancho_rama + 60,
                                           alto_fila=alto_nivel, modo=modo)
        mostrar_figura(fig, compacto)
        st.caption(f"{n} hecho(s) dibujados · azul = hecho dado · verde = deducido · naranja = meta · "
                   "amarillo = regla disparada. Las flechas van de las condiciones a la conclusión.")
    if metas:
        with st.expander("Cómo se llegó a la meta"):
            for m in metas:
                if m in res.conocidos:
                    st.code("\n".join(derivacion_texto(res, m, sig)), language=None)
    boton_leer(texto_hablado_adelante(res, base, metas, sig), "leer_adelante")
    st.download_button("Descargar informe (.txt)", data=informe_adelante(base, res, metas, sig),
                       file_name="encadenamiento_adelante.txt", mime="text/plain")


def ui_atras(base, metas, atomos, dibujo, ancho_rama, alto_nivel):
    sig = atomos.significado
    st.subheader("3. Encadenamiento hacia atrás")
    st.caption("Parte de la meta: busca un hecho o una regla que la concluya y trata de demostrar "
               "sus condiciones como nuevas submetas, de forma recursiva.")
    _mostrar_base(base, sig)
    if not metas:
        st.info("Escribe una **meta** arriba (por ejemplo «Voy a trabajar» o «No voy a trabajar») para iniciar la búsqueda.")
        return
    try:
        res = encadenar_atras(base, metas, sig)
    except ValueError as e:
        st.error(str(e))
        return

    st.subheader("4. Resultado")
    if res.ok:
        st.success("**Meta demostrada:** " + " y ".join(desc_lit(m, sig) for m in metas) + ".")
    else:
        st.error("**La meta no se puede demostrar** con los hechos y reglas dados.")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Hechos que se usaron**")
        if res.hechos_usados:
            st.dataframe(pd.DataFrame({"Hecho": [desc_lit(h, sig) for h, _ in res.hechos_usados],
                                       "Línea": [o for _, o in res.hechos_usados]}), hide_index=True)
        else:
            st.write("—")
    with c2:
        st.markdown("**Reglas que se usaron**")
        if res.reglas_usadas:
            st.dataframe(pd.DataFrame({"Regla": [r.id for r in res.reglas_usadas],
                                       "Forma": [r.texto() for r in res.reglas_usadas]}), hide_index=True)
        else:
            st.write("—")

    boton_leer(explicar_atras_hablado(res, base, metas, sig), "leer_atras")

    st.subheader("5. Árbol de búsqueda")
    modo = {"Automático": "auto", "Cajas": "cajas", "Compacto": "compacto"}[dibujo]
    fig, compacto = figura_busqueda(res, ancho_rama, alto_nivel, modo)
    mostrar_figura(fig, compacto)
    st.caption(f"{len(res.nodos):,} nodos · verde = demostrado ✓ · rojo = no demostrable ✕ · "
               "naranja = ciclo · cada regla exige demostrar TODAS sus condiciones (Y); "
               "una meta se logra con CUALQUIERA de sus reglas (O).")
    with st.expander("Árbol en texto (para copiar)"):
        lineas = lineas_busqueda(res.raiz)
        st.code("\n".join(lineas[:MAX_LINEAS_TEXTO]), language=None)
        if len(lineas) > MAX_LINEAS_TEXTO:
            st.caption(f"Vista previa de {MAX_LINEAS_TEXTO} de {len(lineas):,} líneas; el archivo descargable está completo.")
        st.download_button("Descargar árbol de búsqueda (.txt)", data="\n".join(lineas),
                           file_name="encadenamiento_atras.txt", mime="text/plain")


def ui_tablero(formulas, atomos, estrategia, dibujo, ancho_rama, alto_nivel):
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

    boton_leer(texto_hablado_tablero(abiertas, atomos), "leer_tablero")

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



def main():
    st.set_page_config(page_title="Inferencia con reglas", page_icon="🌳", layout="wide")
    st.title("Inferencia con reglas en español")
    st.caption("Escribe o dicta hechos y reglas (una por línea) y elige el método: tablero semántico, "
               "encadenamiento hacia adelante o hacia atrás. El sistema puede responder en voz.")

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
            help="Solo para el tablero semántico. Estándar: todas las reglas de expansión, sin omitir nada. "
                 "Eficiente: no repite la expansión de una fórmula que la rama ya cumple; "
                 "da el mismo resultado con árboles mucho más pequeños (recomendado con muchas reglas).")
        dibujo = st.radio("Dibujo de los árboles", ["Automático", "Cajas", "Compacto"],
                          help="Cajas: texto en cada nodo (árboles pequeños). "
                               "Compacto: puntos con zoom y la fórmula al pasar el cursor (árboles grandes).")
        ancho_rama = st.slider("Ancho por rama (px)", 120, 400, 190, 10)
        alto_nivel = st.slider("Alto por nivel (px)", 40, 120, 62, 2)
        ui_voz_config()
        st.markdown(
            "**Conectores reconocidos**\n\n"
            "- «y» → ∧\n- «o» → ∨\n- «no» → ¬\n- «si … entonces …» → →\n- «si y solo si» ↔\n\n"
            "También: «no es cierto que …» → ¬ de toda la oración."
        )

    if "texto_reglas" not in st.session_state:
        st.session_state["texto_reglas"] = EJEMPLOS["Día / lluvia / trabajo"]
        st.session_state["meta_ce"] = EJEMPLOS_META["Día / lluvia / trabajo"]
    texto = st.text_area("Base de conocimiento (hechos y reglas, una por línea)", height=170, key="texto_reglas")
    st.download_button("Exportar reglas (.txt)", data=texto, file_name="reglas.txt",
                       mime="text/plain", disabled=not texto.strip())

    ui_panel_voz()

    metodo = st.radio("Método de inferencia", METODOS, horizontal=True, key="metodo")
    usa_meta = metodo != METODOS[0]
    meta_texto = st.text_input(
        "Meta" + (" (opcional)" if metodo == METODOS[1] else " (obligatoria)") if usa_meta
        else "Meta (solo para el encadenamiento)",
        key="meta_ce", disabled=not usa_meta,
        placeholder="Ej.: Voy a trabajar   ·   No voy a trabajar   ·   Es un ave y no vuela")
    if not usa_meta:
        meta_texto = ""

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
    metas = None
    if meta_texto.strip():
        try:
            metas = conj_literales(_nnf(analizar(meta_texto, atomos)))
        except ValueError as e:
            st.error(f"Meta no válida: {e}")
            return
        if metas is None:
            st.error("La meta debe ser un hecho, su negación («no …») o varios unidos con «y».")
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

    if metodo == METODOS[0]:
        ui_tablero(formulas, atomos, estrategia, dibujo, ancho_rama, alto_nivel)
    else:
        base = BaseConocimiento(formulas)
        if metodo == METODOS[1]:
            ui_adelante(base, metas, atomos, dibujo, ancho_rama, alto_nivel)
        else:
            ui_atras(base, metas, atomos, dibujo, ancho_rama, alto_nivel)


if __name__ == "__main__":
    main()