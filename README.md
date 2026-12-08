# Inferencia con reglas en español

Aplicación web hecha con **Python, Streamlit y Plotly** que recibe una base de conocimiento escrita en español (hechos y reglas, una por línea) y permite razonar con ella de tres maneras:

1. **Tablero semántico (tableaux):** supone que todas las reglas son verdaderas, desarrolla las fórmulas en ramas y muestra en qué condiciones se cumplen todas (o si la base es contradictoria).
2. **Encadenamiento hacia adelante:** parte de los hechos y dispara reglas hasta deducir todo lo posible o llegar a una meta.
3. **Encadenamiento hacia atrás:** parte de una meta y busca qué hechos y reglas la demuestran.

Todo está en un solo archivo: `tablero_semantico_v4.py`.

---

## Contenido

- [Qué hace](#qué-hace)
- [Requisitos](#requisitos)
- [Instalación](#instalación)
- [Cómo ejecutarlo](#cómo-ejecutarlo)
- [Cómo se usa](#cómo-se-usa)
- [Cómo escribir las reglas](#cómo-escribir-las-reglas)
- [Método 1: tablero semántico](#método-1-tablero-semántico)
- [Método 2: encadenamiento hacia adelante](#método-2-encadenamiento-hacia-adelante)
- [Método 3: encadenamiento hacia atrás](#método-3-encadenamiento-hacia-atrás)
- [Importar y exportar](#importar-y-exportar)
- [Límites y limitaciones](#límites-y-limitaciones)
- [Estructura del código](#estructura-del-código)
- [Solución de problemas](#solución-de-problemas)

---

## Qué hace

Texto en español → proposiciones simples (`p`, `q`, `r`…) → fórmulas con `¬ ∧ ∨ → ↔` → razonamiento visual.

**Común a los tres métodos**
- Acepta **varias reglas a la vez** (la base de conocimiento completa) y **hechos simples** como «Es de día».
- Detecta cada proposición simple y le asigna una letra. La misma frase escrita igual es siempre el mismo átomo (se ignoran mayúsculas, acentos y puntuación).
- Reconoce la negación: «no voy a trabajar» es `¬q`, no un átomo nuevo.
- Muestra la **tabla de átomos** (letra y significado) y cada regla junto a su fórmula (`R1: p → q`).
- Importa y exporta las reglas en archivos `.txt`.

**Tablero semántico**
- Aplica las nueve reglas de expansión: `∧`, `¬∨`, `¬→`, `¬¬` (no ramifican) y `∨`, `→`, `↔`, `¬∧`, `¬↔` (ramifican).
- Marca las fórmulas ya aplicadas (✓), cierra las ramas con una fórmula y su negación (✕) y deja de dibujarlas en ese punto.
- Lista las ramas abiertas como asignaciones (`p = V, q = F, r = libre`) y verifica que cada una haga verdaderas todas las reglas.
- Si todas las ramas se cierran, informa que la base es **inconsistente**.
- Soporta bases con cientos o miles de reglas (estrategia «Eficiente», dibujo compacto).

**Encadenamiento**
- Hacia adelante: traza paso a paso y grafo de derivación.
- Hacia atrás: árbol de búsqueda Y/O con lo demostrado en verde y lo no demostrable en rojo.

---

## Requisitos

- **Python 3.9 o superior** (probado con 3.12).
- Las librerías de `requirements.txt`:

| Librería | Para qué se usa |
|---|---|
| `streamlit` | Interfaz web |
| `plotly` | Dibujo de los árboles y grafos |
| `pandas` | Tablas de la interfaz |

Probado con Streamlit 1.66. Necesitas internet solo para instalar las librerías (y, si descargas el árbol como HTML, para abrirlo, porque carga Plotly desde un CDN).

---

## Instalación

### 1. Preparar la carpeta

Crea una carpeta para el proyecto y guarda dentro:

```
mi-proyecto/
├── tablero_semantico.py
├── requirements.txt
└── README.md
```

Ábrela en VS Code con *Archivo → Abrir carpeta* y abre la terminal integrada (`Terminal → Nueva terminal`, o `Ctrl + ñ`).

> En VS Code instala también la extensión **Python** de Microsoft si no la tienes.

### 2. Crear un entorno virtual (recomendado)

**Windows (PowerShell)**
```powershell
python -m venv .venv
.venv\Scripts\activate
```

Si PowerShell marca un error de permisos («la ejecución de scripts está deshabilitada»), ejecuta **una sola vez**:
```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```
(responde `S`) y vuelve a activar el entorno. Otra opción es usar la terminal *Command Prompt* en lugar de PowerShell.

**Mac / Linux**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

Cuando el entorno está activo aparece `(.venv)` al inicio de la línea de la terminal.

### 3. Instalar las dependencias

```
pip install -r requirements.txt
```

o, si prefieres hacerlo a mano:
```
pip install streamlit plotly pandas
```

> Si `pip` no logra conectarse a `pypi.org` («Failed to resolve»), el problema es de red: prueba otra conexión, desactiva VPN/proxy o revisa el DNS. Algunas redes escolares bloquean `pypi.org`.

---

## Cómo ejecutarlo

Con el entorno activado y estando en la carpeta del proyecto:

```
python -m streamlit run tablero_semantico.py
```

Se abre el navegador en **http://localhost:8501**. Si no se abre solo, copia esa dirección en el navegador.

- La primera vez Streamlit pregunta por un correo (opcional): déjalo en blanco y presiona Enter.
- Para detener la aplicación, presiona `Ctrl + C` en la terminal.
- Al guardar cambios en el archivo, Streamlit ofrece **Rerun** arriba a la derecha.

> ⚠️ **No uses el botón ▶ de VS Code** (ni `python tablero_semantico.py`). Una app de Streamlit solo funciona con `streamlit run`; de otra forma verás cientos de mensajes `missing ScriptRunContext`.

### Atajo en VS Code (opcional)

Para ejecutarla con `F5`, crea el archivo `.vscode/launch.json`:

```json
{
  "version": "0.2.0",
  "configurations": [
    {
      "name": "Streamlit: inferencia",
      "type": "debugpy",
      "request": "launch",
      "module": "streamlit",
      "args": ["run", "${file}"],
      "console": "integratedTerminal"
    }
  ]
}
```

Abre `tablero_semantico.py`, presiona `F5` y elige la configuración. Si tu VS Code es antiguo y marca error en `"type"`, cambia `"debugpy"` por `"python"`.

### Las siguientes veces

```
.venv\Scripts\activate
python -m streamlit run tablero_semantico.py
```

---

## Cómo se usa

1. **Escribe o carga la base de conocimiento** en el cuadro de texto: una regla o hecho por línea. También puedes elegir un ejemplo en la barra lateral o importar un `.txt`.
2. **Elige el método** con el selector «Método de inferencia».
3. Si usas encadenamiento, escribe la **meta** (opcional hacia adelante, obligatoria hacia atrás).
4. Revisa las secciones que aparecen en pantalla:
   - **1. Átomos:** letra y significado de cada proposición.
   - **2. Reglas y fórmulas:** cada línea con su fórmula (`R1: p → q`).
   - **3 en adelante:** depende del método (ver abajo).

### Barra lateral

| Opción | Qué hace |
|---|---|
| Cargar ejemplo | Llena las reglas (y la meta) con un ejemplo. |
| Importar reglas (.txt) | Carga las reglas desde un archivo. |
| Estrategia del tablero | *Estándar* o *Eficiente* (solo para el tablero semántico). |
| Dibujo de los árboles | *Automático*, *Cajas* o *Compacto*. |
| Ancho por rama / Alto por nivel | Tamaño del dibujo en modo cajas. |

### Ejemplos incluidos

| Ejemplo | Para qué sirve |
|---|---|
| Día / lluvia / trabajo | El caso base: 2 ramas cerradas y 1 abierta (`p = V, q = V, r = F`). |
| Inconsistente | Base contradictoria: todas las ramas se cierran. |
| Todos los conectivos | Usa `y`, `o`, `no`, `si… entonces`, `si y solo si` y «no es cierto que». |
| Encadenamiento: animales | Meta «Es un pingüino». |
| Encadenamiento: diagnóstico | Meta «Se queda en casa». |

---

## Cómo escribir las reglas

Una regla o hecho **por línea**. También se aceptan `;` y `.` como separadores, y las líneas que empiezan con `#` son comentarios.

```
# Mi base de conocimiento
Si es de día, entonces voy a trabajar
Si llueve, entonces no voy a trabajar
Es de día
```

### Conectores

| Texto | Símbolo | Ejemplo |
|---|---|---|
| «y» | ∧ | `Llueve y hace frío` |
| «o» | ∨ | `Es de día o es de noche` |
| «no» | ¬ | `No voy a trabajar` |
| «si … entonces …» | → | `Si llueve, entonces me mojo` |
| «si y solo si» | ↔ | `Apruebo si y solo si estudio` |

Otras formas que también entiende:
- `Si llueve, me mojo` (coma en lugar de «entonces»).
- `No es cierto que llueve y hace frío` → `¬(p ∧ q)`; también «no es verdad que» y «no es el caso que».
- `sii` como abreviatura de «si y solo si».

### Precedencia (de menor a mayor)

`si y solo si` < `si… entonces` < `o` < `y` < `no`

Por ejemplo, «Si es de día o es de noche, entonces no importa» se lee como `(p ∨ q) → ¬r`. La salida siempre pone paréntesis explícitos cuando hay conectivos mezclados.

### Cosas a tener en cuenta

- Para que dos frases sean el **mismo átomo** deben decir lo mismo (se ignoran mayúsculas, acentos y puntuación): «Voy a trabajar» = «voy a trabajar.».
- Una proposición simple no debe contener « y » ni « o » como palabras sueltas, porque se interpretan como conectores.
- Un átomo que empieza con «no» se lee como negación («no hay luz» es `¬(hay luz)`).
- Una misma regla admite un solo «si y solo si».
- Las letras se asignan en orden: `p, q, r, s, t, u, v, w, x, y, z, a…o`; si hay más, `p1, p2…`.

---

## Método 1: tablero semántico

Se supone que **todas las reglas son verdaderas** y se desarrollan las fórmulas hacia abajo, ramificando donde hace falta.

**Qué verás**
- **3. Tablero semántico:** el árbol dibujado con Plotly.
  - Cajas azules: reglas de la base. Cajas grises: fórmulas derivadas.
  - `✓n`: fórmula ya desarrollada en el paso `n`.
  - **✕** (rojo): rama cerrada, con la contradicción que la cerró (`p y ¬p`).
  - **● abierta** (verde): rama abierta.
  - Un control deslizante permite ver el árbol **paso a paso**.
  - Un desplegable muestra la tabla de pasos (regla aplicada, tipo α/β, ramas afectadas).
- **4. Resultado:**
  - Si hay ramas abiertas: la base es **consistente** y se listan como asignaciones (`p = V, q = F, r = libre`), con una frase («Todas las reglas se cumplen cuando: no es de día; no es de noche») y una verificación de que cada asignación hace verdaderas todas las reglas. `libre` significa que el átomo puede valer V o F.
  - Si todas se cierran: la base es **inconsistente** (contradictoria).
- **Salida en texto (para copiar):** el árbol en formato `├──` / `└──` y el resultado, con botón de descarga `.txt`.

**Cierre de ramas.** Cada nodo nuevo se compara con los de su rama. En cuanto aparece una fórmula y su negación (también entre fórmulas compuestas), la rama se cierra y **ya no se dibuja nada debajo**. Si la contradicción está ya en la base (por ejemplo, «Llueve» y «No llueve»), solo se dibuja hasta ahí y se avisa.

**Estrategias**
- *Estándar:* aplica las reglas «de libro», desarrollando primero las que no ramifican y luego las que sí, en el orden de la base.
- *Eficiente:* no repite la expansión de una fórmula que la rama ya cumple y elige primero la regla que cierra una rama de inmediato. Da el mismo resultado con árboles mucho más pequeños; es la opción recomendada con muchas reglas. Si el modo estándar se pasa del límite, la aplicación cambia sola a este modo y te avisa.

**Dibujo.** En modo *Cajas* cada nodo muestra su fórmula. Con más de 300 nodos o más de 40 ramas, el modo *Automático* cambia a *Compacto*: puntos con zoom y arrastre, y la fórmula al pasar el cursor. El botón «Descargar árbol (HTML interactivo)» guarda el dibujo para abrirlo en el navegador.

---

## Método 2: encadenamiento hacia adelante

Dirigido por los datos: parte de los hechos, dispara las reglas cuyas condiciones ya se cumplen y repite hasta no deducir nada nuevo o llegar a la meta.

**Entrada**
- **Hechos:** líneas simples («Tiene pico», «No vuela»).
- **Reglas:** «Si A y B entonces C».
- **Meta (opcional):** un hecho, su negación o varios unidos con «y». Si la escribes, puedes elegir *Detenerse al alcanzar la meta*.

**Qué verás**
- **Hechos iniciales y reglas** en forma de fórmula y «en palabras».
- **Resultado:** meta demostrada / no deducible, y un aviso de **contradicción** si se deduce un hecho y su contrario.
- **Traza paso a paso:** reglas aplicables, regla disparada y hecho nuevo. Resolución de conflictos: se dispara la regla aplicable que aparece primero en la base.
- **Hechos deducidos** y de qué regla vienen.
- **Grafo de derivación** (de izquierda a derecha): azul = hecho dado, verde = hecho deducido, naranja = meta, amarillo = regla disparada. Una casilla permite mostrar solo lo necesario para la meta.
- **Cómo se llegó a la meta:** la derivación en texto, y un botón para descargar el informe `.txt`.

---

## Método 3: encadenamiento hacia atrás

Dirigido por la meta: busca un hecho o una regla que la concluya y trata de demostrar sus condiciones como submetas, de forma recursiva.

**Qué verás**
- **Resultado:** meta demostrada o no demostrable.
- **Hechos y reglas que se usaron.**
- **Árbol de búsqueda Y/O:**
  - Una meta se logra con **cualquiera** de sus reglas (O).
  - Una regla exige demostrar **todas** sus condiciones (Y).
  - Verde = demostrado ✓, rojo = no demostrable ✕, naranja = ciclo.
  - Una submeta ya demostrada antes aparece como «ya demostrado antes», y los ciclos se cortan.
- **Árbol en texto** (descargable).

La meta es obligatoria; si está vacía, la aplicación te lo recuerda.

### Cómo se convierten las reglas para el encadenamiento

| Línea escrita | Se usa como |
|---|---|
| Un hecho o su negación | Hecho (`p`, `¬p`) |
| `Si A y B entonces C` | Regla `A ∧ B → C` |
| `Si A o B entonces C` | Dos reglas: `A → C` y `B → C` |
| `Si A entonces B y C` | Dos reglas: `A → B` y `A → C` |
| `A si y solo si B` | Dos reglas: `A → B` y `B → A` |
| Una «o» suelta, o `no (…)` compuesto | **Se ignora** y se muestra en una tabla con el motivo |

`p` y `¬p` son hechos distintos. Lo que no se puede demostrar **no** se toma como falso.

---

## Importar y exportar

- **Importar:** «Importar reglas (.txt)» en la barra lateral. El archivo debe tener una regla o hecho por línea, en UTF-8 (también lee los `.txt` guardados con el Bloc de notas de Windows).
- **Exportar reglas:** botón «Exportar reglas (.txt)» debajo del cuadro de texto (si acabas de escribir, haz clic fuera del cuadro antes de exportar).
- **Informes:** cada método tiene su botón de descarga en `.txt` (tablero, encadenamiento hacia adelante y árbol de búsqueda hacia atrás).

Ejemplo de `reglas.txt`:
```
# Diagnóstico
Si hay fiebre y hay tos entonces hay gripe
Si hay gripe o hay covid entonces se recomienda reposo
Si se recomienda reposo y no hay gravedad entonces se queda en casa
Hay fiebre
Hay tos
No hay gravedad
```

---

## Límites y limitaciones

- **Crecimiento exponencial del tablero.** Con muchas reglas «o» o «si… entonces» independientes y sin hechos que las cierren, el número de ramas se dispara (por ejemplo, 25 disyunciones independientes dan 2²⁵ ramas). El tablero se detiene en **20 000 nodos**, lo avisa y **no da un resultado** (un tablero incompleto no permite concluir nada).
- **Tablas de la interfaz:** se muestran hasta 500 filas (el informe descargable incluye todo) y 1500 líneas de texto en pantalla.
- **Lenguaje natural simple:** el análisis se basa en las palabras «y», «o», «no», «si», «entonces» y «si y solo si». No interpreta frases más complejas («a menos que», «solo si», etc.).
- **Encadenamiento:** solo trabaja con hechos y reglas de la forma «condiciones → hecho». Las líneas con «o» sueltas o negaciones compuestas se ignoran (para esas, usa el tablero semántico). No hay suposición de mundo cerrado y no se preguntan hechos faltantes al usuario.
- **Contradicciones:** el encadenamiento hacia adelante se detiene al detectar un hecho y su contrario. Hacia atrás, una meta cuyo contrario es un hecho dado se considera no demostrable.

---

## Estructura del código

Todo está en `tablero_semantico.py`, organizado por secciones:

| Sección | Contenido |
|---|---|
| 1. Fórmulas | Representación en tuplas, `a_texto` (fórmula → texto con paréntesis) y `evaluar`. |
| 2. Analizador | `analizar` (español → fórmula), `TablaAtomos`, `separar_reglas`. |
| 3. Tablero semántico | Clase `Tablero`: reglas de expansión (`clasificar`), cierre de ramas, estrategias estándar/eficiente. |
| 3b. Salida en texto | Árbol `├──`/`└──` y resultado (`informe_texto`). |
| 4. Visualización | Dibujos con Plotly: cajas y modo compacto. |
| 4b. Encadenamiento | `BaseConocimiento`, `encadenar_adelante`, `encadenar_atras` y sus dibujos. |
| 5. Interfaz Streamlit | `main`, `ui_tablero`, `ui_adelante`, `ui_atras`, ejemplos, importar/exportar. |

Las fórmulas son tuplas: `('atomo', 'p')`, `('no', f)`, `('y', a, b)`, `('o', a, b)`, `('si', a, b)`, `('sii', a, b)`.

Los motores se pueden usar sin la interfaz:

```python
from tablero_semantico import TablaAtomos, analizar, Tablero, informe_texto

atomos = TablaAtomos()
formulas = [analizar(r, atomos) for r in [
    "Si es de día o es de noche, entonces no importa",
]]
print(informe_texto(atomos, Tablero(formulas)))
```

---

## Solución de problemas

| Problema | Causa y solución |
|---|---|
| `.venv\Scripts\activate` dice que la ejecución de scripts está deshabilitada | Ejecuta `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` una vez, o usa Command Prompt. |
| `pip` no conecta con `pypi.org` («Failed to resolve») | Es un problema de red/DNS. Prueba otra red, desactiva VPN/proxy o revisa el DNS. |
| Cientos de líneas `missing ScriptRunContext` | Ejecutaste el archivo como script normal (botón ▶). Usa `python -m streamlit run tablero_semantico.py`. |
| `streamlit` no se reconoce como comando | Usa `python -m streamlit run …` y verifica que el entorno esté activo. |
| `python` no se reconoce | Prueba con `py` en lugar de `python`. |
| El árbol se ve cortado o muy ancho | Ajusta *Ancho por rama* y *Alto por nivel*, usa el dibujo *Compacto* o descarga el HTML. |
| «El tablero superó los 20 000 nodos» | Hay demasiada combinatoria: usa la estrategia *Eficiente*, agrega hechos que cierren ramas o divide la base en partes. |
| Una frase aparece como dos átomos distintos | No está escrita igual (revisa palabras sobrantes o letras distintas). Acentos y mayúsculas no importan. |
| «Falta «entonces» (o una coma)» | Una línea que empieza con «Si» necesita «entonces» o una coma que separe la condición de la conclusión. |
