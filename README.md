# proyecto-backend-unidad3

Examen práctico de la Unidad III: auditoría y corrección de un dashboard financiero
(FastAPI + Strawberry GraphQL + dashboard en JavaScript).

> Este README se completa por etapas. Las secciones de ejecución, decisiones por TODO,
> resultados, decisión arquitectónica y uso de IA se agregan al terminar cada TODO.

---

## TODO 0 — Diagnóstico inicial

Registrado **antes de modificar el código**. El proyecto se copió sin cambios desde el
proyecto base.

### Estado inicial de las pruebas

```
pytest
8 failed, 4 passed, 3 skipped
```

| Resultado | Pruebas |
|---|---|
| Pasan (4) | `test_health_endpoint`, `test_query_requires_a_valid_token`, `test_consulta_cannot_create_transactions`, `test_company_owner_can_read_its_account` |
| Fallan (8) | `test_foreign_account_is_not_visible`, `test_inactive_account_is_not_available`, `test_series_preserves_financial_invariants`, `test_partial_period_uses_prior_active_transactions`, `test_cash_account_can_close_negative`, `test_savings_account_returns_zero_days`, `test_repeating_the_same_key_returns_the_same_transaction`, `test_reusing_a_key_with_different_data_is_rejected` |
| Omitidas (3) | Las tres de `tests/test_student.py` (TODO 5) |

Además de pytest, reproduje los síntomas enviando consultas GraphQL con `TestClient`
y la sesión `admin-empresa-a` (mismos datos de `app/store.py`).

### Síntoma 1 — El saldo y los días de la serie son incorrectos

**Reproducción.** Banco, del 2026-11-01 al 2026-11-07:

| Dato | Obtenido | Esperado |
|---|---|---|
| `openingBalance` | 1000.00 | 1200.00 |
| `closingBalance` | 11249.00 | 1450.00 |
| Puntos en la serie | 4 (01, 02, 03, 04) | 7 (del 01 al 07) |
| Ingreso del día 03 | 9999.00 | 0.00 |

- Banco del 04 al 05: `openingBalance` = 1000.00 (esperado 1400.00) y solo aparece el día 04.
- Ahorro del 01 al 07: `points` llega vacío (esperado: 7 días en 0.00).

**Hipótesis.** En `build_financial_series` (`app/services.py`) hay tres errores:

1. El saldo inicial es solo el saldo base de la cuenta. Ignora los movimientos activos
   anteriores a `fromDate` (los 200.00 del 31 de octubre; y en el período del 04, también
   los de los días 01 y 02).
2. No filtra `is_active`, por eso entra el movimiento inactivo de 9,999.00.
3. Solo recorre las fechas que tienen movimientos (`sorted(by_day)`), así que los días sin
   movimientos desaparecen de la serie.

**Evidencia.** Los 1200 esperados son 1000 + 200 del movimiento anterior. La diferencia de
cierre (11249 − 1450 = 9799) es 9999 del inactivo − 200 del anterior. Los días que faltan
son exactamente los que no tienen movimientos.

### Síntoma 2 — Una sesión puede consultar una cuenta de otra empresa

**Reproducción.**

- `admin-empresa-a` consulta `account-b-private` y recibe su nombre (`Cuenta privada B`),
  saldo inicial 5000.00 y cierre 7500.00.
- `admin-empresa-a` consulta `account-a-closed` (inactiva) y recibe `Cuenta cerrada`
  con 300.00.
- `admin-empresa-a` **crea** un movimiento en `account-b-private` y la mutación responde
  con éxito (`tx-100`). El problema afecta también a las escrituras.

**Hipótesis.** `get_account_for_session` (`app/services.py`) solo comprueba el permiso
`accounts.read` y que la cuenta exista. No compara `account.company_id` con
`session.company_id` ni revisa `account.is_active`. Como la consulta y la mutación usan
la misma función, las dos quedan expuestas.

**Evidencia.** Las respuestas anteriores y las pruebas
`test_foreign_account_is_not_visible` y `test_inactive_account_is_not_available`, que
fallan porque `data` no es `None`.

### Síntoma 3 — Repetir una operación con la misma llave crea dos movimientos

**Reproducción.** Envié dos veces la misma mutación (Banco, 2026-11-07, INCOME, 10.00,
llave `repro-key`):

- primer envío → `tx-100`;
- segundo envío → `tx-101`;
- filas en el almacén con esa llave: **2**.

