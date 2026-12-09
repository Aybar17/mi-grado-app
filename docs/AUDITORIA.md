# Auditoría técnica de Mi grado

**Fecha:** 9/12/2026 · **Versión auditada:** `29aede9` (`main` de `mi-grado-app`, 0.9.0-rc.3) · **Rama con los cambios:** `mejora/auditoria-2026-12-09`

## 1. Alcance y método

| Parte | Líneas | Revisión |
|---|---|---|
| Programa local en Python (`*.py` de la raíz) | ~4.100 | Lectura del servidor, conexiones, copias, horario y validación. Ruff con reglas de errores, pyflakes, bugbear y seguridad. |
| Panel local (`panel-template.html`, `*-ui.js`) | ~1.000 (muy densas: ~190 KB) | Revisión de todas las inserciones con `innerHTML` y de las globales compartidas. ESLint. |
| Web (`web/app/`) | ~730 | Lectura de `core.js`, `storage.js` y `sw.js`. Pruebas de casos límite con Vitest. |
| CI (`.github/workflows/`) | — | Revisión de permisos, acciones fijadas y dependencias entre trabajos. |

Severidades: **Alta**, explotable o con pérdida de datos; **Media**, fallo visible o riesgo con condiciones; **Baja**, deuda o mejora.

## 2. Resumen

El proyecto parte de una base sólida, y eso condiciona el tipo de cambios:

- El servidor escucha solo en `127.0.0.1` y comprueba `Host` (protege del DNS rebinding) y `Origin` en cada escritura.
- Cada petición tiene un límite de tamaño, y las copias ZIP limitan el número y el tamaño de los archivos.
- Las rutas se resuelven dentro de cada bóveda.
- El panel escapa todo lo que inserta con `innerHTML`.
- La web valida cada campo de un cuaderno importado.
- El `.gitignore` es una lista de publicación explícita, y las acciones de GitHub están fijadas por SHA.

Por eso **no hay una reescritura completa**: sustituir unas 5.900 líneas densas con un protocolo de guardado probado por 88 pruebas sería más arriesgado que útil. Los cambios son concretos:

- **4 fallos corregidos.** Los mensajes técnicos en inglés al importar una copia dañada en la web, una fecha imposible que rompía la validación, las respuestas inesperadas de Ollama, y los errores del servidor que se perdían sin registro.
- **1 riesgo de proceso corregido.** La web se publicaba aunque fallaran las pruebas.
- **Refactorización del servidor.** La cadena de 17 rutas `if/elif` pasa a una tabla de operaciones, y el cálculo de la huella del panel se separa en funciones con nombre.
- **Calidad.** Antes: 88 pruebas de Python y 2 scripts de Node. Ahora: 164 pruebas con pytest y 109 con Vitest, Ruff y ESLint en la CI, y Python 3.11, 3.12 y 3.13 en Windows y Ubuntu.

## 3. Arquitectura

```
Web (GitHub Pages)                         Programa local (Python, solo biblioteca estándar)
web/app/app.js ─ interfaz                  escritorio.py ─ ventana Tk ─┐
  ├─ core.js        validación v1→v5                                   ▼
  ├─ flujo-estudio.js  qué hacer hoy       puente_memoria.py ─ HTTP 127.0.0.1
  └─ storage.js     IndexedDB + historial    ├─ generar_panel.py → panel.html (+ panel-template.html, *-ui.js)
                                             ├─ persistencia_capturas.py + memoria.py → guardado protegido
        ⇅ intercambio JSON revisado          ├─ gestion.py, horario.py, referencias.py → fichas Markdown
                                             ├─ copias.py, cuaderno_web.py, intercambio_web.py
                                             └─ conexiones.py → calendario .ics, Ollama local
```

**Puntos fuertes**
- Markdown como fuente canónica.
- Guardado idempotente por identificador, con huellas, copias y recuperación de operaciones a medias.
- La aplicación no depende de paquetes de terceros en tiempo de ejecución.
- `flujo-estudio.js` se comparte entre la web y el panel.

**Puntos débiles**
- `panel-template.html` pesa 94 KB y lleva el JavaScript dentro.
- 18 nombres globales se comparten entre scripts que dependen del orden de carga (`toast`, `syncLive`, `patchHTML`…).
- Estilo muy denso, con líneas de hasta 840 caracteres, que dificulta revisar los cambios.

### Cambios en `puente_memoria.py`

