#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Tablero semántico (tableaux) a partir de reglas escritas en español.

Flujo:
  1. El usuario escribe reglas / hechos en lenguaje natural (uno por línea).
  2. Se detectan las proposiciones simples y se les asigna una letra (p, q, r…).
     La misma frase escrita igual es siempre el mismo átomo; «no ...» es ¬átomo.
  3. Los conectores del texto se convierten en fórmulas bien formadas.
  4. Se supone que TODAS las reglas son verdaderas y se construye el tablero
     con las reglas de expansión:
        alfa (no ramifican): ∧, ¬∨, ¬→, ¬¬
        beta (ramifican):    ∨, →, ↔, ¬∧, ¬↔
  5. Se cierran (✕) las ramas con un átomo y su negación; las que quedan
     abiertas dan los modelos (p = V, q = F, …).

Uso:
    python tableaux_logica.py              # modo interactivo
    python tableaux_logica.py --demo       # caso de prueba mínimo
    python tableaux_logica.py -a reglas.txt
    python tableaux_logica.py --demo --png salida.png --no-mostrar

Conectores reconocidos:
    «y» ∧ | «o» ∨ | «no» ¬ | «si … entonces …» → | «si y solo si» ↔
    También: «A solo si B» (A → B), «A si B» (B → A),
             «no es verdad que …» / «es falso que …» (negación de todo lo que sigue).