Con la misma llave y otro importe (25.00 y luego 26.00), el segundo envío también se
acepta en lugar de rechazarse.

**Hipótesis.** `Store.create_transaction` (`app/store.py`) recibe `idempotency_key`
pero nunca la consulta: siempre genera un identificador nuevo e inserta la fila.

**Evidencia.** Identificadores distintos para la misma llave, el conteo de filas y las
pruebas `test_repeating_the_same_key_returns_the_same_transaction` y
`test_reusing_a_key_with_different_data_is_rejected`.

### Síntoma 4 — Una petición lenta reemplaza el resultado de una más reciente

**Reproducción en el navegador** (`uvicorn app.main:app --reload`, sesión de Ana):

1. Período del 01 al 07 de noviembre, retraso de 1.2 s, **Actualizar**.
2. Antes de que termine, cambiar el período al 04–07 con **Sin retraso** y pulsar **Actualizar**.
3. Resultado: la gráfica muestra el período 04–07 y, al llegar la respuesta lenta,
   vuelve al 01–07 aunque esa ya no es la última petición.

**Hipótesis.** En `loadSeries` (`dashboard/app.js`) cada respuesta se pinta en cuanto
llega con `renderSeries(...)`. No se cancela la petición anterior ni se comprueba que la
respuesta corresponda a la petición más reciente. Por eso gana la que llega al final, no
la que se pidió al final.

**Evidencia.** La lectura del código (no hay `AbortController` ni identificador de
petición) y la observación en el navegador. Este TODO no tiene prueba automatizada.

### Orden de trabajo

1. **TODO 1 — Aislamiento entre empresas.** Es un problema de seguridad: expone datos de
   otra empresa y permite escribir en ellos. Además, la serie (TODO 2) depende de obtener
   primero una cuenta válida.
2. **TODO 2 — Serie financiera.** Tiene el mayor peso en la evaluación y cuatro pruebas
   visibles que la cubren.
3. **TODO 3 — Idempotencia.** Está aislado en `Store.create_transaction` y tiene dos
   pruebas visibles.
4. **TODO 4 — Respuestas fuera de orden.** Solo afecta al cliente y se verifica en el
   navegador.
5. **TODO 5 — Pruebas propias**, cuando el comportamiento ya esté corregido.
6. **TODO 6 — README completo** y decisión arquitectónica.

---

## Diagnóstico y decisiones

### TODO 1 — Aislamiento entre empresas

**Síntoma y causa.** `admin-empresa-a` podía consultar la cuenta privada de la Empresa B
(nombre, saldo y movimientos), consultar la cuenta cerrada e incluso crear movimientos en
la cuenta de B. La causa estaba en `get_account_for_session` (`app/services.py`): solo
comprobaba el permiso `accounts.read` y que la cuenta existiera. No comparaba la empresa
de la cuenta con la de la sesión ni revisaba si la cuenta estaba activa.

**Solución.** En `get_account_for_session`, después de `require_permission(session,
"accounts.read")`, se rechaza con el mismo `ValidationError("Cuenta no disponible")`
cuando ocurre cualquiera de estos casos:

- la cuenta no existe;
- `account.is_active` es `False`;
- `account.company_id` es distinto de `session.company_id`.

La empresa siempre se toma de la sesión, nunca de un dato enviado por el cliente. La
consulta `accountFinancialSeries` y la mutación `createTransaction` usan esta misma
función, así que la regla protege lecturas y escrituras desde un solo lugar.

**Alternativas descartadas.**

- *Mensajes distintos por caso* (por ejemplo, "La cuenta pertenece a otra empresa"):
  revelarían que la cuenta existe y permitirían adivinar identificadores válidos de
  otras empresas. Con un solo mensaje, una cuenta ajena es indistinguible de una que no
  existe.
- *Filtrar por empresa dentro de cada resolver de `schema.py`*: duplicaría la regla y
  sería fácil olvidarla en una operación nueva. Centralizarla en el servicio garantiza
  que todas las operaciones la apliquen.
- *Revisar la empresa antes del permiso*: con el orden elegido, una sesión sin
  `accounts.read` recibe `Permiso insuficiente` sin que se consulte la cuenta, así que
  ni siquiera puede usar las respuestas para probar qué cuentas existen.

**Evidencia.**

- `test_foreign_account_is_not_visible` y `test_inactive_account_is_not_available`
  ahora pasan. pytest pasó de `8 failed, 4 passed` a `6 failed, 6 passed`; las 6 que
  fallan corresponden a los TODO 2 y 3.