| Antes | Después |
|---|---|
| `do_POST` con una lista de rutas y 17 ramas `if/elif`; el límite de tamaño, en una expresión ternaria anidada | `POST_ROUTES`: tabla `ruta → operación`. `BODY_LIMITS`: límite por ruta. Cada operación es una función de 3 a 8 líneas que se prueba por separado. |
| `state()` mezclaba en 50 líneas la huella de archivos, la regeneración y la lectura de fichas | `signature()`, `canonical_notes()` y `state()`. La lista de archivos vigilados es la constante `APP_FILES`. |
| `storage.SUBJECTS` se asignaba en dos sitios con el mismo código | `refresh_subjects()` |
| Los errores inesperados se respondían con 500 o 409 sin dejar rastro (`log_message` está silenciado) | `report_unexpected()` escribe la traza en la consola del servicio; el navegador sigue sin ver detalles internos. |

El comportamiento externo no cambia: rutas, códigos y mensajes. Las 88 pruebas anteriores pasan sin modificar ninguna aserción.

## 4. Hallazgos

### 4.1 Seguridad

| # | Severidad | Hallazgo | Estado |
|---|---|---|---|
| S1 | Media | **La web se publicaba aunque fallaran las pruebas.** `pages.yml` se lanzaba en cada push a `main`, en paralelo e independiente de `smoke.yml`. | **Corregido.** `pages.yml` se lanza con `workflow_run` cuando la CI de `main` termina en verde, y publica exactamente el commit comprobado (`head_sha`). Se mantiene la publicación manual. |
| S2 | Baja | Ni la web ni el panel tienen Content-Security-Policy. El escape es correcto en todos los `innerHTML` revisados, pero una CSP limitaría el daño de un descuido futuro. | Pendiente. En la web: `<meta http-equiv>` con `script-src 'self'`. El panel necesita antes sacar su JavaScript del HTML. |
| S3 | Baja | Las respuestas del servidor no llevaban `Referrer-Policy`. | **Corregido**: `no-referrer`. |
| S4 | Baja | Los errores 409 devuelven el mensaje de la excepción al navegador. Solo lo ve el propio usuario (servidor local), y ayuda a diagnosticar. | Aceptado. |
| S5 | — | **Comprobado sin incidencias.** Rechazo de `Host` ajenos (incluido `localhost` sin puerto), `Origin` exacto en POST (`null`, otro puerto, `https`), `Content-Type`, longitudes 0, negativas o no numéricas, límites por ruta, rutas inexistentes y `..`. | Cubierto por `tests/test_servidor_http.py`. |

### 4.2 Fallos funcionales

| # | Severidad | Hallazgo | Estado |
|---|---|---|---|
| F1 | Media | **Mensajes técnicos en inglés al recuperar una copia dañada en la web.** Un registro `null` en una lista, un id no textual en un cuaderno v1 o un JSON roto mostraban errores como «Cannot read properties of null (reading 'topics')» o «Expected property name or '}' in JSON». | **Corregido** en `core.js`: `record()` comprueba cada registro; `parse()` y `url()` traducen sus errores. Con prueba para cada caso. |
| F2 | Baja | **Fecha imposible.** `2026-13-01` en una tarea hacía que `new Date(...).toISOString()` lanzase «Invalid time value» en lugar de «Día no válido». Lo detectó una prueba nueva. | **Corregido** (`day()` comprueba primero que la fecha existe). |
| F3 | Baja | **Respuestas inesperadas de Ollama.** Un `show` que no era un objeto, un `message` de texto o un `size` textual producían `AttributeError`/`TypeError`. El usuario veía «No se ha confirmado el guardado: 'str' object has no attribute 'get'». | **Corregido** en `conexiones.py`, con 25 pruebas sin red. Comprobado que 7 de ellas fallan con el código anterior. |
| F4 | Baja | Los errores inesperados del servidor no quedaban registrados en ninguna parte. | **Corregido** (ver §3). |

### 4.3 Deuda técnica

| # | Hallazgo | Estado |
|---|---|---|
| D1 | Enrutado del servidor en una cadena `if/elif` (ver §3). | Corregido |
| D2 | 15 importaciones sin uso. | Corregido; Ruff (`E9`, `F`, `B`) lo vigila en la CI |
| D3 | Sin lint en la CI y sin marco de pruebas en JavaScript (dos scripts con `assert`). | Ruff, ESLint, pytest y Vitest; los dos scripts siguen ejecutándose dentro de Vitest |
| D4 | `validar_cuaderno.py` y `rutas.py` están duplicados, idénticos, en `skills/mi-grado-obsidian-ia/scripts/`. Un cambio en uno puede no llegar al otro. | Pendiente: generar la copia de la skill al empaquetar, o comprobar en la CI que son iguales |
| D5 | `panel-template.html`: 94 KB con el JavaScript dentro y 18 globales compartidas (declaradas ahora en `eslint.config.mjs` para que el lint las conozca). | Pendiente: extraer módulos `.js` con pruebas, como ya se hizo con `flujo-estudio.js` |
| D6 | Estilo muy compacto (varias sentencias por línea, líneas de hasta 840 caracteres). | Pendiente: aplicar un formateador de forma gradual, archivo por archivo, para no mezclar formato con cambios de lógica |
| D7 | Estado global mutable `persistencia_capturas.SUBJECTS`, asignado en cada petición. Funciona porque siempre se hace bajo `app.lock`. | Documentado en `refresh_subjects()`; pendiente pasarlo como parámetro a `CaptureStore` |
| D8 | `B904` en 10 sitios: `raise` dentro de `except` sin `from`. El mensaje al usuario es correcto, pero se pierde la causa en las trazas. | Pendiente (regla desactivada en Ruff y documentada en `pyproject.toml`) |

