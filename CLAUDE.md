# bearing-gen

Generador paramétrico de modelos 3D de rodamientos industriales. Parte de un partnumber
+ su ficha técnica (cotas de catálogo) y termina en un fichero `.glb` (o en la respuesta
de un endpoint HTTP), pasando por: interpretación del partnumber, estimación de la
geometría interna que ningún catálogo publica, construcción del sólido con CadQuery, y
exportación.

## Objetivo del proyecto

Hoy solo hay un generador real: rodamientos de rodillos a rótula (`spherical roller
bearing`), doble hilera, anillos macizos, jaula tipo corona
(`bearing_gen/cad/spherical_roller.py`). El objetivo del proyecto **no es quedarse
ahí**: la idea es terminar soportando muchas formas distintas de rodamiento (rodillos
cónicos, axiales/thrust, distintos tipos de agujero, etc.). Por eso el pipeline está
deliberadamente partido en capas reutilizables (parser, estimación geométrica,
diccionario de sufijos) separadas del código de generación 3D en sí, que es lo único
realmente específico de una familia concreta.

Consecuencia práctica: un `family` o un `bore_type` que el generador actual no sepa
dibujar **no es un dato inválido** — es simplemente una forma pendiente de implementar.
No hay que tratar eso como un error de los datos de origen.

## Arquitectura del pipeline

`bearing_gen/pipeline.py: generate_assembly(raw, record)` es el punto de entrada
compartido (lo usan tanto los scripts de batch como la API):

1. **Parseo del partnumber** (`bearing_gen/parser/rules.py`) — separa fabricante,
   familia, código de serie/agujero y sufijos. El `bore_mm` se calcula por regla ISO
   (serie de 3 dígitos + código de agujero de 2 dígitos, ×5 mm salvo los 4 códigos
   especiales 00/01/02/03) y se contrasta contra el `d` real de la ficha; si no coincide
   (nomenclatura no estándar, p.ej. designaciones SKF tipo `BS2` o `45xxxx`), se descarta
   la regla sin bloquear el parseo y se usa el `d` de la ficha directamente. Cada sufijo
   se resuelve contra el diccionario compartido de sufijos (ver más abajo).
2. **`BearingSpec`** (`bearing_gen/pipeline.py: build_spec_from_record`) combina lo
   derivado del partnumber con las cotas reales de la ficha (`characteristics`),
   envolviendo cada cifra numérica en un `Value` con su `DataSource` (ver Modelo de
   datos).
3. **Estimación geométrica** (`bearing_gen/geometry/estimation.py: estimate_geometry`) —
   calcula todo lo que ningún catálogo comercial publica: diámetro de los rodillos
   (`Dw`), número de rodillos por hilera (`Z`), longitud del rodillo (`Lw`), radio de la
   pista exterior (`R_outer`), crown radius, etc. Es heurística propia, no dato de
   catálogo — cada resultado queda etiquetado con su `DataSource` para no perder nunca
   la trazabilidad de qué es exacto y qué es estimado.
4. **Construcción del sólido** (`bearing_gen/cad/spherical_roller.py:
   build_bearing_assembly`) — usa CadQuery para construir cada pieza (anillo exterior,
   anillo interior, rodillos, jaula, sello opcional) y las combina en un `cq.Assembly`.
5. **Exportación** (`bearing_gen/export/glb.py: export_glb`) — vuelca el `Assembly` a
   `.glb` binario vía `cadquery.occ_impl.exporters.assembly.exportGLTF`.

## Modelo de datos (`bearing_gen/models.py`)

- **`DataSource`** (enum): `EXACT_RULE`, `EXACT_DATASHEET`, `ESTIMATED_GEOMETRY`,
  `ESTIMATED_GEOMETRY_LOW_FIDELITY`, `ESTIMATED_LLM`. `is_exact` es `True` solo para los
  dos primeros.
- **`Value`**: `{value, source, note}` — envuelve cualquier cifra que pase por el
  pipeline junto con su procedencia, para que nunca se confunda un dato exacto de ficha
  con una estimación.
- **`ParsedPartNumber`**: resultado del parser — fabricante, familia, series/bore code,
  `bore_mm`, lista de `SuffixMeaning`, y `unresolved_suffixes` (codes que no se pudieron
  resolver contra el diccionario).
- **`SuffixMeaning`**: `{code, meaning, affects_external_dimensions,
  affects_geometry_estimation}` — el resultado ya resuelto de un sufijo (ver diccionario
  de sufijos).
- **`BearingSpec`**: combina `ParsedPartNumber` con las cotas de ficha (`d`, `D`, `B`,
  opcionalmente `d2`, `D1`, `b`, `K`, `r1_2`) y campos no numéricos (`rows`, `cage_type`,
  `sealing`, `bore_type`).
- **`GeometryEstimate`**: salida de la estimación geométrica — `dm`, `Dw`, `Z_per_row`,
  `Lw`, `R_outer`, `crown_radius`, y varios valores intermedios (`z_row`,
  `roller_pitch_radius`, `r_groove_local`, `r_rib`) que el generador CAD necesita para no
  recalcular nada por su cuenta.