- Casos mínimos del examen comprobados con peticiones GraphQL:

| Caso | Resultado |
|---|---|
| Empresa A consulta `account-a-bank` | Responde con los datos |
| Empresa B consulta `account-b-private` | Responde con los datos |
| Empresa A consulta `account-b-private` | `Cuenta no disponible`, `data: null` |
| Empresa A crea un movimiento en `account-b-private` | `Cuenta no disponible`, no se crea ninguna fila |
| Empresa A consulta `account-a-closed` | `Cuenta no disponible` |
| Empresa A consulta una cuenta inexistente | `Cuenta no disponible` |
| `sin-lectura-empresa-a` consulta `account-a-bank` | `Permiso insuficiente` |
| Sin token o con un token inválido | `No autorizado` |

### TODO 2 — Serie financiera correcta

**Síntoma y causa.** Banco del 1 al 7 de noviembre devolvía saldo inicial 1000.00,
cierre 11249.00 y solo 4 días. En `build_financial_series` (`app/services.py`) había
tres defectos:

1. El saldo inicial era solo el saldo base: los movimientos activos anteriores a
   `fromDate` se descartaban en lugar de sumarse al saldo inicial.
2. No se revisaba `is_active`, así que el movimiento inactivo de 9,999.00 entraba en
   el cálculo.
3. La serie recorría `sorted(by_day)`, es decir, solo los días que tenían movimientos.

**Solución.** Un solo recorrido de los movimientos de la cuenta, que clasifica cada uno
según su fecha:

- **inactivo:** se ignora;
- **anterior a `fromDate`:** se suma (ingreso) o se resta (egreso) al saldo inicial;
- **entre `fromDate` y `toDate`, incluidos:** se acumula en el ingreso o egreso de su día;
- **posterior a `toDate`:** no participa.

Después se recorre cada día desde `fromDate` hasta `toDate`, sumando
`timedelta(days=1)`. Un día sin movimientos tiene ingresos y egresos en `Decimal("0.00")`.
En cada día, `net = ingresos − egresos` y el saldo acumula ese `net`. El cierre es el
saldo del último día, así que siempre coincide con el último punto. Todo se calcula con
`Decimal` a partir de los datos, sin importes escritos en el código.

**Alternativas descartadas.**

- *Agregar los días faltantes al final y ordenar*: funciona, pero obliga a recalcular el
  saldo después. Recorrer el calendario día por día genera cada fecha una sola vez y en
  orden, y el saldo se acumula en el mismo recorrido.
- *Recorrer los días con `by_day[fecha]`*: como `by_day` es un `defaultdict`, leer un día
  vacío lo insertaría en el diccionario. Se usa `by_day.get(fecha)` para que la lectura
  no modifique los datos.
- *Convertir a `float`*: introduce errores de redondeo (por ejemplo, `0.1 + 0.2` da
  `0.30000000000000004`), inaceptables en importes. Todo se queda en `Decimal`.

**Evidencia.**

- Las cuatro pruebas visibles de la serie pasan (`test_series_preserves_financial_invariants`,
  `test_partial_period_uses_prior_active_transactions`,
  `test_cash_account_can_close_negative`, `test_savings_account_returns_zero_days`).
  pytest pasó de `6 failed, 6 passed` a `2 failed, 10 passed`; las 2 que fallan son del
  TODO 3.
- Banco del 1 al 7 de noviembre: saldo inicial **1200.00** (1000 base + 200 del 31 de
  octubre), saldo final **1450.00**, 7 días.
- Para no depender solo de los datos visibles, comprobé las invariantes con datos
  adicionales agregados al almacén en memoria:
  - un período de un solo día (`fromDate == toDate`);
  - un período que termina antes de un movimiento (Banco del 1 al 3: cierre 1400.00,
    sin los 50 del día 4);
  - un período que cruza de mes y de año (30 de diciembre al 3 de enero), con dos
    movimientos el mismo día, un movimiento inactivo y uno posterior a `toDate`.

  En todos los casos cada día aparece una vez, `net = ingresos − egresos`, cada saldo
  acumula su `net`, el último punto coincide con el cierre y todos los valores son
  `Decimal`.

### TODO 3 — Idempotencia

**Síntoma y causa.** Enviar dos veces la misma mutación con la misma llave creaba dos
movimientos (`tx-100` y `tx-101`). Reutilizar la llave con otro importe también se
aceptaba. `Store.create_transaction` (`app/store.py`) recibía `idempotency_key` pero
nunca la consultaba: siempre generaba un identificador nuevo e insertaba la fila.