### 4.4 Rendimiento

| Aspecto | Observación | Recomendación |
|---|---|---|
| Sondeo del panel | El panel pide `/api/state` cada 15 s mientras está visible. En cada petición, el servidor: recorre con `rglob('*.md')` **todas las notas de todas las bóvedas**; hace `stat` y `resolve` de cada una; calcula el SHA-256 de cada ficha; lee y envía el texto completo de todas las fichas. Con una bóveda de Obsidian de miles de notas, son miles de llamadas al disco cada 15 s. | Vigilar solo las carpetas configuradas. Responder `304` con un `ETag` igual a la huella cuando nada cambia. Enviar el texto de las fichas solo cuando cambie su SHA. |
| Regeneración | `build()` solo se ejecuta si cambia la huella. | Correcto. |
| Web | `GradeBook.validate` recorre el cuaderno completo (hasta 4 MB) en cada guardado. | Correcto para el tamaño máximo. |
| Service Worker | Sirve primero la caché; el nombre de la caché cambia con el contenido al empaquetar (`empaquetar_web.py`). | Correcto. |

### 4.5 Escalabilidad

Mi grado es de un solo usuario y local por diseño:

- **Programa:** `ThreadingHTTPServer` con un `RLock` que serializa las operaciones. Es suficiente para una persona con varias pestañas. El límite real está en el tamaño de las bóvedas (ver §4.4).
- **Web:** el cuaderno es un registro de hasta 4 MB en IndexedDB. **El almacén `history` crece sin límite**: guarda una copia completa antes de cada restauración o migración, y `storage.js` nunca borra ninguna. Conviene conservar, por ejemplo, las 10 últimas y avisar del espacio con `navigator.storage.estimate()`.
- **Sincronización entre dispositivos:** no existe y está fuera del alcance declarado. El intercambio manual revisado es coherente con ese límite.

## 5. Cómo se ha comprobado

| Comprobación | Resultado |
|---|---|
| `ruff check .` (`E9`, `F`, `B`) | Sin errores |
| `npx eslint .` (recomendadas, globales declaradas) | Sin errores |
| `python -m pytest --cov` (Python 3.12, Windows) | **164 pruebas** en verde: 88 anteriores y 76 nuevas. Cobertura total del 85 %: `puente_memoria.py` 84 %, `conexiones.py` 82 %, `horario.py` 93 %. |
| `npx vitest run --coverage` (Node 24) | **109 pruebas** en verde, incluidas las dos baterías `.cjs` anteriores. Cobertura: `flujo-estudio.js` 100 % de líneas; `core.js` 66 %. `storage.js` está probado con `fake-indexeddb`, pero no se mide porque se carga como script clásico. |
| Pruebas nuevas contra el código anterior | Las de Ollama: 7 fallan con el `conexiones.py` original. Las de `core.js` destaparon F2. |
| `generar_panel.py --demo` | Correcto |
| YAML de `ci.yml` y `pages.yml` | Válido (js-yaml). **La CI no se ha ejecutado todavía en GitHub.** |

**Sin comprobar:**
- Python 3.11 y 3.13. Solo se ha ejecutado 3.12 en local; la CI los cubrirá.
- Ollama real: solo con respuestas simuladas.
- La publicación encadenada de `pages.yml`: solo se verá tras fusionar en `main`.
- El paquete de Windows (`empaquetar_windows.py`).

## 6. Siguientes pasos, por prioridad

1. Fusionar tras ver la CI en verde y comprobar que `pages.yml` publica después de la CI.
2. Rendimiento del sondeo (§4.4): `ETag`/`304` y recorrer solo las carpetas configuradas.
3. Limitar el historial de IndexedDB en la web (§4.5).
4. D4: una sola copia de `validar_cuaderno.py` y `rutas.py`.
5. S2 y D5: sacar el JavaScript de `panel-template.html` a módulos y añadir CSP a la web y al panel.