"""
import argparse
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from typing import Optional

sys.setrecursionlimit(10000)

# ----------------------------------------------------------------------------
# Fórmulas: tuplas
#   ('atom', 'p')  ('not', f)  ('and', a, b)  ('or', a, b)  ('imp', a, b)  ('iff', a, b)
# ----------------------------------------------------------------------------
SIMBOLO = {'and': '∧', 'or': '∨', 'imp': '→', 'iff': '↔'}

REGLAS_DEMO = [
    "Si es de día, entonces voy a trabajar",
    "Si llueve, entonces no voy a trabajar",
    "Es de día",
]


def neg(f):
    return ('not', f)


def es_literal(f):
    return f[0] == 'atom' or (f[0] == 'not' and f[1][0] == 'atom')


def complemento(lit):
    return ('not', lit) if lit[0] == 'atom' else lit[1]


def a_texto(f):
    """Fórmula -> texto con paréntesis donde hacen falta."""
    t = f[0]
    if t == 'atom':
        return f[1]
    if t == 'not':
        h = f[1]
        s = a_texto(h)
        return '¬' + (s if h[0] in ('atom', 'not') else '(' + s + ')')

    def hijo(h, lado):
        s = a_texto(h)
        if h[0] in SIMBOLO:
            # p ∧ q ∧ r se lee sin paréntesis (asociativo, plegado a la izquierda)
            if not (t in ('and', 'or') and h[0] == t and lado == 'izq'):
                return '(' + s + ')'
        return s

    return f'{hijo(f[1], "izq")} {SIMBOLO[t]} {hijo(f[2], "der")}'


# ----------------------------------------------------------------------------
# Lenguaje natural -> fórmulas
# ----------------------------------------------------------------------------
def sin_acentos(s):
    return ''.join(c for c in unicodedata.normalize('NFD', s)
                   if unicodedata.category(c) != 'Mn')


def normalizar(texto):
    t = unicodedata.normalize('NFC', texto).lower()
    t = t.replace('sólo', 'solo')
    t = re.sub(r'[,;:¿?¡!\."“”«»]', ' ', t)
    return re.sub(r'\s+', ' ', t).strip()


class Analizador:
    LETRAS = list('pqrstuvwxyzabcdefghijklmno')

    def __init__(self):
        self.letra_de = {}      # clave normalizada -> letra
        self.significado = {}   # letra -> texto (primera vez que apareció)

    def atomo(self, texto):
        texto = re.sub(r'^(es verdad que|es cierto que|ocurre que) ', '', texto).strip()
        if not texto:
            raise ValueError('hay una proposición vacía')
        clave = sin_acentos(texto)
        if clave not in self.letra_de:
            n = len(self.letra_de)
            letra = self.LETRAS[n] if n < len(self.LETRAS) else f'p{n - len(self.LETRAS) + 1}'
            self.letra_de[clave] = letra
            self.significado[letra] = texto
        return ('atom', self.letra_de[clave])

    def formula(self, t):
        t = t.strip()
        if not t:
            raise ValueError('falta una proposición')

        # ↔  (menor precedencia)
        sep = ' si y solo si '
        i = t.find(sep)
        if i >= 0:
            return ('iff', self.formula(t[:i]), self.formula(t[i + len(sep):]))

        # negación de todo lo que sigue
        for pref in ('no es verdad que ', 'no es cierto que ',
                     'es falso que ', 'es mentira que '):
            if t.startswith(pref):
                return ('not', self.formula(t[len(pref):]))

        # si ... entonces ...
        if t.startswith('si '):
            sep = ' entonces '
            i = t.find(sep)
            if i < 0:
                raise ValueError(f'«{t}»: falta «entonces»')
            return ('imp', self.formula(t[3:i]), self.formula(t[i + len(sep):]))

        # A solo si B  (A -> B)   |   A si B  (B -> A)
        sep = ' solo si '
        i = t.find(sep)
        if i >= 0:
            return ('imp', self.formula(t[:i]), self.formula(t[i + len(sep):]))
        sep = ' si '
        i = t.find(sep)
        if i > 0:
            return ('imp', self.formula(t[i + len(sep):]), self.formula(t[:i]))

        # o  (∨)
        partes = re.split(r'\s+o\s+', t)
        if len(partes) > 1:
            f = self.formula(partes[0])
            for p in partes[1:]:
                f = ('or', f, self.formula(p))
            return f

        # y  (∧)
        partes = re.split(r'\s+y\s+', t)
        if len(partes) > 1:
            f = self.formula(partes[0])
            for p in partes[1:]:
                f = ('and', f, self.formula(p))
            return f

        # no  (¬)
        if t.startswith('no '):
            return ('not', self.formula(t[3:]))

        return self.atomo(t)


# ----------------------------------------------------------------------------
# Reglas de expansión
# ----------------------------------------------------------------------------
def nombre_regla(f):
    if f[0] == 'not':
        return '¬' + {'and': '∧', 'or': '∨', 'imp': '→', 'iff': '↔', 'not': '¬'}[f[1][0]]
    return SIMBOLO[f[0]]


def expandir(f):
    """Devuelve (tipo, ramas); ramas = lista de listas de fórmulas."""
    t = f[0]
    if t == 'and':
        return 'alfa', [[f[1], f[2]]]
    if t == 'or':
        return 'beta', [[f[1]], [f[2]]]
    if t == 'imp':
        return 'beta', [[neg(f[1])], [f[2]]]
    if t == 'iff':
        return 'beta', [[f[1], f[2]], [neg(f[1]), neg(f[2])]]
    if t == 'not':
        g = f[1]
        if g[0] == 'not':
            return 'alfa', [[g[1]]]
        if g[0] == 'or':
            return 'alfa', [[neg(g[1]), neg(g[2])]]
        if g[0] == 'imp':
            return 'alfa', [[g[1], neg(g[2])]]
        if g[0] == 'and':
            return 'beta', [[neg(g[1])], [neg(g[2])]]
        if g[0] == 'iff':
            return 'beta', [[g[1], neg(g[2])], [neg(g[1]), g[2]]]
    raise ValueError('fórmula no expandible: ' + a_texto(f))


# ----------------------------------------------------------------------------
# Tablero
# ----------------------------------------------------------------------------
@dataclass(eq=False)
class Nodo:
    id: int
    f: tuple
    etiqueta: str = ''
    padre: Optional['Nodo'] = None
    hijos: list = field(default_factory=list)
    aplicada: int = 0               # nº de paso en que se expandió (0 = no aplicada)
    origen: Optional[int] = None    # id del nodo del que viene
    regla: str = ''
    cerrada: bool = False
    contradice: Optional[int] = None


class Tablero:
    def __init__(self, formulas):
        self.contador = 0
        self.paso = 0
        self.raiz = None
        self.tronco_cerrado_antes = False
        hoja = None
        for i, f in enumerate(formulas, 1):
            hoja = self._nuevo(hoja, f, etiqueta=f'R{i}')
            if hoja.cerrada:
                self.tronco_cerrado_antes = i < len(formulas)
                break
        self._construir()

    # -- utilidades de árbol
    def _nuevo(self, padre, f, etiqueta='', origen=None, regla=''):
        self.contador += 1
        n = Nodo(self.contador, f, etiqueta, padre, [], 0, origen, regla)
        if padre is None:
            self.raiz = n
        else:
            padre.hijos.append(n)
        if es_literal(f):
            comp = complemento(f)
            a = padre
            while a is not None:
                if a.f == comp:
                    n.cerrada = True
                    n.contradice = a.id
                    break
                a = a.padre
        return n

    @staticmethod
    def camino(n):
        res = []
        while n is not None:
            res.append(n)
            n = n.padre
        return res[::-1]

    def preorden(self):
        pila, res = [self.raiz], []
        while pila:
            n = pila.pop()
            res.append(n)
            pila.extend(reversed(n.hijos))
        return res

    def hojas(self):
        return [n for n in self.preorden() if not n.hijos]

    def ramas_abiertas(self):
        return [h for h in self.hojas() if not h.cerrada]

    def hojas_abiertas_bajo(self, n):
        if not n.hijos:
            return [] if n.cerrada else [n]
        res = []
        for h in n.hijos:
            res += self.hojas_abiertas_bajo(h)
        return res

    # -- construcción
    def _cadena(self, hoja, formulas, origen, regla, dedup):
        actual = hoja
        presentes = {a.f for a in self.camino(hoja)} if dedup else set()
        for f in formulas:
            if dedup and f in presentes:
                continue
            actual = self._nuevo(actual, f, origen=origen, regla=regla)
            presentes.add(f)
            if actual.cerrada:
                break

    def _candidato(self):
        """Primera fórmula pendiente; se prefieren las que no ramifican."""
        mejor = None
        for n in self.preorden():
            if es_literal(n.f) or n.aplicada:
                continue
            if not self.hojas_abiertas_bajo(n):
                continue
            tipo, _ = expandir(n.f)
            if tipo == 'alfa':
                return n
            if mejor is None:
                mejor = n
        return mejor

    def _construir(self):
        while True:
            n = self._candidato()
            if n is None:
                break
            tipo, ramas = expandir(n.f)
            hojas = self.hojas_abiertas_bajo(n)
            self.paso += 1
            n.aplicada = self.paso
            regla = nombre_regla(n.f)
            for h in hojas:
                for r in ramas:
                    self._cadena(h, r, n.id, regla, dedup=(tipo == 'alfa'))

    # -- resultados
    def modelo(self, hoja):
        m = {}
        for n in self.camino(hoja):
            if n.f[0] == 'atom':
                m[n.f[1]] = True
            elif n.f[0] == 'not' and n.f[1][0] == 'atom':
                m[n.f[1][1]] = False
        return m


# ----------------------------------------------------------------------------
# Presentación en texto
# ----------------------------------------------------------------------------
def etiqueta_texto(n):
    s = f'({n.id}) '
    if n.etiqueta:
        s += n.etiqueta + ': '
    s += a_texto(n.f)
    if n.aplicada:
        s += f' ✓{n.aplicada}'
    if n.origen:
        s += f'   ← ({n.origen}) {n.regla}'
    if n.cerrada:
        s += f'   ✕ CERRADA (contradice ({n.contradice}))'
    elif not n.hijos:
        s += '   ◯ ABIERTA'
    return s


def arbol_texto(n, primero='', resto=''):
    lineas, pre, cur = [], primero, n
    while True:
        lineas.append(pre + etiqueta_texto(cur))
        pre = resto
        if len(cur.hijos) == 1:
            cur = cur.hijos[0]
            continue
        break
    for i, h in enumerate(cur.hijos):
        ultimo = i == len(cur.hijos) - 1
        lineas += arbol_texto(h, resto + ('└─ ' if ultimo else '├─ '),
                              resto + ('   ' if ultimo else '│  '))
    return lineas


def asignacion_texto(modelo, letras):
    partes = []
    for l in letras:
        if l in modelo:
            partes.append(f'{l} = {"V" if modelo[l] else "F"}')
        else:
            partes.append(f'{l} = V o F (indistinto)')
    return ', '.join(partes)


def en_palabras(modelo, letras, significado):
    partes = []
    for l in letras:
        if l in modelo:
            partes.append(f'«{significado[l]}» ({l}) es {"verdadero" if modelo[l] else "falso"}')
    return '; '.join(partes)


def resumen(tab, letras, significado):
    hojas = tab.hojas()
    abiertas = tab.ramas_abiertas()
    cerradas = len(hojas) - len(abiertas)
    lineas = [f'Ramas: {len(hojas)} ({cerradas} cerrada(s) ✕, {len(abiertas)} abierta(s) ◯)']
    if not abiertas:
        lineas.append('RESULTADO: todas las ramas se cierran → la base de conocimiento es '
                      'INCONSISTENTE (no existe ninguna situación en la que todas las reglas '
                      'sean verdaderas).')
    else:
        lineas.append('RESULTADO: hay al menos una rama abierta → la base de conocimiento es '
                      'CONSISTENTE. Todas las reglas se cumplen cuando:')
        for i, h in enumerate(abiertas, 1):
            m = tab.modelo(h)
            lineas.append(f'  Rama abierta {i}: {asignacion_texto(m, letras)}')
            lineas.append(f'     En palabras: {en_palabras(m, letras, significado)}')
    return lineas


# ----------------------------------------------------------------------------
# Visualización con matplotlib
# ----------------------------------------------------------------------------
def dibujar(tab, lineas_info, ruta_png=None, mostrar=True):
    try:
        import matplotlib
        if not mostrar:
            matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError:
        print('(matplotlib no está instalado: pip install matplotlib; se omite el gráfico)')
        return

    pos, cont = {}, [0]

    def rec(n, prof):
        if not n.hijos:
            x = cont[0]
            cont[0] += 1
        else:
            xs = [rec(h, prof + 1) for h in n.hijos]
            x = (xs[0] + xs[-1]) / 2
        pos[n] = (x, -prof)
        return x

    rec(tab.raiz, 0)
    n_hojas = cont[0]
    prof_max = max(-y for _, y in pos.values())

    ancho = max(8, n_hojas * 3.4)
    alto_arbol = max(4, (prof_max + 1) * 1.0 + 0.5)
    alto_info = 0.27 * len(lineas_info) + 0.6
    fig, (ax, ax_i) = plt.subplots(2, 1, figsize=(ancho, alto_arbol + alto_info),
                                   gridspec_kw={'height_ratios': [alto_arbol, alto_info]})
    ax.set_xlim(-0.7, max(n_hojas - 0.3, 0.7))
    ax.set_ylim(-prof_max - 0.7, 0.7)
    ax.axis('off')
    ax.set_title('Tablero semántico  (✓n = fórmula aplicada en el paso n,  ✕ = rama cerrada,  '
                 '◯ = rama abierta)', fontsize=11)

    for n, (x, y) in pos.items():
        for h in n.hijos:
            hx, hy = pos[h]
            ax.plot([x, hx], [y, hy], color='#555555', lw=1.2, zorder=1)

    for n, (x, y) in pos.items():
        l1 = f'({n.id}) ' + (n.etiqueta + ': ' if n.etiqueta else '') + a_texto(n.f)
        if n.aplicada:
            l1 += f'  ✓{n.aplicada}'
        l2 = f'← ({n.origen}) {n.regla}' if n.origen else ''
        if n.cerrada:
            l3, fc, ec = f'✕ contradice ({n.contradice})', '#fde2e2', '#c62828'
        elif not n.hijos:
            l3, fc, ec = '◯ ABIERTA', '#dff5e1', '#2e7d32'
        else:
            l3, fc, ec = '', '#ffffff', '#777777'
        texto = '\n'.join(l for l in (l1, l2, l3) if l)
        ax.text(x, y, texto, ha='center', va='center', fontsize=9, zorder=2,
                bbox=dict(boxstyle='round,pad=0.35', fc=fc, ec=ec, lw=1.6))

    ax_i.axis('off')
    ax_i.text(0.0, 1.0, '\n'.join(lineas_info), va='top', ha='left', fontsize=9.5,
              transform=ax_i.transAxes)
    fig.tight_layout()
    if ruta_png:
        fig.savefig(ruta_png, dpi=150, bbox_inches='tight')
        print(f'Gráfico guardado en: {ruta_png}')
    if mostrar:
        plt.show()
    plt.close(fig)


# ----------------------------------------------------------------------------
# Entrada de reglas
# ----------------------------------------------------------------------------
def separar_reglas(texto):
    """Separa por salto de línea, punto o punto y coma; ignora vacíos."""
    return [r.strip() for r in re.split(r'[\n;\.]', texto) if r.strip()]


def leer_interactivo():
    print('Escribe una regla o hecho por línea (línea vacía para terminar).')
    print('Ej.: Si es de día, entonces voy a trabajar')
    lineas = []
    while True:
        try:
            l = input(f'  Regla {len(lineas) + 1}> ')
        except EOFError:
            break
        if not l.strip():
            break
        lineas.append(l)
    return separar_reglas('\n'.join(lineas))


def main():
    ap = argparse.ArgumentParser(description='Tablero semántico desde reglas en español')
    ap.add_argument('-a', '--archivo', help='archivo de texto con las reglas (una por línea)')
    ap.add_argument('--demo', action='store_true', help='usa el caso de prueba mínimo')
    ap.add_argument('--png', default='tablero.png', help='archivo PNG de salida (por defecto tablero.png)')
    ap.add_argument('--no-mostrar', action='store_true', help='no abrir la ventana del gráfico')
    ap.add_argument('--sin-grafico', action='store_true', help='solo salida en texto')
    args = ap.parse_args()

    if args.demo:
        reglas = list(REGLAS_DEMO)
    elif args.archivo:
        with open(args.archivo, encoding='utf-8') as fh:
            reglas = separar_reglas(fh.read())
    else:
        reglas = leer_interactivo()
    if not reglas:
        print('No se escribió ninguna regla.')
        return 1

    # 1-3. Lenguaje natural -> átomos y fórmulas
    an = Analizador()
    formulas = []
    for i, r in enumerate(reglas, 1):
        try:
            formulas.append(an.formula(normalizar(r)))
        except ValueError as e:
            print(f'No pude interpretar la regla {i} («{r}»): {e}')
            return 1

    letras = list(an.significado)
    print('\n=== TABLA DE ÁTOMOS ===')
    for l in letras:
        print(f'  {l} = {an.significado[l]}')

    print('\n=== REGLAS Y FÓRMULAS ===')
    for i, (r, f) in enumerate(zip(reglas, formulas), 1):
        print(f'  R{i}: {a_texto(f):<24} ({r})')

    # 4-5. Tablero
    tab = Tablero(formulas)
    print('\n=== TABLERO SEMÁNTICO (se supone que todas las reglas son verdaderas) ===')
    print('\n'.join(arbol_texto(tab.raiz)))
    if tab.tronco_cerrado_antes:
        print('  (el tronco ya se cerró antes de terminar de listar las reglas)')

    print('\n=== RESULTADO ===')
    res = resumen(tab, letras, an.significado)
    print('\n'.join(res))

    if not args.sin_grafico:
        info = ['Átomos:  ' + ' | '.join(f'{l} = {an.significado[l]}' for l in letras), '']
        info += [f'R{i}: {a_texto(f)}    ({r})' for i, (r, f) in enumerate(zip(reglas, formulas), 1)]
        info += [''] + res
        dibujar(tab, info, args.png, mostrar=not args.no_mostrar)
    return 0


if __name__ == '__main__':
    sys.exit(main())