**Solución.** Dentro del mismo bloque `with self._lock`:

1. Se busca una transacción existente con la misma llave **en la misma empresa**.
2. Si no existe, se crea normalmente.
3. Si existe y coinciden cuenta, fecha, tipo e importe, se devuelve esa misma
   transacción (mismo `id`) sin insertar otra fila.
4. Si existe y cualquiera de esos datos es distinto, se lanza
   `ValidationError("La llave de idempotencia ya se utilizó con otros datos")`,
   importada desde `app.errors` para que GraphQL muestre el mensaje.

Los datos se comparan ya normalizados: el servicio convierte el tipo a mayúsculas, el
importe a `Decimal` y quita espacios de la llave antes de llegar al almacén. Como se
comparan `Decimal`, `"25"`, `"25.0"` y `"25.00"` son el mismo importe.

**Alcance de la llave: única por empresa.** La llave se identifica con el par
(empresa de la cuenta, llave). Si fuera única en todo el almacén, la Empresa B recibiría
"otros datos" al usar por casualidad una llave de la Empresa A: eso le revelaría que la
llave existe en otra empresa y le impediría usarla. Con el alcance por empresa, cada
empresa tiene su propio espacio de llaves y el aislamiento del TODO 1 se mantiene.

**Alternativas descartadas.**

- *Buscar la llave antes de tomar el lock y luego insertar*: dos peticiones simultáneas
  podrían pasar ambas la búsqueda antes de que cualquiera inserte, y se crearían dos
  filas. La comprobación y la inserción deben estar en la misma sección crítica.
- *Comparar el importe como texto*: `"25"` y `"25.00"` se tomarían como operaciones
  distintas y un reintento legítimo se rechazaría.
- *Lanzar `ValueError`*: GraphQL lo reemplaza por "No fue posible completar la
  operación" y el cliente no sabría la causa.
- *Llave única global*: descartada por lo explicado arriba.

**Evidencia.**

- `test_repeating_the_same_key_returns_the_same_transaction` y
  `test_reusing_a_key_with_different_data_is_rejected` pasan. pytest pasó de
  `2 failed, 10 passed` a `12 passed, 3 skipped`.
- Comprobaciones adicionales con peticiones GraphQL:

| Caso | Resultado |
|---|---|
| Primer envío con la llave `k1` | Crea `tx-100` |
| Repetir `k1` con los mismos datos | Devuelve `tx-100`, sigue habiendo 1 fila |
| Repetir `k1` con importe `"25"` en vez de `"25.00"` | Devuelve `tx-100` |
| Repetir `k1` con tipo `income` en minúsculas o la llave con espacios | Devuelve `tx-100` |
| `k1` con otro importe, otra fecha, otro tipo u otra cuenta | `...ya se utilizó con otros datos`, sigue habiendo 1 fila |
| Mismos datos con otra llave (`k2`) | Crea `tx-101` (movimiento legítimo distinto) |
| Empresa B usa la llave `k1` en su propia cuenta | Crea `tx-102`; al repetirla devuelve `tx-102` |

- **Concurrencia:** 50 hilos llamando al mismo tiempo a `create_transaction` con la
  misma llave obtuvieron todos el mismo `id` y en el almacén quedó una sola fila.
- En el dashboard, **Ejecutar doble envío** ahora muestra `"sameId": true` (por
  ejemplo, `firstId: tx-101`, `secondId: tx-101`).

### TODO 4 — Respuestas fuera de orden

**Síntoma y causa.** Con la sesión de Ana: período 01–07 con 1.2 s de retraso,
**Actualizar**, e inmediatamente período 04–07 sin retraso, **Actualizar**. Medido en el
navegador antes de corregir:

| Momento | Período mostrado | Saldo inicial |
|---|---|---|
| 0.5 s | 04–07 (correcto) | $1,400.00 |
| 2.0 s | **01–07** (obsoleto) | $1,200.00 |

En `loadSeries` (`dashboard/app.js`) cada respuesta se pintaba en cuanto llegaba. No se
cancelaba la petición anterior ni se comprobaba que la respuesta fuera la de la petición
más reciente, así que ganaba la que llegaba al final, no la que se pidió al final.

**Solución: `AbortController` + número de secuencia.**