## Diccionario de sufijos (`bearing_gen/data/suffix_dictionary.py`)

Sufijos SKF (`E`, `W33`, `C3`...) catalogados en
`bearing_gen/data/skf_suffix_dictionary.json`, indexados por `(code, family)` — no por
`code` a secas, porque un mismo code puede significar cosas distintas según la familia
(p.ej. `E` es un diseño de jaula en `spherical_roller_bearing`, pero "Optimized Internal
Design" en `spherical_roller_thrust_bearing`). En disco: `{code: {family: {meaning,
affects_external_dimensions, affects_geometry_estimation, needs_review,
meaning_variants}}}`.

- `resolve(code, family, meaning)` — usado por el parser en cada sufijo. Si el `(code,
  family)` no está catalogado, o tiene algún flag a `null`, o está marcado
  `needs_review`, devuelve `unresolved=True` y trata los flags como `False` (opción
  segura) sin bloquear el pipeline.
- `upsert(entries)` — usado por el endpoint `/suffixes/sync`. Un `(code, family)` nuevo
  se añade con los 2 flags a `null` (pendiente de revisión manual). Uno ya conocido nunca
  se toca en sus flags; solo registra la variante de texto vista y, si esa variante se
  parece poco (solapamiento de palabras) a la `meaning` canónica ya guardada, marca
  `needs_review=true` — para detectar cruces del scraper sin sobreescribir en silencio.

De los dos flags, **solo `affects_geometry_estimation` se usa hoy**, y solo para el code
`"E"` (`geometry/estimation.py: estimate_fill_factor`, +0.03 al fill factor si `E`
afecta). `affects_external_dimensions` se transporta pero no influye en nada todavía.

## CadQuery: qué es y cómo se usa aquí

[CadQuery](https://cadquery.readthedocs.io/) es una librería Python de modelado CAD
paramétrico construida sobre OpenCascade (OCC) — el mismo kernel geométrico que usan
FreeCAD o herramientas comerciales. En vez de dibujar a mano en una interfaz gráfica, se
describe la geometría como código: perfiles 2D (`Workplane`) que se extruden,
revolucionan o cortan entre sí para formar sólidos 3D, y esos sólidos se agrupan en un
`Assembly`.

Patrones que usa este proyecto:

- **Perfil 2D + `revolve(360)`**: la forma habitual de construir una pieza de revolución
  (anillos, sellos, rodillos). Se dibuja el contorno en el plano `XZ` (radio, altura) con
  `moveTo`/`lineTo`/`threePointArc`/`close`, y se gira 360° alrededor del eje Z. Ejemplos:
  `build_outer_ring`, `build_inner_ring`, `build_roller`, `build_seal`,
  `_cut_seal_recess`.
- **Booleanas (`.cut()`)**: para restar material — la ranura de lubricación y los 3
  agujeros radiales (`_cut_lubrication_feature`), el rebaje donde se embebe el sello
  (`_cut_seal_recess`), o las ventanas de la jaula (`build_cage`). Cada corte se hace
  pieza a pieza, no como un único `Compound`: restar un compound con piezas solapadas de
  una sola vez deja la mayoría del volumen sin quitar (bug conocido de BRepAlgoAPI con
  inputs compuestos).
- **`.fillet(radio, edges)`** a nivel de `Shape`: redondea aristas concretas (el radio
  `r1_2` de ficha en el borde del agujero/OD). Se opera sobre `Shape` en vez de
  `Workplane` porque los selectores de `Workplane` comparan por centroide, y el centroide
  de una arista circular completa es el centro del círculo, no un punto de la
  circunferencia — elegiría la arista equivocada.
- **Rotación + traslación de sólidos** (`.rotate()`, `.translate()`): para colocar cada
  rodillo en su posición angular y su inclinación real (`_place_roller`, usando álgebra
  de eje-ángulo en `_axis_angle_to_align` para alinear el eje del rodillo con la línea
  centro-esfera-a-centro-rodillo).
- **`cq.Assembly`**: agrupa las piezas ya construidas (`Workplane` o `Shape`) con nombre
  y color propio — es lo que finalmente se exporta a `.glb`. Los colores
  (`build_bearing_assembly`) están elegidos por distinguibilidad visual entre piezas, no
  por realismo de material.
- **`cq.Compound.makeCompound(...)`**: agrupa varias piezas sueltas (todos los rodillos,
  o las 2-3 piezas de la jaula) en un único objeto para añadirlas al `Assembly` de una
  vez.

## Cómo se construye el modelo 3D (`bearing_gen/cad/spherical_roller.py`)

Recibe `BearingSpec` (ficha) + `GeometryEstimate` (estimación) y construye 4-5 piezas:

1. **Anillo exterior** (`build_outer_ring`): perfil revolucionado cuyo lado exterior es
   recto (cilindro de diámetro `D`) y cuyo lado interior es un arco de radio `R_outer` —
   la pista esférica. Opcionalmente: fileteado del borde (`r1_2`), ranura + agujeros de
   lubricación (si hay `b`/`K` en ficha), rebaje para el sello (si `sealing != "none"`).
2. **Anillo interior** (`build_inner_ring`): más complejo — su perfil sigue el contorno
   real del rodillo abombado en la zona de contacto (arco calculado analíticamente, no
   aproximado con segmentos rectos, para que rodillo/pista/anillo coincidan exactamente
   en el mismo punto tangente), con un reborde central y un hombro cerca de cada borde.
   Si `bore_type` es `"tapered_N_D"`, el agujero se calcula cónico (radios distintos en
   cada cara, proporcional a `B` y a la razón de conicidad `D/N`); si es `"cylindrical"`,
   agujero recto.
3. **Rodillos** (`build_roller` + `_place_roller` + `build_rollers`): perfil abombado
   ("barrel") revolucionado, uno por posición angular en cada una de las dos hileras
   (`Z_per_row` × 2), orientado con su eje inclinado el ángulo de contacto real (no
   paralelo al eje del rodamiento) para que quede "reclinado" contra la pista esférica
   exterior.
4. **Jaula** (`build_cage`): dos coronas sólidas con ventanas en forma de cuña (una por
   hilera, apoyadas en el anillo interior con el radio de apoyo muestreado localmente en
   varios tramos de Z, porque el perfil del anillo no es cilíndrico) más un tercer anillo
   guía que rellena el hueco en `z=0` entre ambas coronas. El color depende de
   `cage_type` (`CAGE_COLORS`, gris por defecto si no se reconoce — es solo cosmético).
5. **Sello** (`build_seal`, opcional si `sealing != "none"`): dos tapas finas embebidas
   en el rebaje que cortan los anillos, de color morado fijo para distinguirlas.

Todas las constantes con sufijo `_RATIO`/`_FACTOR` al principio del fichero son
heurísticas visuales (proporciones ajustadas a ojo contra fotos reales de catálogo), no
datos de ingeniería — están comentadas caso a caso con el porqué de cada una y sus
dependencias cruzadas con `geometry/estimation.py` (varias constantes tienen que
coincidir entre ambos ficheros o la geometría deja de encajar).

## API (`bearing_gen/api/`)

FastAPI. Arranque: `uvicorn bearing_gen.api.main:app --reload`.

- **`POST /bearings/{partnumber}/cad`** — body: `BearingRecordIn` (`characteristics` +
  `partnumber_info`, mismo shape que una entrada de `bearing_specs.json`). Genera el
  ensamblaje y devuelve el `.glb` como `FileResponse` (se crea en un directorio temporal
  que se borra después de servir la respuesta, vía `BackgroundTask`). Si algún sufijo no
  se pudo resolver, añade la cabecera `X-Unresolved-Suffixes` con los codes separados por
  coma. Errores de generación → HTTP 422 con el mensaje de la excepción.
- **`POST /suffixes/sync`** — body: array de `{code, family, meaning?}`. Pensado para que
  el pipeline de scraping (proyecto `zparser-lv11`) registre aquí cada sufijo que
  encuentre. Devuelve `{added, already_known, flagged_for_review}` (labels como
  `"CODE/family"`).

Los modelos Pydantic viven en `bearing_gen/api/schemas.py` y espejan literalmente la
forma de `bearing_specs.json`.

## Ficheros de datos (`bearing_gen/data/`)

- **`bearing_specs.json`** — catálogo estático de fichas técnicas de prueba, cargado por
  `specs.py: load_datasheet`/`load_all_datasheets`. Cada entrada: `characteristics`
  (cotas, `d`/`D`/`B` obligatorias) + `partnumber_info` (`manufacturer`, `family`,
  `suffixes: [{code}]`). Los sufijos aquí solo llevan `code` — el significado y los flags
  viven en el diccionario compartido, no se duplican por producto.
- **`skf_suffix_dictionary.json`** — el diccionario de sufijos descrito arriba,
  compartido conceptualmente con el proyecto scraper (`zparser-lv11`), que lo alimenta
  vía `/suffixes/sync`.

## Scripts

- **`scripts/generate.py [partnumber]`** — genera un único `.glb` (por defecto
  `21314E`) e imprime un reporte legible (partnumber parseado, ficha, estimación
  geométrica) en consola. Salida en `output/`.
- **`scripts/generate_all.py`** — recorre todo `bearing_specs.json` y regenera todos los
  `.glb`, avisando de sufijos sin resolver.
- **`scripts/plot_profiles.py`** — reconstruye con las mismas fórmulas los perfiles
  (r, z) que usa `spherical_roller.py` y los dibuja con matplotlib, sin pasar por
  CadQuery/OCC — para inspeccionar visualmente pista exterior, surcos del anillo interior
  y rodillo abombado antes de fiarse del render del `.glb`.
- **`scripts/plot_tilt_check.py`** — auto-verificación puntual de que el eje del rodillo,
  tal y como lo coloca `_place_roller`, pasa realmente por el origen (centro de la
  esfera) tras aplicar la inclinación.

## Dependencias (`pyproject.toml`)

Python ≥3.11. `cadquery>=2.8.0`, `fastapi>=0.115.0`, `uvicorn[standard]>=0.30.0`.