- Cada llamada a `loadSeries` incrementa `seriesRequestId` y guarda ese valor en una
  variable local `requestId`.
- Antes de lanzar la petición nueva se llama a `abort()` sobre el `AbortController` de la
  anterior, y la nueva petición recibe su propio `signal`.
- Al llegar una respuesta, solo se pinta si `requestId === seriesRequestId`. En otro
  caso se descarta sin tocar la pantalla.
- En el `catch`, un `AbortError` o un error de una petición obsoleta se ignoran: no se
  muestra como error ni se llama a `clearDashboard()`, que borraría el resultado nuevo.
- `loadAccounts` (al cambiar de sesión) también invalida la serie pendiente, para que una
  respuesta lenta de la sesión anterior no se pinte sobre la nueva.
- Se conserva el argumento `delayMs`.

**¿Qué pasa con la petición anterior?** El navegador la cancela: `fetch` termina con
`AbortError` y en la pestaña Network aparece como cancelada. El servidor puede terminar
de procesarla de todos modos (es una consulta de solo lectura, así que no tiene efectos),
pero su respuesta ya no llega al código. Si por alguna razón una respuesta vieja
alcanzara a resolverse antes de la cancelación, el número de secuencia impide que se
pinte. Por eso se usan las dos técnicas juntas.

**Alternativas descartadas.**

- *Solo número de secuencia*: corrige lo que se pinta, pero la petición vieja sigue
  ocupando la red y su error podía limpiar el dashboard si no se filtra.
- *Solo `AbortController`*: en la práctica basta, pero la secuencia es una garantía
  explícita y fácil de razonar: "solo pinta la última petición".
- *Deshabilitar el botón **Actualizar** mientras hay una petición*: evita el caso, pero
  obliga al usuario a esperar la consulta lenta aunque ya no le interese.
- *Comparar las fechas de la respuesta con las del formulario*: falla si el usuario pide
  dos veces el mismo período con distinta cuenta o sesión.

**Evidencia (sin prueba automatizada; verificado en el navegador).**

| Escenario | Resultado después de corregir |
|---|---|
| Caso del examen: lenta 01–07 y luego rápida 04–07 | A los 0.5 s y a los 2.0 s se mantiene 04–07 ($1,400.00) |
| Rápida 04–07 y luego lenta 02–07 (la última es la lenta) | Se muestra 02–07 cuando llega la lenta, porque es la más reciente |
| Serie lenta de Ana en curso y cambio a la sesión de Samuel | Se queda en `Permiso insuficiente` sin datos de Ana |
| Botón **Ejecutar doble envío** | `sameId: true` y la serie se recarga |
| Consola del navegador | Sin errores |

Nota: si el navegador tenía abierta la versión anterior, hay que recargar sin caché
(<kbd>Ctrl</kbd>+<kbd>F5</kbd>) para que cargue el `app.js` corregido.

### TODO 5 — Pruebas propias

Se reemplazaron los tres casos omitidos de `tests/test_student.py` por pruebas
ejecutables. Cada una revisa una condición que las pruebas visibles no cubren y crea sus
propios datos con la mutación, en lugar de depender solo de los datos semilla.

| Prueba | Tipo | Condición adicional que comprueba |
|---|---|---|
| `test_single_day_period_counts_movement_on_from_date_and_ignores_later_ones` | Financiera | Período de un solo día (`fromDate == toDate`). Un egreso de 1500.00 creado en ese día pertenece al día; un ingreso posterior a `toDate` no participa. El saldo inicial (1450.00) incluye los activos anteriores y el cierre queda en números rojos (−50.00). |
| `test_company_a_cannot_create_movements_in_company_b_account` | Seguridad | Una **mutación** de la Empresa A hacia `account-b-private` (las visibles solo cubren la consulta) recibe `Cuenta no disponible` sin revelar nombre, empresa ni saldos, no agrega filas y el saldo de la Empresa B sigue en 7500.00. |
| `test_idempotency_normalizes_amount_and_scopes_keys_per_company` | Idempotencia | `"25"` y `"25.00"` con la misma llave devuelven el mismo `id`; los mismos datos con otra llave crean otro movimiento; la Empresa B puede usar la misma llave en su propia cuenta (alcance por empresa). |

**Evidencia.** `pytest` → `15 passed`, sin pruebas omitidas. Además, ejecuté
`tests/test_student.py` contra el código **original** del proyecto base y las tres
pruebas fallan. Eso confirma que detectan los defectos y no pasan por casualidad.
