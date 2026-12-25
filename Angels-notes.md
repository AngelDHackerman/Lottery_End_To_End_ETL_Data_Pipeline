# Notas De Angel
> Estas son mis notas personales, es una verificacion como Qa haciendo algo como una "Ingenieria Inversa" del proyecto, a este punto la fase de "Data Engineering" fue concluida de forma exitosa, ahora toca revalidar todo lo que se ha trabajado y verificar si mis decisiones tecnicas son justificables o necesitan una mejora o un mejor juicio con el objetivo de "Defender mi Tesis" asi como no solo confiar en lo que me ha sugerido una AI.

## Parada 1 — Las fuentes (2026-11-25)

### 1. ¿Qué pasa si mañana el sitio cambia su HTML? ¿Quién se entera primero y cómo?

**Respuesta corta:** "Me entero yo, por correo o por un issue de GitHub, y casi siempre antes de que haya datos malos. Un cambio de HTML no puede entrar en silencio: o falla la extracción, o la fila va a cuarentena, o el gate de calidad bloquea el oro. En los tres casos el oro de la semana anterior sigue publicado."

### 2. ¿Es legal y ético scrapear estos sitios? ¿Qué hiciste para ser un buen visitante?

**Respuesta corta:** "No tengo una conclusión legal, porque no soy abogado, y lo digo así. Lo que sí controlo es el comportamiento: datos públicos, volumen mínimo, me identifico, no pido dos veces lo mismo y no bajo datos personales aunque estén publicados."

### 3. ¿Por qué Uruguay no necesita proxy y Guatemala sí?

**Respuesta corta:** "Porque el sitio de Guatemala está detrás de Cloudflare y solo acepta IPs residenciales guatemaltecas, y una Lambda en us-east-1 sale con IP de datacenter de EE. UU. El sitio de Uruguay no tiene ese bloqueo: le responde directo a AWS."

### 4. ¿Cómo sabes que no te falta ningún sorteo?

**Respuesta corta:** "En Uruguay lo sé porque mantengo un calendario de lo que debería existir y una alarma por cada hueco sin explicar. En Guatemala solo lo puedo comprobar desde 2024: Santa Lucía publica cada año una imagen con el calendario de sorteos (fecha, tipo y número), y tengo las de 2024, 2025 y 2026 en `images/`. Para los años anteriores no hay forma de saberlo: la lotería no guarda sus sorteos viejos en internet, y la única fuente sería el periódico que publica la lista, a Q47 (unos 8 dólares) por página en PDF. Así que el historial empieza donde empieza, y lo que sí controlo es no perder sorteos de aquí en adelante: alarmas si la corrida falla, un dead-man de 7 días y recuperación manual por el id del sitio."

**Nota (2026-11-25):** el Internet Archive (Wayback Machine) tampoco sirve. loteria.org.gt bloquea todas las IPs que no son de Guatemala, así que sus rastreadores nunca pudieron guardar esas páginas. Lo intenté yo mismo. Por eso es probable que mi dataset sea hoy la copia más vieja que existe de los resultados completos de esta lotería.

**Verificación (2026-12-09): calendarios oficiales 2024–2026 contra plata.** Pasé las tres imágenes de `images/listado_sorteos_202{4,5,6}.jpg` a una lista (151 sorteos: 118 ordinarios, 3031–3148, y 33 extraordinarios, 385–417, sin huecos en la numeración) y la comparé con `silver_sorteos_sorteos` (`year IN ('2024','2025','2026')`, 128 filas, 35 KB escaneados en `lottery-wg`).

| Resultado | Cuántos | Cuáles |
| --- | --- | --- |
| En el calendario y en plata, con la misma fecha | 128 | Todo desde el Ordinario 3046 (2024-06-01) y el Extraordinario 390 (2024-06-08) hasta el Ordinario 3145 (2026-12-05) |
| En el calendario y no en plata, ya jugados | 20 | Enero a mayo de 2024: Ordinarios 3031–3045 y Extraordinarios 385–389 |
| Todavía no jugados | 3 | Ordinarios 3146 (12-12), 3147 (12-19) y 3148 (12-30) |
| Con otra fecha que la del calendario | 0 | |
| En plata y no en el calendario | 0 | |
| Duplicados en plata | 0 | |

- **Los 20 de enero a mayo de 2024 nunca se bajaron.** `raw/year=2024/` tiene los mismos 30 sorteos que plata, así que no se perdieron en el transform ni están en cuarentena. El lago empieza en junio de 2024, que ya era lo que decía el EDA, pero ahora está comprobado contra la lista oficial. Hoy ya no están en el sitio (guarda unos 6 meses), así que la única forma de tenerlos sería el periódico.
- **Desde junio de 2024 no falta ningún sorteo y todas las fechas coinciden.** Es la respuesta a la pregunta 4 con números: 128 de 128.
- Lo que muestra el calendario: los ordinarios van en sábado, menos el 3148, que es un **miércoles** (30/12/2026). Los extraordinarios de enero y julio van en domingo. En 2025 no hubo sorteo el 19 de abril (Semana Santa).
- **Ojo con el 3148:** se juega el miércoles 30 y la corrida es el jueves 31 a las 12:00 de Guatemala. Si el sitio todavía no lo publicó, entra el jueves 7 de enero. No se pierde, porque el sitio lo guarda meses, pero ese día la corrida puede traer 0 sorteos nuevos sin que sea un error.

**Respuesta corta, versión con evidencia:** "Desde junio de 2024, 128 de 128: crucé cada sorteo de plata contra los calendarios oficiales que publica la lotería y no falta ninguno ni hay fechas distintas. Los cinco meses anteriores no los tengo porque el proyecto empezó después y el sitio ya los había borrado."

## Parada 2 — Los scrapers y la extracción (2026-11-25)

### ¿Qué haría falta para agregar un tercer país?

**Respuesta corta:** "Un paquete nuevo con lo que es propio del sitio, y un stack de Terraform propio. Todo lo que no depende del país ya está en `core/`. Lo caro no es el código: es investigar cómo publica el sitio."

- **Ya se reutiliza (`src/sorteos/core/`):** el cliente cortés, el manifiesto (SQLite local y DynamoDB), el bronce, los esquemas de plata con `country` + `operator` + `game` (D1) y `currency` (D6), el detector de huecos, el oro atómico, los montos, las métricas EMF y la reconciliación.
- **Lo nuevo (`src/sorteos/<iso>/`, con `uy/` de plantilla):** primero la investigación (robots.txt, términos, qué devuelve una fecha sin sorteo, calendario, datos personales); después `privacy.py` (blocklist obligatoria, aunque sea vacía), `sources.py` + `site.yaml` + `games/*.yaml`, `classify.py` (lo más propio de cada sitio), parsers, suites de GX, `calendar_events` y `dq_flags`.
- **Infraestructura (patrón UY-041):** stack `terraform/<iso>/` con su propia key de estado, prefijo `<iso>/` en el mismo bucket, `lottery_<iso>_db` + workgroup, tabla de manifiesto, Scheduler con la zona horaria del país y alarmas al mismo SNS.
- **Lo que reconozco:** las Lambdas viven en `uy/`, así que un país nuevo las copiaría; antes habría que subir lo común a `core/`. Y Guatemala no usa este marco (sigue en `src/loteria/`), así que en rigor sería el segundo país sobre `sorteos/`, no el tercero.

### ¿Por qué un manifiesto en DynamoDB y no "listar S3 y ver qué falta"?

**Respuesta corta:** "Porque S3 solo dice qué archivo existe, no qué pregunté ni qué me respondieron. Un día sin sorteo no deja nada en S3, y si mirara solo S3 lo volvería a pedir cada noche para siempre. El manifiesto recuerda la respuesta, no solo el archivo."

### ¿Qué pasa si la Lambda muere a mitad de la corrida?

**Respuesta corta:** "Nada se pierde y nada queda a medias publicado. Cada paso escribe de forma que repetirlo da el mismo resultado, lo que quedó pendiente se anota antes de hacerlo, y el oro solo cambia cuando todo está listo. La ejecución falla, suena la alarma, y la corrida siguiente termina el trabajo sola."

### ¿Por qué tu scraper de Guatemala reintenta a los 5, 15 y 35 minutos y no al segundo?

**Respuesta corta:** "Porque lo que falla no es mi código ni la red: es una rotación del proxy contra Cloudflare. Una rotación un minuto después cae en el mismo grupo de IPs y falla igual. Con minutos le doy tiempo a que cambie el grupo. Como la corrida es semanal y no hay nada esperando el dato, esperar 35 minutos no cuesta nada."

### ¿Cómo demuestras que el token del proxy no aparece en ningún log?

**Respuesta corta:** "Con tres cosas: el código lo enmascara antes de que salga, hay tests que fallan si deja de hacerlo, y busqué el token en los logs reales sin encontrarlo. Los tests prueban el futuro; la búsqueda prueba el pasado."

### Rotación del token de scrape.do (2026-11-26)

**Respuesta corta:** "Roto el token del proxy justo después de la corrida semanal, cuando más lejos estoy del próximo uso. Cambio solo esa llave del secreto, compruebo sin mostrar el valor que AWS tiene el nuevo, actualizo GitHub, corro el canario a mano y confirmo que el viejo quedó inactivo. Si algo sale mal, la versión anterior sigue guardada en Secrets Manager."

- **Cuándo:** el jueves, después de la corrida de las 18:00 UTC (salió verde a las 18:10). El próximo uso era el canario del miércoles siguiente, así que tenía casi una semana de margen.
- **Cómo, sin que el token se vea:** el token vivió en un archivo temporal fuera del repo. El JSON nuevo se armó con `jq --rawfile` y se revisó comparando solo nombres de llaves y largos. Después, `put-secret-value` y una comparación final que solo imprime ✓. La versión vieja quedó como `AWSPREVIOUS`.
- **Evidencia:** canario manual en verde (15 tests pasaron, 20 créditos); el token nuevo está activo y el viejo da `IsActive: false` con 0 créditos.
- **Falta:** ver la corrida del jueves 2026-12-03, la primera en que la Lambda usa el token nuevo.
- **Lo que aprendí:** un script sin shebang lo ejecuta `dash`, que no entiende `<<<`; y scrape.do no responde 401 con un token viejo, responde 200 con `IsActive: false`.

**Idea (2026-11-25):** Santa Lucía no tiene manifiesto. Usar los calendarios oficiales (`images/listado_sorteos_*.jpg`) como la lista de lo que debería existir, igual que Uruguay usa su calendario, sería una buena práctica que hoy no está implementada.

## Parada 3 — El data lake en S3 (2026-11-27)

### ¿Por qué un bucket con prefijos y no un bucket por capa?

**Respuesta corta:** "Porque con un solo dueño y este volumen, un bucket me da una sola política de protección, un solo versionado y un solo lifecycle, en vez de repetirlos por capa. IAM y Lake Formation ya trabajan por prefijo, así que el aislamiento lo pongo ahí. Lo partiría si hubiera varios equipos o datos regulados."

- **A favor:** el rol de purga solo puede tocar `gold/*` por IAM; Lake Formation registra `silver/` y `uy/silver/` por prefijo; Uruguay entró como `uy/` sin crear infraestructura nueva.
- **En contra, y lo reconozco:** un bucket por capa aísla mejor los daños, permite reglas distintas por capa (por ejemplo, versionar solo `raw/`) y separa los costos. La política ya necesita dos `Deny` y un `NotResource`: es la señal de que se está complicando.

### Si alguien con permisos de administrador borra `silver/` por error, ¿qué pasa?

**Respuesta corta:** "No puede: la política del bucket tiene un `Deny` explícito y en IAM un `Deny` siempre gana a cualquier `Allow`, aunque tenga `AdministratorAccess`. Y si primero cambiara la política, el versionado haría que el borrado solo deje marcas, y la versión anterior se puede restaurar. La última defensa es que `silver/` se puede regenerar desde `raw/`, que nunca se pisa."

- **Quién sí puede borrar:** root, el rol de purga de oro de Santa Lucía y la Lambda de oro de Uruguay. Un segundo `Deny` encierra a esta última dentro de `uy/gold/`.
- **El hueco que reconozco:** el admin no puede borrar, pero sí puede cambiar la política (`PutBucketPolicy` no está denegado). La protección es contra accidentes, no contra un admin malicioso. Y la política no está en Terraform: la aplica `scripts/00_inventory_and_protect.sh`.
- **Por qué se puede restaurar:** la regla de lifecycle `Delete-old-versions` expira las versiones viejas a los 30 días, pero `NewerNoncurrentVersions=1` guarda para siempre la más reciente. Quitar las marcas de borrado devuelve el archivo.
- **Lo que aprendí con el oro:** en un bucket versionado, `DeleteObject` no borra nada, solo pone una marca. La purga de oro "vaciaba" la carpeta pero Athena seguía viendo objetos y el CTAS fallaba con `HIVE_PATH_ALREADY_EXISTS` (2026-07-22). Para vaciar de verdad hay que borrar versiones y marcas por `VersionId`, con `s3:DeleteObjectVersion`.

### ¿Para qué Lake Formation, si ya tienes IAM?

**Respuesta corta:** "IAM decide qué llamadas a la API y qué objetos de S3 puede tocar alguien. Lake Formation decide qué bases, tablas, columnas o filas del catálogo puede ver, y le entrega a Athena credenciales temporales para leer S3. Hoy, con un solo usuario, aporta poco; vale la pena cuando haya varios consumidores, por ejemplo SageMaker leyendo solo oro."

- **Corrección mía:** Lake Formation no indexa los datos. El índice es el Glue Data Catalog, que se llena con crawlers, con Terraform o con un CTAS.
- **Se necesitan los dos:** una lectura falla si falta el permiso de Lake Formation o el de IAM (`lakeformation:GetDataAccess`).
- **Lo que costó:** el swap de oro necesitó tres arreglos de permisos, y un cambio de permisos no se nota hasta una corrida real.

### ¿Por qué Parquet y no CSV o JSON en plata?

**Respuesta corta:** "Porque es columnar, va comprimido y guarda el esquema con sus tipos dentro del archivo. Athena lee solo las columnas que pido y se salta bloques con las estadísticas min/max. A este volumen no me ahorra dólares, porque Athena cobra un mínimo de 10 MiB por consulta; lo que me da de verdad son los tipos."

- **Corrección mía:** la alternativa columnar es ORC, no "OCR".
- **Dónde sí uso JSON/HTML:** en `raw/`, porque ahí quiero la forma original de la respuesta, sin interpretar.
- **Lo que aprendí con los tipos:** una columna toda `None` se escribe con el tipo `Null` de Parquet y un `int` de Python como int64. Ambos rompen la lectura cuando la tabla declara otro tipo. CSV no me habría avisado: lo habría leído todo como texto.

### Hallazgos de la parada

- **`lambda-code-zip-prod` es el nombre del bucket, no de un archivo.** Adentro están los zips de las Lambdas y del job de Glue. Tiene versionado, bloqueo de acceso público y una regla que expira versiones viejas a los 90 días (PR-054).
- **El bucket simple** se creó para leer los datos sin particiones desde notebooks; nunca se usó en serio. Se retiró porque cada sorteo se escribía dos veces (*Fault A* de la auditoría de 2026-09-14) y se borró el 2026-10-22. Los notebooks pueden leer desde Athena.
- **`processed/` está muerto.** 267 objetos (1.8 MB) que nadie escribe desde PR-012, cuando el transformer pasó a `silver/`. Le cuelgan, todo fuera de Terraform: 2 tablas Glue (`premios_premios`, `sorteos_sorteos`), 2 crawlers sin schedule (última corrida 2025-12-14) y 3 ubicaciones en Lake Formation. Ningún código lo lee. PR-012 lo dejó "por precaución" y nadie volvió a revisarlo.
  - **Decisión:** retirarlo en un PR chico, en orden: crawlers → tablas → ubicaciones de Lake Formation → objetos (estos con root, por el `Deny`).
  - **Inventario (2026-12-09, solo lectura).** Lo que hay que borrar, completo:
    - **S3:** 267 objetos (1,8 MB), 267 versiones y 0 marcadores de borrado. Hay que borrar versiones, no llaves, y como root. El último sorteo que entró fue el Ordinario 3106 (2025-12-08); la última escritura, al día siguiente, reescribió el 3102. Son 78 sorteos (2024 y 2025) y **los 78 están también en `silver/`**, tanto en sorteos como en premios. Borrarlo no pierde ningún sorteo.
    - **Crawlers:** `lottery-premios-crawler` y `lottery-sorteos-crawler`, sin schedule, última corrida el 2025-12-14.
    - **Tablas:** `premios_premios` y `sorteos_sorteos` en `lottery_santalucia_db`, 78 particiones cada una. Ninguna vista las usa (`silver_lineage` y `silver_lineage_runs` leen las tablas `silver_*`).
    - **Lake Formation:** 3 ubicaciones registradas (`processed`, `processed/premios` y `processed/sorteos`, en modo híbrido). Tienen grants `DATA_LOCATION_ACCESS` para mi usuario admin y para el rol de los crawlers, y las 2 tablas tienen grants para ese mismo rol. Los grants se revocan antes de quitar el registro.
    - **Lo que NO se toca:** el rol de los crawlers, porque también lo usan los crawlers de plata y está en Terraform, y su política de S3, que da acceso al bucket entero y no nombra `processed/`. Tampoco hay que cambiar código ni Terraform: todo esto ya estaba fuera del estado. Es el PR #207 (PR-058): el runbook, la foto de las 267 versiones en `docs/inventory/` y los comentarios de `modules/catalog` y `modules/observability` que decían que `processed/` "se conserva". Se ejecuta después de los deploys de #203, #204 y #205.
  - **Hallazgo aparte (2026-12-09):** Lake Formation todavía tiene registradas 2 ubicaciones del bucket del proyecto cripto. El bucket ya no existe (404), así que son registros huérfanos de la baja del 2026-11-29, con 5 grants `DATA_LOCATION_ACCESS` colgando: 4 sobre esas ubicaciones (mi usuario admin y el rol del crawler cripto) y 1 mío sobre otro bucket cripto, que tampoco existe y nunca estuvo registrado. No están en el repo ni en Terraform.
    - **Hecho el 2026-12-17:** se revocaron los 5 grants, se quitaron los 2 registros y el chequeo dio 0 y 0. Ver la sección del 2026-12-17 al final.
    - **Lo hago yo, después de los deploys de #203 a #205,** con mi usuario admin. Primero se revocan los grants y después se quita el registro. Hay que correrlo con `bash`, no con zsh (por cómo cada shell parte las palabras):

      ```bash
      bash <<'EOF'
      # 1. Revocar cada grant DATA_LOCATION_ACCESS sobre algo "crypto" (incluye uno sobre un bucket que nunca se registró)
      aws lakeformation list-permissions --resource-type DATA_LOCATION \
        --query 'PrincipalResourcePermissions[?contains(Resource.DataLocation.ResourceArn, `crypto`)].[Principal.DataLakePrincipalIdentifier, Resource.DataLocation.ResourceArn]' \
        --output text |
      while read -r who loc; do
        aws lakeformation revoke-permissions --principal DataLakePrincipalIdentifier="$who" \
          --resource "{\"DataLocation\":{\"ResourceArn\":\"$loc\"}}" --permissions DATA_LOCATION_ACCESS
      done
      # 2. Quitar los registros
      for loc in $(aws lakeformation list-resources --query 'ResourceInfoList[?contains(ResourceArn, `crypto`)].ResourceArn' --output text); do
        aws lakeformation deregister-resource --resource-arn "$loc"
      done
      EOF
      ```

    - **Al final tiene que dar 0 y 0:**

      ```bash
      aws lakeformation list-resources --query 'length(ResourceInfoList[?contains(ResourceArn, `crypto`)])'
      aws lakeformation list-permissions --resource-type DATA_LOCATION --query 'length(PrincipalResourcePermissions[?contains(Resource.DataLocation.ResourceArn, `crypto`)])'
      ```

      Si un `revoke` dice que el grant no existe (puede pasar con un rol ya borrado), no importa: lo que cuenta son los dos ceros.
  - **Rarezas para revisar después:** el bucket de resultados de Athena también está registrado en Lake Formation, con el rol de los crawlers y sin modo híbrido. Además, los notebooks viejos apuntan a `processed/` de un bucket que ya no existe (`lottery-raw-data-prod`).
    - **Revisado el 2026-12-17 (solo lectura):** siguen abiertas las dos. Ver la revisión de pendientes del 2026-12-17 al final.
    - **El registro de Athena se quitó el 2026-12-18 (PR-063).** Queda abierta solo la de los notebooks.
    - **Los notebooks se borraron el 2026-12-21 (#230).** Ver la sección de ese día al final.
- **Tablas: Terraform vs crawler.** Yo recordaba que Uruguay estaba en Terraform y Santa Lucía en crawler, pero ya no es así: los esquemas de plata de los dos países están en Terraform (Santa Lucía desde PR-045.2, importado). La diferencia real está en las particiones: Santa Lucía las registra con un crawler (con el esquema bloqueado) y Uruguay usa *partition projection*, sin crawler. El oro, en los dos, lo crea el pipeline (CTAS o Lambda), no Terraform.
  - **Decisión:** medir *partition projection* para Santa Lucía en un PR aparte. Quitaría 2 crawlers y el paso de polling de Step Functions. Hay que medirlo antes porque `sorteo` es texto y un rango amplio haría que una consulta sin filtro revise miles de prefijos.
  - **Medición (2026-12-09): no conviene.** AWS da el criterio: *"If more than half of your projected partitions are empty, it is recommended that you use traditional partitions"* (documentación de Athena, partition projection). Lo medí con los datos reales, sin crear nada en AWS:

    | Tabla | Proyectadas | Con datos | Llenas |
    | --- | --- | --- | --- |
    | Santa Lucía, `year` 2024–2026 × `sorteo` 390–3145 | 8.268 | 128 | **1,5 %** |
    | Santa Lucía, con rangos hasta 2030 (para no tocarlos en 4 años) | 21.070 | 128 | **0,6 %** |
    | Uruguay `silver_draws` (`country` × `game` × `year` 2006–2040) | 105 | 63 | 60 % |

    - **Por qué Santa Lucía da tan mal:** la proyección multiplica todas las combinaciones. `sorteo` tiene dos series separadas (extraordinarios 385–417 y ordinarios 3031–3148) con un hueco de 2.600 números en el medio, y cada sorteo vive en un solo año. Así que casi todas las combinaciones `year × sorteo` están vacías. Uruguay funciona porque sus claves son pocas y densas (3 juegos y años).
    - **Las otras variantes tampoco sirven.** `injected` hace fallar cualquier consulta que no filtre por `sorteo`, y el CTAS del oro lee todo. `enum` obliga a editar la tabla cada semana, que es justo lo que se quería evitar. Un `storage.location.template` no puede omitir `year`: AWS exige un placeholder por cada columna de partición.
    - **Lo que sí lograría el objetivo** (quitar los 2 crawlers y el polling de Step Functions): que el transformer registre él mismo las particiones que acaba de escribir (`glue:BatchCreatePartition`). Sabe exactamente cuáles son, y el esquema ya está fijo en Terraform desde PR-045.2. Es una idea, no está medida. **Decidido 2026-12-09: se decide después de ML.** El ahorro es chico: los crawlers cuestan unos $0,60 al mes. La ganancia real es quitar el paso de polling, que ya dio un bug (el READY viejo).
    - **Respuesta de jurado:** "¿Por qué Uruguay usa partition projection y Guatemala crawlers?" → "Porque AWS recomienda proyección solo si al menos la mitad de las particiones proyectadas tienen datos. Uruguay tiene el 60 %; Guatemala tendría el 1,5 %, por cómo se numeran los sorteos."

## Parada 4 — La transformación a plata (2026-11-27)

### ¿Por qué el transform de Santa Lucía corre en Glue Python Shell y no en Lambda?

**Respuesta corta:** "Por el peso de pandas, no por el volumen. El entorno con pandas medía unos 420 MB descomprimido y un zip de Lambda admite 250 MB, aunque uses layers. Glue Python Shell trae pandas incluido. El precio fue quedarme en Python 3.9, que es el máximo de Python Shell."

- **Corrección mía:** yo creía que Lambda era "demasiado" para tan poco volumen. Es al revés: con poco volumen Lambda sería más barata y arrancaría más rápido. Lo que la descartó fue el tamaño del paquete (`docs/challenges.md`, sección 7).

### ¿Qué son las columnas de linaje?

**Respuesta corta:** "Son cuatro columnas en cada fila de plata que dicen de dónde salió: qué corrida la escribió (`run_id`), cuándo (`ingested_at`), de qué archivo de `raw/` (`source_key`) y con qué versión del parser (`parser_version`). Con el `run_id` voy de una fila en Athena a su ejecución de Step Functions y a sus logs."

- **`run_id`:** es el nombre de la ejecución de Step Functions. Es NULL a propósito cuando la escritura no vino del pipeline, por ejemplo una corrida a mano.
- **`ingested_at`:** la hora en que el transformer escribió el archivo, en UTC y sin zona horaria.
- **Un solo lugar:** el contrato vive en `src/loteria/common/lineage.py`, así el que escribe, el que valida y el que lee no pueden desincronizarse.
- **Los archivos viejos:** 222 archivos son anteriores a estas columnas. Por eso el gate de calidad solo las exige cuando `parser_version >= 1`; si no, estaría en rojo desde el primer día con datos que están bien.

### ¿Qué clases de rechazo existen en la cuarentena y cuál dispara una alarma?

**Respuesta corta:** "Cinco, y la lista es cerrada a propósito: contar por texto libre no sirve. Tres son por línea y dos por archivo. Solo `unrecognised` dispara alarma, porque significa que el sitio cambió o que el parser tiene un hueco. Hay una segunda alarma para cuando no se pudo escribir la cuarentena misma."

| código | nivel | ¿se guarda? | ¿alarma? |
|---|---|---|---|
| `section_header` | línea | no, solo se cuenta (6.5% de las líneas: encabezados como "DOS MIL") | no |
| `orphan_vendor_line` | línea | sí | no |
| `unrecognised` | línea | sí | **sí** |
| `malformed_header` | archivo | sí | no |
| `unexpected_key` | archivo | sí | no |

- **La otra alarma:** si falla la escritura de la cuarentena, plata está bien pero se perdió el registro de lo descartado.
- **El umbral se midió:** `unrecognised` apareció una vez en 118 sorteos, así que la alarma suena más o menos una vez al año. Una alarma que sonara cada semana se silenciaría en un mes.
- **Hoy (2026-11-27):** `quarantine/` está vacío en los dos países.

### ¿Por qué el esquema de plata está en Terraform y no lo decide el crawler?

**Respuesta corta:** "Porque el crawler no podía evolucionar el esquema. Las columnas de linaje se escribían en el Parquet pero Athena no las veía. Y abrir el crawler era peor: inferiría los tipos de los datos en una tabla de la que dependen siete consultas de oro. Con Terraform el esquema es un contrato revisado en un PR, no una adivinanza."

- **Los tres ajustes que se suman:** `UpdateBehavior: LOG` (detecta el cambio y solo lo anota), `CRAWL_NEW_FOLDERS_ONLY` (nunca vuelve a mirar las particiones existentes) e `InheritFromTable` (una partición nueva hereda el esquema de la tabla, no el de sus archivos).
- **Corrección mía:** yo pensaba que era por trazabilidad y escalabilidad. La trazabilidad es un beneficio; la razón fue que el crawler escondía las columnas nuevas.
- **El contrato se prueba:** un test verifica que las columnas declaradas en Terraform coincidan con las de Python.
- **El crawler sigue:** ahora solo registra particiones nuevas, con el esquema bloqueado.

### ¿Por qué la Lambda de plata de Uruguay es una imagen y la de fetch un zip? (D29)

**Respuesta corta:** "Por tamaño. Las dependencias de silver miden 222 MB, y solo `pyarrow` son 156 MB. El límite de un zip es 250 MB, así que quedaban 28 MB de margen, que una versión nueva de `pyarrow` se puede comer. Una imagen admite 10 GB. Fetch solo usa `requests`, `beautifulsoup4` y `pyyaml`: un zip es más simple, sin ECR ni build de imagen."

- **Corrección mía:** el zip no es zip por estar en S3. Es zip porque es chico; si fuera grande, también sería imagen.

### ¿Por qué D17 reescribe el año entero y no hace append?

**Respuesta corta:** "Porque Parquet no tiene upsert. Con append, repetir una corrida duplica filas; reescribir el año da siempre el mismo resultado. Y hay correcciones: los pozos del 5 de Oro que llegan tarde se vuelven a pedir hasta por 14 días, y esas filas hay que reemplazarlas, no sumarlas. Reescribir un año son unos 650 sorteos y unos 12 segundos."

- **Además:** un append diario dejaría cientos de archivos chicos por año, y Athena lee peor muchos archivos chicos que pocos grandes.
- **Qué es un año "tocado":** uno con al menos un sorteo que cambió en la corrida. Un día normal toca un año; la primera semana de enero, dos.

### ¿Qué es una dead letter queue y por qué no hay ninguna?

**Respuesta corta:** "Es una cola, normalmente de SQS, donde AWS deja un evento que falló después de agotar los reintentos, para no perderlo. Solo existe para invocaciones asíncronas. Aquí Step Functions llama a las Lambdas de forma síncrona: si una falla, falla la ejecución y suena la alarma. No hay ningún evento que se pueda perder en silencio."

- **Está documentado:** el chequeo de checkov que pide una DLQ (`CKV_AWS_116`) está suprimido en el Terraform con ese motivo escrito, no ignorado.

### ¿Qué pasa si el parser se encuentra con un formato nuevo?

**Respuesta corta:** "No se pierde nada y nada entra a medias. En Santa Lucía, la línea o el archivo van a cuarentena, la corrida sigue con el resto y suena la alarma si es `unrecognised`. En Uruguay, el sorteo va entero a cuarentena. En los dos casos el original sigue en bronce, así que cuando arreglo el parser vuelvo a parsear sin pedirle nada de nuevo al sitio."

- **Santa Lucía:** antes de PR-044.2, un encabezado roto tumbaba la corrida de toda la semana; ahora ese archivo va a cuarentena y el resto se escribe.
- **El `except` es angosto a propósito:** captura solo `ValueError` ("el dato no es lo que esperaba"). Un error de S3 o un bug sigue haciendo fallar la corrida, en vez de disfrazarse de dato malo.
- **Uruguay:** mientras haya algo en cuarentena, `draw_gaps` no se reescribe; si no, ese sorteo parecería un hueco del calendario.

### ¿Por qué Glue para Guatemala y Lambda para Uruguay?

**Respuesta corta:** "Por historia, no por principio. Guatemala se construyó cuando pandas no entraba en un zip de Lambda y la salida fue Glue. Uruguay se diseñó después, con imágenes de contenedor, que me dan Python 3.12 y espacio para `pyarrow`. Si empezara hoy, los dos serían Lambda con imagen. Migrar Guatemala no se justifica mientras funcione y cueste centavos."

- **Uruguay también usa Glue:** pero solo para Great Expectations (Glue 5.0), porque GX 1.x no corre en Python 3.9.

### ¿Cómo sabes qué versión del parser produjo cada fila?

**Respuesta corta:** "Cada fila lleva `parser_version`, junto con `source_key` y `run_id`: sé qué versión, de qué archivo y en qué corrida. La debilidad es que la versión se sube a mano en `lineage.py`. Si alguien cambia el parser y se olvida de subirla, la columna miente."

## Parada 5 — Calidad de datos (2026-11-30)

### ¿Qué es Great Expectations y cómo lo uso aquí?

**Respuesta corta:** "Es una librería de Python para escribir reglas sobre los datos (expectativas) y validar un dataset contra ellas. Cada expectativa dice si pasó o falló y da ejemplos de los valores malos. Aquí las reglas se escriben en Python, se generan JSON para leerlas sin correr nada, y un test falla si los dos se separan."

- **Fuente de verdad:** `src/loteria/dq/suites.py`. Los JSON de `qa/great_expectations/expectations/` se generan con `make dq-sync`.
- **El test de deriva:** `test_committed_json_is_in_sync` en `tests/unit/test_dq_suites.py`.
- **Dónde corre:** en producción, como el Glue job `loteria-silver-dq-prod` (paso `RunSilverDQ` de la Step Function); en mi laptop, con `make dq`. En los dos casos lee todos los Parquet de plata en S3.

### ¿Qué son las 29 expectativas sobre las dos tablas de Santa Lucía?

**Respuesta corta:** "15 sobre `sorteos`, 13 sobre `premios` y 1 de integridad referencial que se arma en cada corrida. Vigilan que no falten datos, que no haya sorteos duplicados, que los valores estén en rango, que no aparezcan categorías nuevas, el linaje y que cada premio apunte a un sorteo que existe."

| Tipo | Qué atrapa | Ejemplo |
|---|---|---|
| Completitud | datos faltantes | `numero_sorteo`, `fecha_sorteo`, `monto`, `letras` no nulos |
| Unicidad | un sorteo escrito dos veces | `numero_sorteo` único: la más importante, porque el oro contaría doble sin que nadie lo note |
| Rangos | valores absurdos | fecha entre 2024 y 2035, números premiados ≥ 1, `monto` ≥ 0 |
| Conjuntos | categorías nuevas o mal parseadas | `tipo_sorteo` ∈ {ORDINARIO, EXTRAORDINARIO}, los 22 departamentos |
| Entre columnas | campos invertidos | `fecha_caducidad` > `fecha_sorteo` |
| Formato | líneas mal partidas | `letras` cumple `^[A-Z]+$` |
| Volumen | una lectura vacía que saldría "en verde" | al menos 1 fila |
| Linaje (4 + 4) | algo escribió en plata fuera del pipeline | `run_id`, `ingested_at`, `source_key`, `parser_version` no nulos si `parser_version >= 1` |
| Referencial (1) | premios huérfanos | cada `premios.numero_sorteo` existe en `sorteos` |

- **La referencial no vive en la suite fija:** la lista válida son los sorteos que hay hoy en plata, así que una lista escrita en el código estaría vieja en una semana. El runner la arma en cada corrida.

### ¿Qué es el gate de Santa Lucía?

**Respuesta corta:** "Es el paso de la Step Function entre los crawlers de plata y el oro. Si pasa, se construye el oro; si falla cualquier expectativa, llega un correo por SNS, la ejecución falla y el oro de la semana anterior sigue publicado."

```
crawlers de plata → RunSilverDQ ──pasa──→ PrepGold → BuildGold
                         └──falla──→ NotifyDQFailure (SNS) → SilverDQFailed
```

- **Solo lectura:** el job tiene su propio rol, que solo puede leer S3 y escribir logs. Un validador que puede modificar lo que valida ya no es un gate.
- **Se probó en los dos sentidos:** pasó con la plata real y bloqueó apuntando a un prefijo que no existe, sin tocar `silver/`. Así se probó el bloqueo sin romper nada, y además que el mensaje distingue un error de cableado de uno de calidad.

### ¿Por qué uso `make dq` y no un comando de Terraform?

**Respuesta corta:** "Porque `make dq` no es Terraform. `make` solo ejecuta las recetas del `Makefile`, y `make dq` corre `python scripts/run_dq.py`. Terraform solo crea el Glue job en AWS; la validación local no pasa por Terraform."

- **Por qué `make`:** un nombre corto en vez de un comando largo, variables con valores por defecto (`PARTITIONED_BUCKET=...`), los mismos comandos que corre CI (`make lint`) y protecciones (`make destroy` exige `CONFIRM=YES`).
- **Corrección mía:** yo pensaba que `make` era parte de Terraform. Es una herramienta aparte; algunas recetas llaman a Terraform y otras no.

### ¿Por qué Great Expectations corre en Glue 5.0?

**Respuesta corta:** "Por la versión de Python, no por Spark. GX 1.x necesita Python 3.10 o más, y Glue Python Shell llega solo a 3.9. Glue 5.0 trae Python 3.11. El job nunca arranca Spark: pago un cluster para tener un intérprete más nuevo, y una vez por semana son centavos."

- **La trampa:** en 3.9, `pip` no falla. Instala sin avisar GX 0.18, que tiene otra API, y el job revienta al importar, un jueves.
- **Las alternativas eran peores:** reescribir las expectativas para GX 0.18, o mantener otro runtime en Lambda o Fargate.
- **Lo que costó:** el script tiene que ser un `.py` plano, no un zip; instalar GX con pip al arrancar llegó a tardar unos 21 minutos, y por eso el timeout subió a 60. Uruguay lo resolvió instalando desde wheels con `--no-index --no-deps` (arranque de 46 a 67 s).

### ¿Qué hace `make uy-reconcile`?

**Respuesta corta:** "Compara la plata local de Uruguay contra fuentes de las que no salió y termina con código 1 si algo no cuadra. Es de solo lectura y no le pide nada al sitio."

- **Calendario:** cada día de sorteo de cada juego tiene un sorteo o una razón para no tenerlo (`calendar_events`). Si no, el hueco queda *open*.
- **`draw_gaps`:** lo recalcula desde `draws` y lo compara con la tabla guardada.
- **Número de sorteo:** cada uno es el anterior + 1, salvo los marcados `draw_number_out_of_sequence`.
- **Cuarentena:** lo que hay en ella, contra los sorteos que sí llegaron a plata.
- **Los conteos de la DNLQ:** los de `ver_estadisticas` guardados en bronce por `make uy-estadisticas`.

### ¿Por qué las expectativas se perfilaron con los datos reales y no se inventaron?

**Respuesta corta:** "Porque una expectativa inventada o sale roja el primer día con datos buenos, y el equipo aprende a saltarse el gate, o es tan floja que no atrapa nada. Lo que quiero detectar es el día en que el sitio cambia, así que tengo que describir lo que el sitio publica, no lo que debería publicar."

- **El ejemplo más claro:** el sitio escribe "ALTA VERAPÁZ" con una tilde que no va. Una lista bien escrita bloquearía el pipeline cada semana.
- **Más hallazgos del perfilado** (111 sorteos y 116,757 premios): hay exactamente 22 departamentos distintos, así que un 23.º significa que algo cambió; el ~91% de `departamento` es nulo, así que no lleva expectativa de no nulo; `letras` tiene 32 combinaciones legítimas y pueden salir más, por eso un regex y no una lista.
- **El linaje es condicional** por lo mismo: 222 archivos son anteriores a esas columnas.

### ¿Qué diferencia hay entre una fila en cuarentena, un `dq_flag` y una expectativa que falla?

**Respuesta corta:** "La cuarentena es una fila o archivo que no entra a plata. El `dq_flag` es una fila que entra con una etiqueta de algo raro pero aceptado. La expectativa que falla es un veredicto sobre toda la tabla, y es la única que detiene el oro."

| | Nivel | ¿Llega a plata? | ¿Detiene el pipeline? |
|---|---|---|---|
| Cuarentena | fila o archivo, al parsear | no, va a `quarantine/` con el motivo | no; la reviso yo y no hay reintento automático |
| `dq_flag` (solo Uruguay) | fila | sí, con una etiqueta de un catálogo cerrado (por ejemplo `pozo_plata_equals_oro`) | no; el oro puede filtrar por ella |
| Expectativa que falla | todo el dataset, después de escribir plata | plata ya está escrita | **sí**: el oro no se reconstruye y suena la alarma |

- **Analogía:** la cuarentena es mercancía rechazada en la puerta, el flag es mercancía que entra con una nota pegada, y la expectativa que falla es el inspector cerrando la tienda.
- **Cómo se relacionan:** las dos primeras existen para que las rarezas esperadas no hagan fallar la tercera.

### Si el gate bloquea por error un jueves, ¿qué hago?

**Respuesta corta:** "Primero nada urgente: el oro de la semana anterior sigue publicado. Leo el motivo, decido si fue infraestructura, una expectativa mal escrita o un dato malo de verdad, y solo entonces actúo. Nunca aflojo una expectativa solo para ver el verde."

1. **Leer:** el correo de SNS, la línea `DQ RESULT` en `/aws-glue/jobs/loteria-silver-dq-prod` y los valores que fallaron (`partial_unexpected_list`).
2. **Clasificar y actuar:**
   - **Cableado o infraestructura** ("No Silver data to validate", timeout, fallo de pip): arreglo la causa y relanzo la ejecución. Es seguro, porque el transform no reescribe sorteos que ya están en plata.
   - **La expectativa está mal y el sitio cambió de forma legítima:** corrijo `suites.py`, corro `make dq-sync`, los tests y `make dq` (solo lectura), abro un PR, subo el zip y relanzo.
   - **El dato está mal de verdad:** el gate hizo su trabajo. Se arregla el parser o el dato, no la expectativa.
3. **Último recurso:** `enable_silver_dq=false` apaga el gate entero. Es el rollback de PR-033, no la respuesta a una falsa alarma.

## Parada 6 — Oro y Athena (2026-12-01)

### ¿Qué workgroups de Athena hay?

**Respuesta corta:** "Tres: `lottery-wg` para Santa Lucía, `lottery-uy-wg` para Uruguay y `primary`, el que AWS crea por defecto y no uso. Uruguay tiene el suyo para tener un tope de escaneo y no mezclar las consultas ni las métricas de los dos países."

| Workgroup | Para qué | Resultados en | Tope por consulta |
|---|---|---|---|
| `lottery-wg` | Santa Lucía: consultas y los 7 CTAS del oro | `s3://lottery-athena-results-prod/` | ninguno |
| `lottery-uy-wg` | Uruguay: consultas y el oro | `s3://lottery-athena-results-prod/uy/` (SSE-S3) | 100 MiB |
| `primary` | el de AWS por defecto, sin uso | sin configurar | ninguno |

- **Los dos tienen `enforce_workgroup_configuration = false`:** con `true`, Athena rechaza todo CTAS que trae su propio `external_location`, y así se construye el oro.

### ¿Qué pasa si una de las 6 tablas de `src/sorteos/core/gold.py` sale vacía?

**Respuesta corta:** "No se publica ninguna. Uruguay construye las seis como tablas `stg_`, cuenta las filas de las seis y solo después hace el swap. Si una tiene 0 filas, borra las staging y queda publicado el oro de anoche, entero."

- **Corrección mía:** `core/gold.py` es el oro de Uruguay (6 tablas). Santa Lucía tiene 7 y su código está en `src/loteria/gold/purge_and_load.py`.
- **Por qué contar:** un swap a una tabla vacía "funciona" y nadie lo nota hasta que alguien cuenta.

### ¿Qué es la retención y qué son las dos generaciones?

**Respuesta corta:** "Una generación es una construcción completa de una tabla, guardada en su propia carpeta `run=.../`. Se guardan dos: la viva, a la que apunta el catálogo, y la anterior, que es el destino del rollback. El resto se borra después del swap."

- **Por qué se ve con `aws s3 ls`:** cada generación es un prefijo, y `s3 ls` lo muestra como `PRE run=.../`. S3 dice qué generaciones existen; solo el catálogo (`aws glue get-table`) dice cuál está viva.
- **Uruguay:** la generación es un timestamp UTC, así que el nombre ya da el orden. La tabla guarda la anterior en `gold.previous_generations`.
- **Santa Lucía:** la generación es el nombre de la ejecución (dos UUID, sin orden), así que decide cuál es la vieja por la fecha de los archivos.
- **Restos en Santa Lucía:** del diseño anterior a PR-042 quedan un archivo suelto en `gold/draw_summary/` (2026-09-17) y `year=2024/2025/2026` en `gold/geo_winnings/`. La retención no los ve a propósito: solo borra carpetas `run=`.

### ¿Por qué un oro incremental costaría más?

**Respuesta corta:** "Porque Athena cobra un mínimo de 10 MiB por consulta. Los 7 CTAS de Santa Lucía escanean 4,84 MiB en total y cada uno se cobra como 10 MiB: unos $0,019 al año. Un incremental necesita más consultas, el `INSERT INTO` más una lectura para no duplicar, y cada una paga el mínimo."

- **Por qué reconstruir todo:** se repara solo (una corrida a medias la arregla la siguiente), absorbe las correcciones (pozos que llegan tarde, un parser arreglado) sin lógica de upsert y es idempotente.
- **Dónde va el tiempo:** `BuildGold` pasa solo el 9 % escaneando; el resto es orquestación.
- **Cuándo cambiarlo:** el plan incremental está guardado como L8. La primera señal para retomarlo es que `gold_draw_summary` escanee más de 10 MiB.

### ¿Cuáles fueron los 3 arreglos de permisos que necesitó el swap del oro?

**Respuesta corta:** "Tres errores en la misma tarde (2026-09-24), cada uno escondía al siguiente: el `TableInput` pasó de una lista de campos prohibidos a una de permitidos, Lake Formation necesitaba `ALTER` sobre las tablas y no sobre la base, e IAM necesitaba la acción singular `glue:UpdatePartition`."

| PR | Quién lo rechazó | Qué pasó | Arreglo |
|---|---|---|---|
| PR-031.3 | botocore, antes de llegar a AWS | AWS agregó el campo `IsMaterializedView` y la lista de campos prohibidos no lo quitaba | lista de campos permitidos |
| PR-042.3 | Lake Formation | `ALTER` sobre la base no alcanza a sus tablas | `ALTER` sobre las tablas |
| PR-042.4 | IAM | Glue autoriza las APIs `Batch*` ítem por ítem, con la acción singular | `glue:Create/Update/DeletePartition` |

- **La lección:** cuando un AccessDenied nombra una acción, primero leo qué sistema lo produjo. Lake Formation e IAM son dos puertas independientes para la misma llamada.
- **El tercero dejó algo a medias:** `gold_geo_winnings` quedó con la tabla en la generación nueva y las particiones en la vieja. La corrida siguiente lo reparó sola.

### ¿Dónde guarda Athena los resultados de cada consulta?

**Respuesta corta:** "En un bucket aparte, `lottery-athena-results-prod`: Santa Lucía en la raíz y Uruguay en `uy/`. Cada consulta deja su `.csv` y su `.metadata`, y una regla de lifecycle los borra a los 30 días. Los datos del oro no van ahí: el CTAS los escribe en su `external_location`, dentro del data lake."

### ¿Por qué uso DuckDB?

**Respuesta corta:** "Para probar el SQL del oro de Uruguay en mi laptop, sin AWS y en CI. El SQL se escribe una vez, para Athena, y DuckDB lo corre tal cual sobre la plata local con `make uy-gold-local`, en menos de un segundo. Antes de publicar, las seis consultas se corrieron en los dos motores y dieron lo mismo, fila por fila."

- **Decisión D34** (`docs/uruguay/DESIGN.md`): `duckdb` está solo en el extra `dev`. No es dependencia de ninguna Lambda ni job.
- **Lo que costó:** Athena (Trino) y DuckDB no hablan exactamente el mismo SQL. Hay que evitar, por ejemplo, dividir enteros (Athena da un entero y DuckDB un decimal) y usar un alias en el mismo `SELECT`. La lista está en `sql/uy/gold/README.md` y la vigila `tests/unit/sorteos/test_uy_gold_sql.py`.
- **Dónde no se usa:** Santa Lucía no tiene esta prueba local; su SQL de oro solo corre en Athena.

### ¿Qué ve un usuario de Athena si consulta justo durante el swap?

**Respuesta corta:** "Nunca ve una tabla vacía ni a medio escribir. Mientras se construye, el oro nuevo vive en tablas `stg_` que nadie consulta. Cada swap es un `UpdateTable`, atómico: la tabla apunta a la carpeta vieja o a la nueva. Una consulta que ya estaba corriendo termina con la generación vieja, que sigue en S3."

- **La única ventana es entre tablas:** Uruguay cambia las seis seguidas, con milisegundos de diferencia, así que un `JOIN` justo en ese instante podría mezclar dos noches. Santa Lucía cambia cada tabla en su propia iteración del Map, así que la ventana dura más.

### ¿Por qué CTAS y no Glue ETL o dbt?

**Respuesta corta:** "Porque el oro son agregaciones `SELECT` sobre tablas que ya están en el catálogo. Un CTAS hace el `SELECT`, escribe el Parquet y registra la tabla en una sola operación, sin cluster, por $0,019 al año. Glue ETL sería Spark para 5 MiB. dbt conviene con decenas de modelos encadenados; aquí son 7 + 6 tablas independientes que solo leen plata."

- **dbt sumaría** una herramienta más, dónde correrla (Lambda, ECS o MWAA) y su configuración. Y por debajo, `dbt-athena` también ejecuta CTAS.
- **El SQL plano además es portable:** el de Uruguay corre también en DuckDB.
- **Cuándo lo revisaría:** si el oro creciera a muchos modelos que dependen unos de otros.
- **Nota:** el repo no documenta esta comparación; es mi argumento.

### ¿Cómo vuelvo atrás si el oro nuevo sale mal?

**Respuesta corta:** "Apunto la tabla a la generación anterior, que la retención guarda justo para eso. No se borra nada. El rollback dura hasta la siguiente corrida; la solución de fondo es arreglar el SQL o la plata."

- **Uruguay:** la anterior está en `gold.previous_generations`. En Athena, con `lottery-uy-wg`: `ALTER TABLE lottery_uy_db.<tabla> SET LOCATION 's3://.../uy/gold/<tabla>/run=<anterior>/'`, en las seis tablas para que queden en la misma noche (`docs/runbooks/UY-044-gold.md`).
- **Santa Lucía:** `glue get-table`, cambiar `Location` al `run=` anterior y `glue update-table`. En las tres tablas particionadas (`geo_winnings`, `vendor_leaderboard`, `time_series`) también hay que mover las particiones (`docs/runbooks/PR-042.2-retire-generations.md`, §5).

### Pendientes de la parada

- **Analizar la debilidad del oro de Santa Lucía:** cada una de sus 7 tablas se construye y se publica por separado (una iteración del Map por tabla, concurrencia 3) y nadie cuenta las filas antes del swap. Por eso puede publicar unas tablas y fallar en otras, con el oro mezclando dos semanas, o publicar una tabla vacía si el SQL tiene un bug. Uruguay ya lo resuelve: construye todas, las cuenta y solo después las cambia juntas. Evaluar si conviene llevar Santa Lucía a `sorteos.core.gold.Builder`.

## Parada 7 — Orquestación (2026-12-01)

### ¿Cuáles son las dos máquinas de estados?

**Respuesta corta:** "Dos máquinas Standard de Step Functions. Santa Lucía: extractor → transform en Glue → los dos crawlers de plata en paralelo → gate de GX → oro con un Map de 7 CTAS. Uruguay: valida el input → fetch → silver → gate de GX → oro en una sola Lambda, salvo en un dry run. Cada paso espera al anterior, y una falla en cualquiera es la falla de la ejecución, con alarma."

| Santa Lucía (`lottery-etl-pipeline-prod`) | Uruguay (`lottery-uy-pipeline-prod`) |
|---|---|
| `RunExtractorLambda`: reintenta solo errores de servicio y `ProxyRetryableError` | `Defaults`: `{}` se vuelve `{"dry_run": false}` |
| `RunTransformerGlueJob`: Glue con `.sync` | `CheckInput`: solo deja pasar un booleano JSON (`bool("false")` es `True` en Python) |
| `RunSilverCrawlers`: `Parallel`, una rama con polling por crawler | `Fetch`: si falla la función no se reintenta, para no volver a pedirle 400 páginas al sitio |
| `RunSilverDQ`: GX sin reintento; si falla avisa por SNS y el oro no se construye | `Silver`: un reintento de cualquier error, porque es idempotente |
| `PrepGold`: un `Pass` con las 7 keys de `sql/gold/` | `ValidateSilver`: GX con `.sync`, sin reintento |
| `BuildGold`: Map (concurrencia 3) con prepare → CTAS → promote → retire | `GoldUnlessDryRun` → `BuildGold`: las 6 tablas, todas o ninguna |

- **Dónde están:** Santa Lucía en `terraform/modules/orchestration/main.tf` (un `jsonencode`); Uruguay en `terraform/uy/pipeline.asl.json.tftpl`, una plantilla aparte para que un test la renderice sin AWS.
- **Uruguay no tiene paso de crawler:** la plata usa particiones proyectadas (D31). Su tope es de una hora por ejecución.

### ¿Por qué Santa Lucía usa una regla de EventBridge y Uruguay EventBridge Scheduler?

**Respuesta corta:** "Porque una regla de EventBridge solo entiende UTC y Scheduler acepta una zona horaria. A Guatemala le da igual: es UTC−6 todo el año, así que `cron(0 18 ? * THU *)` siempre son las 12:00. Uruguay corre a las 23:30 de `America/Montevideo` (D27). Hoy no tiene horario de verano, pero si volviera, una regla fija en UTC se correría una hora y caería al día siguiente; Scheduler sigue a las 23:30 locales sin tocar nada."

- **La regla de Santa Lucía es heredada:** venía del stack viejo y se importó en PR-012.
- **Scheduler además** permite poner por schedule su rol, el input explícito (`{"dry_run": false}`) y la política de reintentos: cero, porque si una noche no arranca, la siguiente la recupera.

### ¿Por qué el polling del crawler usa `LastCrawl.MessagePrefix` y no espera `State == READY`?

**Respuesta corta:** "Porque `startCrawler` no tiene `.sync`: Step Functions sigue en cuanto Glue acepta la llamada. Y esperar `READY` no alcanza, porque justo después de arrancar el crawler todavía dice `READY`. Por eso guardo el `MessagePrefix` (el UUID del último crawl) antes de arrancar y solo doy el crawl por terminado cuando está `READY` y ese UUID cambió."

- **El bug que cerró (PR-026.1):** los CTAS del oro corrían contra un catálogo que todavía no tenía la partición nueva. Sin error ni alarma, solo un oro sin el último sorteo.
- **Las piezas:** `Baseline` (getCrawler antes) → `Start` (con `ResultPath = null` para no perder el baseline) → ciclo Wait de 30 s → `Get` → `Check` → `Verify` (que `LastCrawl.Status` sea `SUCCEEDED`, porque "terminó" no es "salió bien").
- **Casos borde:** un crawler que nunca corrió no tiene `LastCrawl`, por eso se pregunta `IsPresent` antes de comparar. Tope de 30 × 30 s = 15 min; el peor caso medido fue 4m26s.

### ¿Cómo se lanza el dry run de Uruguay?

**Respuesta corta:** "`UY_DRY_RUN=1 make uy-sfn-run`. El script arranca una ejecución llamada `manual-dry-<timestamp>` con `{"dry_run": true}`, la consulta cada 10 segundos e imprime los reportes. Le pide páginas al sitio de verdad, pero no escribe nada y se salta el oro."

- **Cuidado:** `make uy-sfn-run` sin la variable es una corrida real.
- **Qué hace cada paso en dry run:** Fetch decide cada key como en una corrida real, pero escribe en un store y un manifiesto en memoria; Silver construye y reporta sin subir nada ni limpiar `PENDING#silver`; ValidateSilver sí corre sobre la plata existente (no escribe, pero se cobra); el oro se salta. No publica métricas.
- **No lanzarlo cerca de las 23:30 de Montevideo:** el job de GX admite una corrida a la vez, así que haría fallar el `ValidateSilver` de esa noche.

### ¿Por qué Step Functions y no Airflow (MWAA)?

**Respuesta corta:** "Porque son dos pipelines lineales que llaman servicios de AWS. Step Functions los espera con `.sync`, no tiene servidores y cuesta centavos por transición. MWAA es un ambiente prendido 24/7 que cuesta cientos de dólares al mes, para orquestar unos minutos por noche."

- **Además:** cada máquina tiene su rol IAM, vive en Terraform y deja un historial visual de cada ejecución.
- **Cuándo ganaría Airflow:** muchos DAGs con dependencias entre sí, backfills por fecha con `catchup`, sensores. Aquí los backfills ya existen como targets de `make`.
- **Lo que pago:** ASL es verboso. Lo compenso con tests que renderizan la definición y con la validación contra la API antes del apply.

### ¿Qué pasa si dos ejecuciones se pisan?

**Respuesta corta:** "Step Functions no lo impide, pero los pasos sí. En el peor caso falla una ejecución y llega el correo; no se corrompen datos. Solo pasa si alguien arranca una corrida a mano mientras corre la programada."

- **Uruguay:** el manifiesto en DynamoDB usa escrituras condicionales, así que el que escribe segundo pierde y su Fetch falla (por eso DynamoDB y no SQLite en S3, D28). `PENDING#silver` solo se borra si su `rev` no cambió. El job de GX admite una corrida a la vez, así que la segunda falla en `ValidateSilver` y nunca llega al oro.
- **Santa Lucía:** el transform de Glue admite una corrida a la vez, así que la segunda falla ahí. Un `startCrawler` sobre un crawler que ya corre da `CrawlerRunningException`, que no se reintenta. El extractor es idempotente porque las keys de `raw/` son deterministas.

### ¿Por qué Guatemala corre una vez por semana y Uruguay todas las noches?

**Respuesta corta:** "Por el ritmo de cada fuente. Santa Lucía sortea una vez por semana, así que correr más seguido no trae nada nuevo. Uruguay sortea todos los días, la Nocturna termina cerca de las 21:20 y su HTML sale 3 a 13 minutos después, de ahí las 23:30 (D16)."

- **Por qué jueves:** después del sorteo del sábado el sitio queda días detrás de la Waiting Room de Cloudflare. El jueves es el punto tranquilo de la semana.
- **El riesgo distinto:** el sitio de Uruguay guarda más de 20 años, así que lo que llega tarde se pide la noche siguiente. loteria.org.gt guarda cada sorteo unos 6 meses (prociegosysordos.org.gt, solo un mes), y pasado ese plazo se pierde para siempre. Una semana fallida se recupera a mano con el id del sorteo (`lottery_number`) dentro de esa ventana; el riesgo real es que nadie se entere en 6 meses.

### ¿Por qué Santa Lucía usa Glue, crawlers y CTAS, y Uruguay otra cosa?

**Respuesta corta:** "Santa Lucía usa el patrón de manual de AWS (job de Glue, crawler, Athena), en parte heredado del stack viejo y elegido antes de tener mediciones. Uruguay se diseñó después, con lo que ese patrón costó. El cambio ganó corrección y simplicidad, no dinero: Santa Lucía cuesta centavos por semana. CTAS para el oro no fue un error, porque Uruguay también lo usa."

| Pieza | Santa Lucía | Uruguay | Qué lo decidió en Uruguay |
|---|---|---|---|
| Transform | Glue Python Shell (Python 3.9) | Lambda en imagen de ECR (D29) | Datos diminutos; las dependencias pesan 222 MB, más que un zip (ver Parada 4) |
| Registrar la plata | 2 crawlers + polling | Tablas en Terraform con particiones proyectadas (D31) | El crawler no evoluciona el esquema (PR-045) y obliga al polling |
| Oro | CTAS, un Map con cada tabla por separado | **También CTAS**, una Lambda que publica las 6 juntas o ninguna (D35) | Santa Lucía puede publicar unas tablas y otras no |
| GX | Glue 5.0, instala desde PyPI | Glue 5.0 con wheels ya empaquetadas (D20) | ~21 minutos de instalación por corrida |
| Estado de la ingesta | ninguno | manifiesto en DynamoDB (D28) | ~21.000 keys y páginas cada noche |

- **Por qué Santa Lucía quedó así:** el job, los crawlers y la máquina venían del stack viejo y se importaron (PR-004, PR-012), no se rediseñaron. Además es lo que enseñan la documentación y las certificaciones. Lo que lo pone en duda (3 MB de plata, crawlers que no evolucionan, 21 minutos de instalación) se midió después.
- **Lo medido en prod (2026-12-01):** el transform tarda 15–18 s con 1 DPU; cada crawler unos 65 s; toda la plata de Santa Lucía son 252 objetos y 2,9 MB. En dinero, la elección no importa.
- **Dónde sí costó:** en corrección y complejidad. Los crawlers trajeron la carrera del READY viejo (PR-026.1), la trampa del esquema (PR-045), 3–4 minutos de espera por corrida y roles con `ALTER`/`DROP` comodín en Lake Formation (por eso Uruguay tiene base propia, D25). El oro tabla por tabla puede mezclar dos semanas.
- **¿Vale la pena repararlo?** El costo de tocar Santa Lucía no está en la factura: corre una vez por semana, así que cada cambio se prueba con un jueves real (que puede chocar con Cloudflare), y Lake Formation castiga los cambios de permisos. No reescribirlo a la manera de Uruguay; solo arreglos puntuales.
- **Para la entrevista:** la v1 usó el patrón estándar, medí dónde dolía y la v2 cambió solo eso. Lo que no cambió, como CTAS, también se defiende.

### Diagrama: herramientas y flujo de cada país

Flechas sólidas: el orden de los pasos dentro de cada máquina de estados. Punteadas: datos que se leen o escriben, y alertas. Naranja es Lambda, violeta Glue, azul Athena, verde S3 y el catálogo, rosa Step Functions y rojo las alertas. Las cajas de S3 de cada país son prefijos del mismo bucket de datos.

```mermaid
flowchart TB
  subgraph SL["🇬🇹 Santa Lucía · una vez por semana"]
    slTrig["EventBridge Rule<br/>cron en UTC · jueves 18:00"]:::trigger
    slSfn{{"Step Functions<br/>lottery-etl-pipeline-prod"}}:::sfn
    slExt["Lambda extractor<br/>zip + layer"]:::lambda
    slProxy["scrape.do<br/>proxy por Cloudflare"]:::ext
    slGlue["Glue Python Shell<br/>transform · 1 DPU · Python 3.9"]:::glue
    slCrawl["2 Glue Crawlers en Parallel<br/>polling de LastCrawl.MessagePrefix"]:::glue
    slDQ["Glue 5.0 · gate de GX<br/>instala GX desde PyPI"]:::glue
    slGold["Map × 7 tablas · concurrencia 3<br/>Lambda prepare → Athena CTAS<br/>→ Lambda promote → retire<br/>cada tabla se publica sola"]:::athena
    slRaw[("S3 raw/")]:::s3
    slSilver[("S3 silver/")]:::s3
    slCat[("Glue Catalog<br/>lottery_santalucia_db<br/>esquema del crawler")]:::cat
    slGoldS3[("S3 gold/")]:::s3

    slTrig --> slSfn --> slExt --> slGlue --> slCrawl --> slDQ --> slGold
    slExt -. HTTP .-> slProxy
    slExt -. escribe .-> slRaw
    slGlue -. Parquet .-> slSilver
    slCrawl -. registra particiones .-> slCat
    slGold -. escribe .-> slGoldS3
  end

  subgraph UY["🇺🇾 Uruguay · todas las noches"]
    uyTrig["EventBridge Scheduler<br/>23:30 America/Montevideo"]:::trigger
    uySfn{{"Step Functions<br/>lottery-uy-pipeline-prod"}}:::sfn
    uyIn["Defaults + CheckInput<br/>dry_run debe ser booleano"]:::sfn
    uyFetch["Lambda fetch<br/>zip · Python 3.12 · HTTP directo"]:::lambda
    uyDdb[("DynamoDB<br/>manifiesto con<br/>escrituras condicionales")]:::ddb
    uySil["Lambda silver<br/>imagen de ECR · pyarrow"]:::lambda
    uyDQ["Glue 5.0 · gate de GX<br/>wheels ya empaquetadas"]:::glue
    uyChoice{"¿dry run?"}:::sfn
    uyDone(["DryRunDone<br/>no escribe nada"]):::sfn
    uyGold["Lambda gold<br/>6 Athena CTAS → cuenta filas<br/>→ swap de las 6 juntas<br/>todo o nada"]:::athena
    uyRaw[("S3 uy/raw/")]:::s3
    uySilS3[("S3 uy/silver/")]:::s3
    uyCat[("Glue Catalog · lottery_uy_db<br/>tablas en Terraform<br/>particiones proyectadas · sin crawler")]:::cat
    uyGoldS3[("S3 uy/gold/")]:::s3

    uyTrig --> uySfn --> uyIn --> uyFetch --> uySil --> uyDQ --> uyChoice
    uyChoice -- sí --> uyDone
    uyChoice -- no --> uyGold
    uyFetch -. estado de cada key .-> uyDdb
    uySil -. años pendientes .-> uyDdb
    uyFetch -. escribe .-> uyRaw
    uySil -. Parquet .-> uySilS3
    uyCat -. proyecta sobre .-> uySilS3
    uyGold -. escribe .-> uyGoldS3
  end

  subgraph SH["Compartido"]
    cw["CloudWatch<br/>14 alarmas · 9 SL + 5 UY"]:::alert
    sns["SNS loteria-alerts-prod<br/>→ correo"]:::alert
  end

  slDQ -. falla: publica directo .-> sns
  slSfn -. ejecución fallida .-> cw
  uySfn -. falla · dead-man · EMF .-> cw
  cw --> sns

  classDef trigger fill:#fde68a,stroke:#b45309,color:#000
  classDef sfn fill:#fbcfe8,stroke:#be185d,color:#000
  classDef lambda fill:#fed7aa,stroke:#c2410c,color:#000
  classDef glue fill:#ddd6fe,stroke:#6d28d9,color:#000
  classDef athena fill:#bfdbfe,stroke:#1d4ed8,color:#000
  classDef s3 fill:#bbf7d0,stroke:#15803d,color:#000
  classDef cat fill:#d1fae5,stroke:#047857,color:#000
  classDef ddb fill:#c7d2fe,stroke:#4338ca,color:#000
  classDef alert fill:#fecaca,stroke:#b91c1c,color:#000
  classDef ext fill:#e5e7eb,stroke:#4b5563,color:#000
```

- **Dónde se ven las diferencias:** el disparador (regla en UTC contra Scheduler con zona horaria), el transform (Glue Python Shell contra Lambda), el registro de la plata (crawlers con polling contra particiones proyectadas, sin paso de crawler) y la publicación del oro (tabla por tabla contra las seis juntas). El motor del oro es el mismo: Athena CTAS. Solo Uruguay tiene manifiesto en DynamoDB y dry run.

### Pendientes de la parada

- **Orden propuesto para Santa Lucía:** (1) el oro todo o nada, porque es el único defecto que puede servir datos incorrectos sin que nadie se entere, y la lógica ya está probada en `sorteos.core.gold`; (2) medir particiones proyectadas en lugar de crawlers (pendiente 2a de la Parada 3): si se puede, se van los crawlers, el polling y sus permisos; (3) dejar Glue Python Shell, porque pasarlo a Lambda ahorra centavos y 15 segundos.

## Parada 8 — Observabilidad (2026-12-01)

### ¿Qué alarmas tenemos para las dos loterías?

**Respuesta corta:** "14 alarmas de CloudWatch, 9 de Santa Lucía y 5 de Uruguay, todas al mismo tópico SNS `loteria-alerts-prod`, que llega a mi correo. Unas avisan cuando algo falla y otras cuando la corrida sale verde pero algo está mal: no corrió, falta un sorteo o hay filas en cuarentena."

**Santa Lucía (9)**, en `terraform/modules/observability/alarms.tf`:

| Alarma | Qué mira | Qué significa |
|---|---|---|
| `loteria-sfn-execution-failed-prod` | `AWS/States` ExecutionsFailed | la ejecución falló |
| `loteria-sfn-no-success-7d-prod` | `AWS/States` ExecutionsSucceeded, 7 días | dead-man: ninguna corrida exitosa |
| `loteria-extractor-errors-prod` | `AWS/Lambda` Errors | falló la Lambda extractor |
| `loteria-glue-transform-failed-prod` | `AWS/States` ServiceIntegrationsFailed | falló el job de transform |
| `loteria-crawler-start-failed-prod` | `AWS/States` ServiceIntegrationsFailed | un crawler de plata no pudo arrancar |
| `loteria-scrapedo-failed-prod` | `Loteria/Pipeline` ScraperHttpErrors | scrape.do respondió algo distinto de 200 (401, 402, 429 o 5xx) |
| `loteria-quarantined-unrecognised-prod` | filtro de métrica sobre los logs de Glue | el parser mandó a cuarentena líneas que no reconoce; la corrida sale verde |
| `loteria-quarantine-write-failed-prod` | filtro de métrica sobre los logs de Glue | no se pudo escribir en `quarantine/` |
| `loteria-gold-retention-failed-prod` | filtro de métrica sobre los logs del gold-purge | `RetireGold` falló; el `Catch` se lo traga, así que solo el log lo ve |

**Uruguay (5)**, en `terraform/uy/alarms.tf` y `terraform/uy/pipeline.tf` (runbook: `docs/runbooks/UY-045-alarmas.md`):

| Alarma | Qué mira | Sin dato |
|---|---|---|
| `lottery-uy-pipeline-prod-failed` | ExecutionsFailed + ExecutionsTimedOut | no alarma |
| `lottery-uy-pipeline-prod-no-success-2d` | ExecutionsSucceeded, 2 días (dead-man) | **sí alarma** |
| `lottery-uy-open-draw-gaps-prod` | EMF `OpenDrawGaps` ≥ 1 en 26 h | no alarma |
| `lottery-uy-silver-quarantine-prod` | EMF `SilverQuarantineRows` ≥ 1 en 26 h | no alarma |
| `lottery-uy-fetch-errors-prod` (el canario de UY) | EMF `FetchErrors` ≥ 1 en 26 h | no alarma |

- **Además de las 14:** la regla de EventBridge `loteria-crawler-failed-prod` avisa a SNS cuando un crawl termina `Failed` (`startCrawler` no espera al crawl, así que ninguna alarma lo ve); el gate de GX de Santa Lucía publica en SNS desde la máquina; y el **canario de GitHub Actions** (`.github/workflows/scraper-canary.yml`) corre los miércoles, un día antes del pipeline, comprueba que el sitio de Guatemala siga teniendo la forma que espera el extractor y abre un issue si no.
- **Pulso o estado:** las de "falló" vuelven a `OK` solas, así que la señal es el correo. Las tres EMF de Uruguay son de estado: quedan en `ALARM` hasta que una noche publique 0.

### ¿Qué es un widget y cuáles tenemos?

**Respuesta corta:** "Un widget es un panel de un dashboard de CloudWatch: un gráfico, un número, un texto o una consulta de logs. Hay un solo dashboard, `loteria-pipeline-prod`, y es de Santa Lucía, con 17 widgets. Uruguay no tiene dashboard: se vigila con sus alarmas y su runbook."

| Grupo | Widgets |
|---|---|
| Texto | la cabecera: el ritmo de las corridas y qué mirar primero |
| Ejecuciones | corridas por día (exitosas, fallidas, abortadas, vencidas) · duración por corrida · últimos 28 días (cuentas, p50 y p90) |
| Por paso | fallas por integración (Lambda, Glue, crawlers, Athena) · duración promedio de cada una |
| Lambdas | extractor: invocaciones, errores y throttles · extractor: duración promedio, p95 y máxima · gold-purge (7 llamadas por corrida) |
| Athena (`lottery-wg`) | bytes escaneados · tiempos de motor, cola y planificación · resultado de las consultas |
| Proxy | códigos de respuesta de scrape.do (un `SEARCH` por `StatusCode`) más la serie de la alarma |
| El activo | objetos por capa · bytes por capa (los publica `object-count`) |
| Logs | Logs Insights: últimas líneas estructuradas del transform · errores y tracebacks |

### ¿Qué es el dead-man y qué pasa con las alarmas cuando no hay dato?

**Respuesta corta:** "El dead-man es una alarma que suena cuando falta la señal de que todo anda bien, como el pedal del maquinista de tren. Mira `ExecutionsSucceeded`, que un día sin corridas no publica 0: no publica nada. Por eso el dead-man trata la falta de dato como falla (`breaching`), y las alarmas de falla la tratan como 'todo bien' (`notBreaching`)."

- **Con el valor por defecto (`missing`)** el dead-man nunca sonaría: justo el caso que busca no produce dato.
- **Santa Lucía, 7 días:** el roadmap pedía 8, pero CloudWatch no acepta una ventana de más de 7 días (`period × evaluation_periods ≤ 604.800 s`). Con una corrida semanal hay exactamente una exitosa en cualquier ventana de 7 días, así que no da falsos positivos. Si se pierde un jueves, suena unas 6 horas después.
- **Uruguay, 2 días:** dos cubetas diarias sin éxito. Una sola puede quedar vacía en una noche normal, porque su borde (medianoche UTC) cae cerca de la corrida (02:30 UTC); dos seguidas, no.
- **Las métricas EMF de Uruguay publican un 0 cada noche real:** ese 0 separa "todo bien" de "no corrió". La noche que no corrió es asunto del dead-man.

### ¿Por qué el dead-man no mira cada hora, ni cada 6, ni cada 24?

**Respuesta corta:** "El dead-man de Uruguay sí mira cubetas de 24 horas: dos cubetas diarias. Lo que va por hora son las otras alarmas de Uruguay. CloudWatch evalúa toda alarma cada minuto, más o menos; el `period` no dice cada cuánto se revisa, sino de qué tamaño es cada cubeta de datos."

| Alarma | Cubeta | Cuántas mira | Por qué |
|---|---|---|---|
| dead-man de UY | 24 h | 2, las dos vacías | una sola cubeta podría quedar vacía en una noche normal |
| dead-man de SL | 24 h | 7, las siete vacías | el tope de CloudWatch es 7 días |
| las 3 EMF de UY | 1 h | 26, basta una en ≥ 1 | el dato llega una vez por noche; 26 h lo mantienen a la vista hasta que llega el siguiente |
| `failed` de UY | 1 h | 1 | es un pulso: la señal es el correo |

- **Por qué hora y no 24 h en las EMF:** con cubetas de 1 hora, una noche limpia apaga la alarma unas dos horas después (lo dice el comentario de `terraform/uy/alarms.tf`). Con cubetas de 24 h, la alarma se movería al ritmo de la cubeta diaria, alineada a la medianoche UTC y no a la corrida. Cubetas de 6 h también funcionarían; la hora da más resolución al mismo precio, porque una alarma se cobra por alarma, no por cubeta.

### ¿Qué son las métricas EMF y qué es PutMetricData?

**Respuesta corta:** "`PutMetricData` es la API de CloudWatch para publicar una métrica propia: una llamada de red con su permiso IAM, que se cobra y puede fallar. EMF (Embedded Metric Format) es imprimir una línea JSON con un bloque `_aws` en el log de la Lambda; CloudWatch Logs la lee y la convierte en métrica sola."

- **Santa Lucía usa `PutMetricData`** en los códigos de scrape.do (`src/loteria/common/metrics.py`) y en `object-count`, y **filtros de métrica** sobre los logs para tres alarmas (cuentan un texto como `GOLD_RETENTION_FAILED`).
- **Uruguay usa EMF** (`src/sorteos/core/metrics.py`, namespace `Loteria/UY`): fetch publica `FetchRequests` y `FetchErrors`; silver, `OpenDrawGaps` y `SilverQuarantineRows`. Un dry run no publica nada.
- **Detalle:** la línea se escribe con `print()` y no con `logging`, porque el handler de logging de Lambda le antepone el nivel y el request id, y CloudWatch ya no la reconoce.

### ¿Qué es `lottery-object-count-prod` y para qué sirve?

**Respuesta corta:** "Una Lambda que corre cada hora, cuenta los objetos y los bytes de `raw/`, `silver/` y `gold/` y los publica en `Loteria/Pipeline` con la dimensión `Layer`. Todas las otras métricas miden la ejecución; esta mide el activo. Una corrida verde que no agregó nada solo se ve como una línea plana en `raw/`."

- **Por qué hace falta:** las métricas gratis de S3 (`NumberOfObjects`) son por bucket, no por prefijo, y las tres capas viven en el mismo bucket.
- **Por qué cada hora:** el repo no lo justifica. Es barato (3 LIST por corrida, menos de un centavo al mes), pero para un pipeline semanal una vez al día alcanzaría.
- Runbook: `docs/runbooks/PR-027-object-count.md`.

### ¿Por qué `object-count` solo cuenta los prefijos de Santa Lucía?

**Respuesta corta:** "Porque se construyó en PR-027, antes de que Uruguay estuviera en la nube, y lee una lista fija de prefijos (`LAYER_PREFIXES = raw/,silver/,gold/`). Uruguay vive en `uy/raw/`, `uy/silver/` y `uy/gold/`, fuera de esos prefijos a propósito (D24): así ninguna pieza de Santa Lucía que lista un prefijo entero toca los ~21.000 objetos de Uruguay."

- **La regla de la Fase 5:** ningún recurso de Santa Lucía cambia por Uruguay. Agregar `uy/` a la Lambda era tocar Santa Lucía.
- **Uruguay mide su activo de otra forma:** el manifiesto en DynamoDB y `draw_gaps`, que compara contra los sorteos esperados. Eso dice más que contar objetos: un hueco `open` es un sorteo concreto que falta.
- **Agregarlo sería fácil:** sumar los tres prefijos de `uy/` a `LAYER_PREFIXES`. Con ~21.000 objetos son unas 22 LIST por hora, centavos al mes.

### ¿Cómo te enteras de que el pipeline no corrió, si no hubo error?

**Respuesta corta:** "Con un dead-man: una alarma sobre `ExecutionsSucceeded` que trata la falta de dato como falla. Suena si no hubo ninguna corrida exitosa en 7 días en Guatemala o en 2 días en Uruguay. Cubre el caso en que nada falla porque nada pasó: el schedule apagado, el rol sin permiso o un cron mal escrito. Para 'corrió pero no trajo nada', Uruguay publica un 0 cada noche y Santa Lucía tiene `object-count`, donde se ve como una línea plana."

### ¿Por qué EMF y no PutMetricData?

**Respuesta corta:** "Porque en una Lambda, EMF es solo imprimir una línea: no hay llamada de red, ni permiso IAM, ni dependencia, y no puede romper la corrida que observa. Con `PutMetricData`, un throttle o un permiso faltante se vuelven una excepción; en Santa Lucía tuve que envolverla para que nunca falle. Además la línea queda en el log, así que el número de cada noche se puede buscar en Logs Insights. Santa Lucía usa `PutMetricData` porque se construyó antes, y no lo migré porque funciona."

### ¿Cuántas alarmas falsas tuviste y qué cambiaste por eso?

**Respuesta corta:** "Ninguna. Todas las alertas que recibí fueron reales: casi todas del canario de GitHub Actions, que avisa un día antes cuando el sitio de Guatemala cambia. Las que llegaron de producción fueron un par de veces en que no vi el correo del canario a tiempo y el error llegó al jueves. No se perdió ningún dato: los sorteos de Santa Lucía siguen publicados unos 6 meses en loteria.org.gt (después se pierden para siempre) y Uruguay tiene más de 20 años de registros."

- **El historial del canario:** falló el 2026-09-02, el 2026-09-09 y el 2026-09-23, las veces que cambió el perfil del proxy que acepta Cloudflare. Desde el 2026-09-30, todas sus corridas salieron bien.
- **Lo que sí me dolió fueron los silencios, y cada uno cambió el diseño:**
  1. La carrera de los crawlers (PR-026.1): corrida verde, oro sin el último sorteo. Se arregló con el polling de `MessagePrefix`.
  2. `startCrawler` no espera al crawl, así que un crawl fallido no se veía. Se agregó la regla de EventBridge.
  3. La cuarentena de Uruguay (UY-045): la Lambda silver respondía `ok: false`, pero nadie lo miraba. De ahí salieron las alarmas EMF.
  4. La Waiting Room de Cloudflare responde 200, así que la alarma de scrape.do no la ve. Sigue siendo un punto ciego; el canario lo cubre en parte.
- **Lo que se diseñó para no tener alarmas falsas:** dead-man de 7 días (uno diario estaría en alarma 6 días de cada 7), dos cubetas en Uruguay en lugar de una, ventana de 26 horas, sin `ok_actions` (cada falla mandaría dos correos) y ningún filtro de métrica sobre `/aws-glue/crawlers`, porque ese grupo de logs es de toda la cuenta.

### Pendientes de la parada

- **Crear el dashboard de Uruguay** con sus widgets: ejecuciones por noche (exitosas, fallidas, vencidas) y duración, duración por paso (fetch, silver, GX, oro), las cuatro métricas EMF (`FetchRequests`, `FetchErrors`, `OpenDrawGaps`, `SilverQuarantineRows`), las Lambdas (invocaciones, errores, duración), Athena de `lottery-uy-wg` y una consulta de Logs Insights sobre los reportes de la noche. Decidir ahí si el activo de Uruguay se mide sumando `uy/` a `object-count` o si alcanza con las métricas EMF.

## Parada 9 — Seguridad e IAM (2026-12-02)

### ¿Qué es Lake Formation?

**Respuesta corta:** "Es una capa de permisos encima del catálogo de Glue. IAM dice 'este rol puede usar Glue y leer este prefijo de S3'; Lake Formation dice 'este rol puede hacer `SELECT` en esta tabla', incluso por columnas. Cuando un prefijo de S3 se registra en Lake Formation, Athena y Glue ya no leen con el `s3:GetObject` del que pregunta: le piden a Lake Formation credenciales temporales solo para esa tabla (credential vending)."

### ¿Por qué una lectura necesita el grant de Lake Formation y el permiso IAM `lakeformation:GetDataAccess`?

**Respuesta corta:** "Porque son dos puertas en la misma llamada. IAM decide si mi rol puede pedirle credenciales a Lake Formation; el grant de Lake Formation decide sobre qué tabla se las da. Con una sola de las dos, la lectura falla."

| Puerta | Qué pregunta | Si falta, el error dice |
|---|---|---|
| IAM: `lakeformation:GetDataAccess` | ¿Este rol puede pedirle credenciales a Lake Formation? | `no identity-based policy allows the lakeformation:… action` |
| Grant de Lake Formation (`SELECT`) | ¿Sobre qué tabla? | `Insufficient Lake Formation permission(s): Required Select on …` |

- La acción IAM no admite recursos, así que va con `Resource = "*"`. Todo el acotamiento por tabla vive en el grant.
- **Antes bastaba con IAM.** En modo híbrido, Lake Formation le da todo al grupo `IAMAllowedPrincipals` y decide IAM. Cambió cuando registramos `silver/` con `aws_lakeformation_resource`: desde ahí, leer plata pasa por credential vending, y en PR-022 todos los CTAS de oro murieron por falta de `GetDataAccess` aunque el grant ya existía. Además, las tablas que creó a mano un principal concreto (los `gold_*` de la consola) quedan gobernadas por Lake Formation aunque estemos en modo híbrido.
- **Cómo leo el error:** si nombra "Lake Formation permission", falta el grant (`modules/lake-formation`); si dice "no identity-based policy allows", falta la acción IAM (`modules/iam`).

### ¿Por qué nunca se usa `ALL` en los grants?

**Respuesta corta:** "Porque Lake Formation guarda `ALL` ya expandido en los seis permisos (`ALTER, DELETE, DESCRIBE, DROP, INSERT, SELECT`). Terraform escribe `["ALL"]`, lee seis, ve una diferencia y reemplaza el grant en cada `apply`: revoca y vuelve a dar acceso, y el plan nunca llega a `No changes`. Enumerar los permisos lo arregla y, de paso, deja escrito qué tiene cada rol."

### ¿Por qué el pipeline corre fuera de la VPC?

**Respuesta corta:** "Porque necesita internet y lo demás no vive en una VPC. Una Lambda fuera de la VPC sale a internet gratis; dentro necesitaría un NAT Gateway, unos $32 al mes por zona más el tráfico, más que todo el resto del proyecto. S3, Glue, Athena, Step Functions y DynamoDB son servicios regionales con endpoints públicos, autenticados con IAM y cifrados con TLS. Y los datos son públicos: la barrera aquí es IAM, no la red."

### ¿Por qué el módulo `network` sigue existiendo con el NAT apagado?

**Respuesta corta:** "Por herencia. Existía para SageMaker Studio, que sí corría dentro de la VPC y llegaba a S3 por el endpoint. PR-052 quitó SageMaker y el módulo se quedó sin consumidores. Con `enable_internet = false` quedan la VPC, las subredes, las tablas de rutas y el endpoint Gateway de S3, que cuestan $0. No lo necesitamos y `roadmap-ml.md` tampoco lo usa, así que se retira (ver pendientes)."

- **Actualización (2026-12-17):** ya no existe. PR-060 (#215) lo retiró: el apply borró los 10 recursos y el plan de después dio `No changes`. Respuesta nueva: "Existió para SageMaker Studio. Cuando SageMaker se fue, quedó sin consumidores, y lo retiré con un plan de 10 destroys después de comprobar que la VPC estaba vacía."

### ¿Qué son bandit y Trivy en el CI?

**Respuesta corta:** "Son jobs del CI (`.github/workflows/ci.yml`), no hooks de pre-commit. Bandit revisa el código Python sin ejecutarlo y bloquea; Trivy revisa la configuración de Terraform y solo reporta a la pestaña Security de GitHub."

- **Bandit** (`python-security`): busca contraseñas en el código, `shell=True`, `/tmp`, `pickle`, etc. Encontró 5 cosas y las 5 eran falsos positivos (el nombre de un secreto confundido con una contraseña, y rutas `/tmp`, que en Lambda y Glue son el único disco escribible). Cada una tiene su `# nosec` con la razón al lado.
- **Trivy** (`tf-security-trivy`): el escáner de Aqua en modo `config` sobre `terraform/`. No bloquea porque nadie ha medido aún cuántos hallazgos da. Va en su propio job porque una versión mal fijada tumbó el job entero y checkov nunca corrió.
- El pre-commit solo tiene ruff, `terraform_fmt`, nbstripout y limpieza de espacios. Ninguno busca tokens filtrados en el historial de git; lo que protege el token es el diseño (nunca está en el código). gitleaks sería el complemento.

### ¿Por qué hay secretos guardados en AWS?

**Respuesta corta:** "Secrets Manager guarda el token de scrape.do, y nada más desde PR-062 (antes guardaba también el bucket de datos). En el código acabaría en un repo público; en variables de entorno de la Lambda se vería en la consola. En Secrets Manager se rota sin volver a desplegar, y así lo roté el 2026-11-26. La política IAM está acotada a ese único secreto. El fetch de Uruguay no tiene acceso a ningún secreto."

### ¿Qué es Checkov?

**Respuesta corta:** "Un analizador estático de infraestructura como código: lee el Terraform y lo compara con cientos de reglas, por ejemplo 'este bucket no usa una llave KMS propia'. En el CI bloquea, pero con baseline: `terraform/.checkov.baseline` guarda los hallazgos aceptados cuando se creó el job y solo falla con hallazgos nuevos. Es un trinquete, igual que la cobertura mínima."

### Preguntas de jurado

#### ¿Qué puede hacer un atacante que robe el rol de la Lambda de fetch?

**Respuesta corta:** "Poco, y nada irreversible. Puede leer y escribir el bronce de Uruguay (`uy/raw/`) y el manifiesto de DynamoDB, y escribir en su propio log. No puede borrar (no tiene `DeleteObject` ni `DeleteItem`, y el Deny del bucket se lo negaría igual), no ve plata, oro ni Santa Lucía, no lee el token de scrape.do y no toca IAM."

- **El riesgo real es la integridad, no la confidencialidad**, porque los datos son públicos: sobrescribir el bronce con resultados falsos, o marcar días en el manifiesto como ya descargados para que nunca se vuelvan a pedir.
- **Lo que lo limita:** el bucket tiene versionado y guarda una versión anterior para siempre (el bronce original se recupera); el manifiesto tiene PITR y protección contra borrado; el gate de Great Expectations frena datos con forma o rango absurdos antes del oro.
- **Lo que no cubre:** un resultado falso pero plausible pasaría el gate, y no hay tope para llenar `uy/raw/` de basura y subir la factura.

#### ¿Por qué no hay KMS propio en los buckets?

**Respuesta corta:** "Porque SSE-S3 ya cifra en reposo con AES-256 y los datos son públicos. Una llave propia cuesta $1 al mes más las llamadas, agrega una tercera puerta de permisos encima de IAM y Lake Formation, y si la llave se borra o su política queda mal, los datos se pierden. Está aceptado a propósito en el baseline de checkov (`CKV_AWS_145`) y escrito en el `checkov:skip` del manifiesto."

- Una llave propia compra control de acceso separado del de S3, auditoría de cada descifrado y poder destruir los datos borrando la llave. La pondría el día que haya datos personales (por eso `DET_INVALIDAS` nunca se descarga) o un requisito de cumplimiento.

#### ¿Por qué no separaste dev y prod en dos cuentas?

**Respuesta corta:** "Porque dos cuentas es el mejor diseño, pero lo dejé para cuando haya razón para pagarlo (`DoD.md` §4, roadmap L1). El foco del proyecto es calidad de datos y MLOps, soy una sola persona y los datos son públicos. En su lugar: `terraform plan` antes de cada `apply`, `validate` y checkov en el CI, tests con moto, dry runs en la nube, corridas locales y el canary."

- **La debilidad honesta:** los cambios de permisos se prueban en prod. PR-042.1 necesitó tres arreglos en una noche porque un permiso no se ve hasta que una corrida real lo usa; una cuenta dev lo habría atrapado antes.
- **Qué la haría necesaria:** una segunda persona, datos personales, o querer medir aparte el costo del entrenamiento de ML.

### Pendientes de la parada

- ~~**Retirar el módulo `network`.**~~ **Hecho el 2026-12-17 (PR-060, #215).** No tiene consumidores desde PR-052 (se fue SageMaker) y cuesta $0, pero es infraestructura que nadie usa y que hay que explicar. PR chico: quitar `module "network"`, sus variables (`enable_internet`, zonas) y el módulo; el plan debería mostrar solo destroys de la VPC, subredes, tablas de rutas, asociaciones y el endpoint de S3. Marcar `vpc-separation.md` como histórico o borrarlo.
- ~~**Sacar el bucket de datos de Secrets Manager.**~~ **Hecho el 2026-12-18 (PR-062, #218).** Un nombre de bucket no es un secreto, y Terraform ya lo pasa como `PARTITIONED_BUCKET` (variable de entorno de la Lambda, argumento de los jobs de Glue). El extractor lo ignora y lee el secreto; el transformer lo usa como respaldo. Al pasarlos a la variable, el rol de Glue del transformer pierde `secretsmanager:GetSecretValue`: hoy puede leer el token de scrape.do sin necesitarlo, porque el secreto es un solo JSON. Orden: (1) PR de código + Terraform, (2) desplegar y ver una corrida verde del jueves, (3) yo borro a mano del JSON la clave del bucket y la del bucket simple ya retirado. Si borro la clave antes de desplegar, el extractor actual se cae.

## Parada 10 — Terraform (2026-12-02)

### ¿Por qué el estado vive en S3 con un lock en DynamoDB?

**Respuesta corta:** "Porque el estado es el archivo donde Terraform anota qué recurso de AWS corresponde a cada bloque del código, y no puede depender de una máquina. El estado viejo vivía en mi laptop, estaba en `.gitignore` y se perdió al cambiar de máquina: en PR-004 hubo que reconstruirlo con `terraform import`, 62 recursos. En S3 tiene versionado (puedo volver a la versión anterior), cifrado, acceso público bloqueado y `prevent_destroy`."

- **El lock** es un candado. Antes de tocar el estado, Terraform escribe una fila en la tabla `loteria-tf-locks` (quién, desde cuándo, qué operación). Si otro proceso corre `plan` o `apply` sobre el mismo estado, encuentra la fila y se detiene con `Error acquiring the state lock`. Al terminar, la borra. Así dos procesos no escriben el mismo archivo a la vez.
- Desde Terraform 1.10 el backend S3 puede guardar el candado en el mismo bucket (`use_lockfile = true`) y `dynamodb_table` quedó obsoleto. La tabla sigue funcionando, pero ya no es la forma recomendada (ver pendientes).

### ¿Por qué se fija `key = main/` y por qué Uruguay nunca se inicializa con `../backend.hcl`?

**Respuesta corta:** "La `key` es la ruta del archivo de estado dentro del bucket: un bucket, un archivo por stack (`main/` para Santa Lucía, `uy/` para Uruguay), y cada stack solo ve el suyo. `../backend.hcl` es la configuración de Santa Lucía y trae `key = main/...`. Lo que pasa por `-backend-config` reemplaza al `backend.tf`, así que Uruguay abriría el estado de Santa Lucía, vería decenas de recursos que no están en su código y planearía destruirlos todos."

- `make uy-tf-init` se niega si `terraform/uy/backend.hcl` contiene `main/` y pasa `key=uy/terraform.tfstate` al final, porque en Terraform gana el último.
- `make uy-tf-plan` se niega si el plan destruye o reemplaza algo: ese stack solo agrega.

### ¿Qué es bootstrap y por qué tiene su propio estado local?

**Respuesta corta:** "Bootstrap es el stack chiquito que crea el bucket del estado y la tabla del lock; se corre una vez por cuenta. Su estado es local por el huevo y la gallina: no puede guardarse en un bucket que él mismo crea."

- **La parte honesta:** ese archivo local tiene el mismo riesgo que el estado que ya perdí: está solo en mi laptop, en `.gitignore`, sin copia. Perderlo cuesta poco (son 2 recursos con `prevent_destroy`; `make bootstrap` fallaría sin romper nada y se arregla importando esos 2), pero se puede evitar (ver pendientes).
- **Actualización (2026-12-18):** ya no es local. PR-064 (#222) lo movió al bucket, con la key `bootstrap/terraform.tfstate`. Respuesta nueva: "Su state vive en el mismo bucket que él crea. Solo la primera corrida en una cuenta nueva es local, porque el bucket todavía no existe: se aplica local y después se migra con `-migrate-state`."

### ¿Qué son los "data sources diferidos"?

**Respuesta corta:** "Es el cambio fantasma de `gold_purge`. Un data source es un bloque `data` que lee algo en vez de crearlo, como el zip de la Lambda de oro y su hash, y normalmente se lee en el `plan`. Pero `module.orchestration` tiene `depends_on = [module.iam]`, y si un módulo depende de otro con cambios pendientes, sus data sources se difieren al `apply`. Entonces, cada PR que agrega algo a `module.iam` deja el hash como `(known after apply)` y el plan muestra una actualización de `gold_purge` que nadie pidió."

- En el `apply` el hash sale igual y Terraform no toca la Lambda: el 2026-08-09 el plan dijo 3 cambios, el `apply` hizo 2 y `gold_purge` conservó su `CodeSha256`. El plan exagera; el número real es el del `apply`.
- **La lección:** no todo lo que dice un plan es real. Se comprueba comparando el hash del zip local con el `CodeSha256` desplegado.

### Preguntas de jurado

#### ¿Por qué dos stacks y no uno?

**Respuesta corta:** "Para que un error en uno no pueda tocar el otro. Uruguay se construyó con un `apply` casi diario mientras Santa Lucía corría en producción cada jueves. Con estados separados, el peor plan de Uruguay no puede destruir nada de Santa Lucía porque ni lo ve, y además `uy-tf-plan` rechaza cualquier destroy o replace. Los planes también son más chicos y rápidos."

- **El costo:** el bucket de datos lo maneja Santa Lucía y Uruguay lo lee por nombre con un data source. La dependencia va en un solo sentido.
- No son workspaces: un workspace es el mismo código con otro estado; aquí son dos códigos distintos.

#### ¿Qué pasa si dos personas corren `apply` al mismo tiempo?

**Respuesta corta:** "La segunda se detiene: el lock la frena con `Error acquiring the state lock` y le dice quién lo tiene y desde cuándo. El lock es por archivo de estado, así que Santa Lucía y Uruguay sí pueden correr a la vez."

- Si un proceso muere, el candado se queda. Se libera con `terraform force-unlock <ID>`, solo después de confirmar que nadie está corriendo nada.
- `make uy-deploy` aplica el plan guardado; si el estado cambió desde ese plan, Terraform se niega (`Saved plan is stale`).
- El lock solo protege el estado: no impide que alguien cambie algo en la consola mientras corre un `apply`.

#### ¿Cómo sabes que nadie cambió algo a mano en la consola?

**Respuesta corta:** "Cada `terraform plan` compara el código con lo que hay en AWS, y por eso el criterio de cada PR es `No changes`. Si alguien cambió un recurso manejado por Terraform, el siguiente plan lo muestra; así aparecieron los grants de Lake Formation dados a mano por consola."

- **Límite 1:** el plan solo mira recursos que están en el estado y atributos que el código declara. Lo creado a mano fuera de Terraform no aparece nunca; por eso hay una lista de cosas conocidas sin Terraform (los crawlers de `processed/`, las vistas de Athena).
- **Límite 2:** solo se revisa cuando alguien corre `plan`. No hay detección automática entre planes porque el CI no tiene credenciales de AWS a propósito. Para saber quién hizo qué, está el historial de CloudTrail (90 días).
- **Mejora posible:** un plan programado con `-detailed-exitcode` desde un rol de solo lectura vía OIDC. Choca con la decisión de que el CI no toque AWS.

### Pendientes de la parada

- ~~**(a) Mover el lock de DynamoDB al bucket del estado (`use_lockfile = true`) y retirar la tabla `loteria-tf-locks`.**~~ **Hecho el 2026-12-21 (PR-061: #217, #231 y #233).** `dynamodb_table` está obsoleto desde Terraform 1.10 y usamos 1.15.7. Orden seguro, un paso por `apply`:
  1. En `terraform/backend.tf` y `terraform/uy/backend.tf`, agregar `use_lockfile = true` **sin quitar** `dynamodb_table`: durante la transición Terraform toma los dos candados, así que nadie con una configuración vieja puede colarse. Subir `required_version` a `>= 1.10` en los dos stacks y correr `terraform init -reconfigure`.
  2. Cuando los dos stacks ya corrieron así, quitar `dynamodb_table` de los dos `backend.tf` y de `backend.hcl.example`.
  3. Quitar `aws_dynamodb_table.tf_locks` de bootstrap (no tiene `prevent_destroy`) y aplicar: se borra la tabla.
  - **A revisar antes:** el candado es un archivo `<key>.tflock` junto al estado, y el bucket tiene versionado, así que cada `plan` deja una versión vieja y un delete marker. Son bytes, pero conviene una regla de ciclo de vida que expire las versiones viejas de `*.tflock` (no las del estado).
- ~~**(b) Mover el estado de bootstrap al bucket que él mismo creó.**~~ **Hecho el 2026-12-18 (PR-064, #222), antes de (a) por decisión mía.** Agregar a `terraform/bootstrap/` un `backend "s3"` con su propia key (por ejemplo `bootstrap/terraform.tfstate`) y `use_lockfile = true`, y correr `terraform init -migrate-state`. Así deja de existir un estado que vive solo en mi laptop. Hacerlo **después de (a)**, para que bootstrap ya no maneje la tabla. El riesgo que queda: si se perdiera el bucket, se pierde también el estado de bootstrap, pero el bucket tiene `prevent_destroy` y versionado, y en el peor caso son 2 recursos que se importan.

## Parada 11 — Empaquetado y contenedores (2026-12-06)

### ¿Qué son los locks de `requirements/` y qué versiones están fijadas?

**Respuesta corta:** "El `.txt` es lo que pido (las dependencias directas); el `.lock` lo genera `pip-compile --generate-hashes` y fija **todas**, también las transitivas, con versión exacta y hash. Antes `extractor.txt` fijaba solo bs4 y requests y dejaba flotar 6 transitivas; como `make build` corre antes de cada `plan`, el 2026-09-20 salió idna 3.20 y el plan de un PR que no tocaba la layer quiso reemplazarla. Con el lock, la layer solo cambia cuando alguien corre `make lock`."

- Los hashes además protegen: `pip --require-hashes` no instala un archivo que no coincida.
- `extractor.lock` (layer de SL): beautifulsoup4 4.15.0, requests 2.34.2, urllib3 2.8.0, idna 3.20, certifi, charset-normalizer, soupsieve, typing-extensions.
- `uy-fetch.lock`: lo mismo + pyyaml 6.0.3 y tzdata (con `-c extractor.lock` para compartir versiones).
- `uy-silver.lock` (imagen ECR): lo anterior + pyarrow 25.0.0, pdfplumber, pdfminer.six, pypdfium2, pillow, cryptography.
- `uy-dq.lock` (zip de wheels): great-expectations 1.20.0, scipy, pydantic… solo lo que Glue 5.0 no trae. `glue-5.0-base.txt` lista lo que Glue 5.0 ya trae (pandas 2.2.2, numpy 1.26.4, pyarrow 17.0.0).
- `glue.txt` y `dq.txt` no son locks, son registros: nada se construye desde ellos. Por eso Dependabot los excluye.

### ¿Qué es la imagen de ECR y por qué sus tags son inmutables?

**Respuesta corta:** "ECR es el registro de imágenes Docker de AWS. La Lambda de plata de Uruguay va como imagen porque sus dependencias pesan 222 MB (pyarrow solo 156) y el límite de un zip es 250 MB contando layers; una imagen admite 10 GB. Tag inmutable significa que ECR no deja subir dos veces el mismo tag: un tag siempre nombra los mismos bytes, nadie puede cambiar lo que corre sin cambiar el nombre, y la versión de ayer sigue existiendo para volver a ella."

- La base `public.ecr.aws/lambda/python:3.12` va fijada por **digest**, no por tag, porque el tag de AWS se mueve cada semana.
- El tag es `s-<16 hex>`, un hash de las entradas (Dockerfile, lock, código), porque `docker build` no da el mismo digest dos veces. Mismo código → mismo tag → no se sube nada y el plan da `No changes`. Terraform rechaza `latest`.
- ECR guarda las 5 imágenes más recientes y escanea cada push (escaneo básico, gratis).

### ¿Qué son las wheels del job de GX?

**Respuesta corta:** "Una wheel (`.whl`) es un paquete de Python ya construido: un zip listo para copiar, sin compilar nada. El job de GX de Uruguay recibe un solo zip con todas sus wheels y Glue lo instala con `--no-index --no-deps`: sin PyPI y sin resolver dependencias. Arranca en menos de un minuto; instalando GX desde PyPI tardaba unos 21 de los 30 minutos del timeout."

- `--no-deps` es obligatorio: el instalador de Glue no ve como instalados sus propios módulos base y sin él falla con "No matching distribution found for packaging".
- El zip es byte-idéntico en cada build y el CI lo comprueba.

### Preguntas de jurado

#### ¿Por qué una layer para el extractor y una imagen para la plata de Uruguay?

**Respuesta corta:** "Por tamaño. El extractor tiene 2 dependencias chicas que caben en un zip, y en una layer no se resuben con cada cambio de código. La plata de Uruguay tiene 222 MB, a 28 del límite, y la layer no ayuda porque cuenta dentro del límite. Zip + layer mientras quepa; imagen cuando no."

- El precio de la imagen: un repo ECR, un build de Docker y un arranque en frío algo mayor, que da igual en un job nocturno.

#### ¿Cómo vuelves a la versión de ayer de una Lambda?

**Respuesta corta:** "Con git: revierto el commit, `make build` y `make deploy`. Como el build es reproducible, salen exactamente los bytes de ayer. En Uruguay es más rápido: cambio `silver_image_tag` al tag anterior y aplico, porque ECR guarda 5 imágenes inmutables."

- No uso versiones publicadas ni alias de Lambda, así que no hay un `:N` al que apuntar.
- Para una urgencia en el extractor, el bucket de código está versionado (90 días) y puedo apuntar la función a la versión anterior del zip. Eso es drift: el siguiente `apply` lo deshace, así que igual hago el revert.

#### ¿Qué pasa si PyPI se cae el día del deploy?

**Respuesta corta:** "El build falla y no se despliega nada: lo que corre en AWS sigue intacto porque los artefactos ya viven en S3 y ECR. Falla cerrado. Al correr, ninguna Lambda ni el job de Uruguay tocan PyPI. La excepción es el job DQ de Santa Lucía, que todavía instala GX desde PyPI en cada corrida (ver pendientes)."

- Si la imagen de Uruguay no cambió, su tag ya está en ECR y no hace falta reconstruirla.

### Pendientes de la parada

- **El job DQ de Santa Lucía instala `great-expectations==1.20.0` desde PyPI en cada corrida** (`--additional-python-modules` en `terraform/modules/etl-glue/main.tf`). Si PyPI se cae un jueves, el gate falla, `NotifyDQFailure` manda una falsa alarma de calidad y oro no se publica esa semana. Arreglo ya probado en Uruguay: un `.gluewheels.zip` con `--no-index --no-deps`.

## Parada 12 — CI/CD y calidad del código (2026-12-06)

### ¿Por qué ningún cambio llega a master sin pasar lint, y qué es lint?

**Respuesta corta:** "Lint es análisis estático: revisa el código sin ejecutarlo buscando errores probables (imports sin usar, nombres sin definir) y estilo. Aquí son `ruff check`, `ruff format --check` y `terraform fmt -check`. No llega nada a master sin pasarlo porque lo impone GitHub: master rechaza el push directo y exige un PR con 7 checks obligatorios en verde."

- Los 7: lint, test, build reproducible, `terraform validate` (terraform y bootstrap), checkov y bandit.
- Ruff va fijado a la misma versión que pre-commit, para que local y CI digan lo mismo.
- **Ojo:** los jobs de Uruguay corren pero no son obligatorios (ver pendientes).

### ¿Qué son checkov, Trivy y Bandit?

**Respuesta corta:** "No son lint, son escáneres de seguridad estáticos. Checkov y Trivy revisan el Terraform buscando malas configuraciones; Bandit revisa el código Python buscando patrones inseguros."

- **checkov** bloquea, pero con baseline: los 71 hallazgos del primer día están aceptados y solo fallan los nuevos.
- **Trivy** (sucesor de tfsec) no bloquea: sube sus hallazgos a la pestaña Security. Va en su propio job porque una vez un tag mal fijado de Trivy impidió que corriera checkov.
- **Bandit** bloquea sin baseline; sus 5 falsos positivos tienen `# nosec` con la razón.

### ¿Qué job corre solo en master y por qué?

**Respuesta corta:** "`build-artifacts`. Corre `make build` y guarda los artefactos de Santa Lucía de cada commit de master. En un PR se tirarían; en master sirven para que los bytes que pasaron CI sean los que se pueden desplegar."

### Preguntas de jurado

#### ¿Por qué no hay CD?

**Respuesta corta:** "Porque desplegar necesita credenciales casi de admin, y no las quiero en un repo público que corre Actions de terceros. Además no hay staging: CD iría directo a producción, y aquí los `apply` fallan en sitios que un test no ve (Lake Formation, el Deny del bucket), así que leo el plan antes de aplicar."

- Hay pasos fuera de Terraform: el push de la imagen, el stack de Uruguay aparte, la edición manual del secreto.
- Lo que sí garantiza el CI: el build es reproducible, así que mi laptop produce los mismos bytes que el CI verificó.
- **Siguiente paso posible:** OIDC con un rol limitado, plan comentado en el PR y `apply` con aprobación manual.

#### ¿Qué te da el 98 % de cobertura y qué no?

**Respuesta corta:** "Me da que casi cada línea del código se ejecutó en algún test y que la cifra no puede bajar. No me da que los asserts sean buenos, ni que AWS real funcione: moto simula S3, DynamoDB y Glue, pero no los permisos, ni el SQL de Athena, ni el runtime de Glue."

- Es cobertura de líneas, no de ramas.
- Ejemplos reales que ningún test vio: los 3 arreglos de permisos del swap de oro y el import roto de pyarrow (#157).
- Que la fuente cambie lo cubre el canario, no los tests.

#### ¿Cómo sabes que una dependencia nueva no trae una vulnerabilidad?

**Respuesta corta:** "Nada entra sin un `make lock` visible en el diff, los hashes impiden instalar un archivo alterado, Dependabot revisa cada semana, ECR escanea la imagen y las Actions van fijadas por SHA. Pero hay un hueco: el grafo de dependencias de GitHub no lee los `.lock`, así que las transitivas que sí despliego (urllib3 2.8.0, idna 3.20) no las vigila nadie."

### Pendientes de la parada

- **Hacer obligatorios los checks de Uruguay:** `terraform validate (terraform/uy)`, `uy dq` y `uy silver` corren, pero un rojo ahí no bloquea el merge.
- **Escanear los `.lock` en CI** (por ejemplo `pip-audit -r requirements/<x>.lock`): Dependabot no los ve.

## Parada 13 — Costos (2026-12-06)

### Preguntas de jurado

#### ¿Cuánto costaría con 10 veces más datos?

**Respuesta corta:** "Casi lo mismo, unos $3 a $4 al mes, porque casi todo es costo fijo: alarmas, secreto, mínimos de facturación. Athena sigue en el mínimo de 10 MiB por consulta (medido: $0,02 al año también a 10×), los crawlers en su mínimo de 10 minutos y el job de GX hace 15 segundos de trabajo real. El primer muro no es AWS sino scrape.do: si 10× significa más juegos o más fuentes, los 175 créditos pasan a unos 1.750 y superan los 1.000 del plan."

#### ¿Qué es lo primero que apagarías para ahorrar y qué perderías?

**Respuesta corta:** "Los crawlers de Santa Lucía ($0,60), cambiándolos por partition projection. Casi no pierdo nada: los esquemas ya viven en Terraform y el crawler no puede evolucionarlos. Las alarmas, que son lo más caro ($1,40), serían lo último: ahorrar un dólar y quedarme ciego no vale la pena."

- Después: Secrets Manager → SSM Parameter Store ($0,40 → $0; pierdo la rotación gestionada, que no uso) y el job nocturno de GX de Uruguay solo las noches con datos nuevos (pierdo revalidar todo cada noche).
- Son estimaciones con precios públicos; falta compararlas con Cost Explorer.

### Pendientes de la parada

- **SSM Parameter Store frente a Secrets Manager: migrado a SSM el 2026-12-24 (PR-070); falta borrar el secreto** (anotado el 2026-12-21, analizado y decidido el mismo día). Desde PR-062 el secreto guarda solo el token de scrape.do, así que el cambio es chico. Lo que comprobé:
  - **Costo:** Secrets Manager cobra $0,40 al mes por secreto más $0,05 por cada 10.000 llamadas. Un parámetro `SecureString` del nivel estándar de SSM no cobra por guardarse ni por leerse (con el throughput estándar), y la llave administrada `aws/ssm` tampoco cobra. Son $4,80 al año, casi un 20 % de la factura de ~$2,10 al mes.
  - **Rotación:** Secrets Manager rota con una Lambda; SSM no rota. No la uso: scrape.do no tiene API para rotar y el 2026-11-26 lo hice a mano.
  - **Volver atrás:** SSM guarda hasta 100 versiones y se puede leer una vieja con `--name <param>:<versión>` o con una etiqueta. Lo que no tiene es `AWSPREVIOUS`: la Lambda siempre lee la última. Volver atrás es un paso más: leer la versión vieja y escribirla como una nueva.
  - **Borrado:** Secrets Manager borra con una ventana de recuperación de 7 a 30 días (30 por defecto). En SSM el borrado es inmediato y se lleva todas las versiones: no se puede deshacer. Pesa poco aquí: el token se vuelve a copiar del panel de scrape.do en un minuto.
  - **Permisos:** el rol del extractor pasa de `secretsmanager:GetSecretValue` a `ssm:GetParameter`. **No necesita `kms:Decrypt`** con la llave `aws/ssm`: hoy el rol tampoco tiene permisos de KMS y lee el secreto, porque la política de las llaves administradas por AWS deja descifrar a cualquiera de la cuenta que entre por el servicio. La documentación dice que hace falta `kms:Decrypt`, pero eso vale para una llave propia. `aws/ssm` todavía no existe en la cuenta: AWS la crea con el primer `SecureString`.
  - **Checkov:** lo probé con un Terraform de ejemplo. Un parámetro de SSM da 1 hallazgo (`CKV_AWS_337`, no usa una llave KMS propia). El secreto declarado en Terraform daría 2 (`CKV_AWS_149`, sin llave propia, y `CKV2_AWS_57`, sin rotación). Hoy el baseline no tiene ninguno porque el secreto está fuera de Terraform.
  - **Dos cosas que no sabía:** el provider fijado (5.100.0) ya trae atributos *write-only* (`value_wo` en SSM, `secret_string_wo` en Secrets Manager), que permiten declarar el valor en Terraform sin que quede en el state y sin romper el congelamiento de HashiCorp. Y la trampa: `data "aws_ssm_parameter"` descifra el valor por defecto y lo guarda en el state. Por eso el ARN del parámetro se arma a mano, como hoy con el secreto.
  - **Decisión (2026-12-21):** migrar a SSM. El parámetro se crea a mano por la CLI sin mostrar el token, como en la rotación del 11-26, y Terraform solo arma el ARN para la política. Así no hace falta pasarle el token a ningún `plan`. Va **después de la corrida del 24-12**, para no cambiar el extractor justo antes de Nochebuena.
  - **Plan:**
    1. Crear el parámetro `SecureString` con la llave `aws/ssm`.
    2. Un PR: `get_scrape_do_token()` lee de SSM, el rol del extractor recibe `ssm:GetParameter` sobre el parámetro, y una variable de entorno nueva con el nombre del parámetro. Desplegar y una corrida manual.
    3. Después de un jueves en verde, borrar el secreto **con la ventana de 30 días**: así la ventana de Secrets Manager cubre el rollback de la migración misma.
    4. Actualizar el runbook de rotación con el paso nuevo para volver atrás.
  - **Para la charla:** "¿Pagas por algo que no usas? Pagaba: rotación, replicación entre regiones y políticas de recurso que no uso. La única ventaja real era la ventana de recuperación al borrar, y el token se recupera de scrape.do, así que tampoco me protegía de nada. Migré a SSM, y la ventana de Secrets Manager me cubrió el rollback de la migración."

## Las decisiones que tengo que poder defender (2026-12-06)

### 1. El pipeline corre fuera de la VPC (y no en subredes privadas con NAT)

**Respuesta corta:** "Solo habla con servicios de AWS (S3, DynamoDB, Glue, Athena), que se alcanzan por rutas administradas por AWS. Una VPC costaría un NAT (~$32/mes) o endpoints y no protege nada que IAM, Lake Formation y la política del bucket no protejan ya."

- **Punto débil:** no hay aislamiento de red; todo el control de salida de datos es IAM y la política del bucket.
- **Evidencia:** D26 y los `checkov:skip=CKV_AWS_117` (`vpc-separation.md` es histórico, habla de SageMaker).

### 2. Glue Python Shell para el transform de Santa Lucía (y no Lambda)

**Respuesta corta:** "pandas con sus dependencias medía ~420 MB descomprimidos y no cabía en un zip de Lambda, ni con layers."

- **Honesto:** hoy elegiría una Lambda con imagen, como Uruguay. Se mantiene porque funciona y cuesta ~$0,10/mes; su límite es Python 3.9.

### 3. Proxy scrape.do (y no pedir directo desde AWS)

**Respuesta corta:** "El sitio bloquea las IPs de AWS y está detrás de Cloudflare, y el bloqueo era silencioso: respuestas vacías sin error. Solo funcionan IPs residenciales de Guatemala."

- **Punto débil:** dependo de un tercero, su token y sus créditos, y el perfil que funciona cambia. Lo vigila el canario semanal.

### 4. Oro reconstruido entero con CTAS (y no incremental)

**Respuesta corta:** "Medido: las 7 tablas escanean menos de 1,2 MiB cada una y Athena cobra un mínimo de 10 MiB por consulta. Entero cuesta ~$0,02 al año, también con 10× datos. Incremental necesita más consultas, cada una con su mínimo: costaría más. Y no sería más rápido: el 91 % del tiempo es orquestación."

- Se reabre si `gold_draw_summary` pasa de 10 MiB (L8).

### 5. El gate de calidad bloquea (y no solo avisa)

**Respuesta corta:** "Un aviso deja pasar datos malos a oro. Bloquear deja oro con los datos de la semana anterior: viejos pero correctos."

- **Punto débil:** un falso positivo también bloquea (PyPI caído en el job DQ de Santa Lucía). Existe el interruptor `enable_silver_dq`.

### 6. Una sola cuenta de AWS (y no dev y prod separadas)

**Respuesta corta:** "Separar por cuentas es el mejor diseño y ya está decidido como el camino (DoD D2), pero lo diferí: para un proyecto de ~$3/mes no compensa su costo de operación. Mientras tanto, tests con moto y corridas en seco."

- **Punto débil:** todo es producción.

### 7. Uruguay en su propio stack de Terraform

**Respuesta corta:** "Un error en Uruguay no puede tocar Santa Lucía porque ni ve su estado; los planes son más chicos y `uy-tf-plan` rechaza destroy y replace."

### 8. Manifiesto en DynamoDB (y no listar S3)

**Respuesta corta:** "Listar S3 dice qué archivo existe, no qué devolvió cada petición. El manifiesto separa cinco estados (`draw`, `no_draw`, `not_yet_published`, `missing`, `error`). DynamoDB y no SQLite en S3: escrituras condicionales, PITR, centavos al mes, y no bajo y subo 16 MB por corrida."

### 9. Plata de Uruguay en Lambda con imagen (y no Glue ni zip)

**Respuesta corta:** "No zip: 222 MB de dependencias, a 28 MB del límite. No Glue: el año más lento tarda ~60 s en la Lambda contra un límite de 15 minutos; Glue agregaría arranque y mínimos facturados."

### 10. GX en Glue 5.0 (y no Python Shell ni Lambda)

**Respuesta corta:** "GX 1.x necesita Python 3.10+ y Python Shell se queda en 3.9; ahí pip instala en silencio GX 0.18 y el job muere al importar. Glue 5.0 ya trae pandas y pyarrow y repite el patrón del gate de Santa Lucía."

- **Honesto:** una Lambda con imagen también sería viable; no la descarté por una razón técnica.

### 11. EventBridge Scheduler con zona horaria (y no cron en UTC)

**Respuesta corta:** "La corrida es a las 23:30 de `America/Montevideo` sin cuentas a mano; si Uruguay volviera al horario de verano, seguiría a las 23:30 locales. Las reglas de EventBridge solo entienden UTC."

### 12. El oro de Uruguay se publica entero o no se publica

**Respuesta corta:** "Una Lambda construye las 6 tablas al lado de las publicadas, cuenta filas y solo entonces cambia las 6; guarda la generación anterior. Nunca queda mitad nueva y mitad vieja."

- **Costo:** no veo cada CTAS como un estado en la consola. Santa Lucía todavía publica tabla por tabla (pendiente de la Parada 6).

### 13. Las corridas verdes también avisan

**Respuesta corta:** "Un bloqueo, una página que cambió o un sorteo que no llegó terminan en `SUCCEEDED`. Por eso hay métricas EMF con tres alarmas de estado (claves en `error`, cuarentena, huecos) y un dead-man de 2 días. Miran 26 horas porque el dato llega una vez por noche."

### 14. `DET_INVALIDAS` bloqueado en código (y no descargarlo sin usarlo)

**Respuesta corta:** "Esos PDF traen cédulas. Lo que no se descarga no se puede filtrar. El bloqueo vive en código, no en un YAML, para que un error de configuración no lo apague, y ningún cliente de Uruguay puede saltárselo."

- Ley 18.331 como contexto, sin pretender una conclusión legal.

## Pendiente: jueves 2026-12-10 — revisar la corrida y cerrar PR-055

- [x] **Revisar la corrida programada** (arranca a las 15:00 hora local). Es la primera programada sobre el Builder y la primera que reconstruye oro sobre el mismo silver (el 3145 ya entró el lunes). Lo esperado: SUCCEEDED, `BuildGold` en una sola tarea, las 7 tablas en una generación nueva con `20261207T214843Z` como respaldo, las mismas filas (128 / 67.593 / 100 / 32 / 170 / 1.078 / 31), `694f…` retirado y `gold/` en 27 objetos. Si entra un sorteo nuevo, cambian las filas y no es un error.
  - **Resultado:** SUCCEEDED en 6 minutos. No hubo sorteo nuevo (el extractor devolvió `file: null`). Se cumplió todo lo esperado: generación `20261210T180625Z`, mismas filas, `694f…` retirado de las 7 tablas, `gold/` en 27 objetos y ninguna alarma.
- [x] **Si sale verde:** merge de #203 (PR-055.3) y `make deploy`. El plan esperado es 0/4/4, más 7 objetos que dejan de estar en Terraform sin borrarse.
  - **Resultado:** el plan dio 0/4/4 + 7, como se esperaba. El apply real fue **0/3/4**: el cambio de la Lambda `gold_purge` era fantasma (cuando cambia `module.iam`, Terraform solo puede leer el zip durante el apply, y al leerlo el hash era el mismo). El plan de después dio `No changes`.
- [x] **Paso manual 1 (runbook PR-055.3 §4a), con `<perfil-admin>`:** revocar los grants de creador de Lake Formation que el rol de Step Functions conserva en las 7 tablas `gold_*`. Terraform nunca los gestionó. Al final debe quedar 0 grants para ese rol.
  - **Resultado:** eran exactamente los 14 del runbook (7 de tabla y 7 de columnas). Al final quedaron 0.
- [x] **Paso manual 2 (§4b), como root en CloudShell:** borrar las versiones de `sql/gold/` (21) y de la estructura plana de `gold/` (13). Hay que borrar versiones, no llaves, porque el bucket tiene versionado. Al final `gold/` queda solo con generaciones `run=`.
  - **Resultado:** en `sql/gold/` había **14 versiones, no 21**. La regla de lifecycle del bucket guarda solo 1 versión no vigente por archivo. Cuando PR-055.2 reescribió los 7 SQL, la versión más vieja de cada uno pasó a ser la segunda no vigente y S3 la expiró. Nadie más escribió ahí. Borré 14 + 13 y quedaron 0 en los dos prefijos. `gold/` tiene ahora 14 objetos: 2 generaciones de 7.
  - **Docs:** PR #208 (roadmap + §7 del runbook, que ahora espera 14), mergeado.
- **Lección:** cuando un runbook cuenta versiones en un bucket con lifecycle, el conteo puede bajar solo con el tiempo. Si el número no coincide, primero hay que revisar las reglas de lifecycle y las fechas.

## Pendiente: después del jueves — los otros dos PRs y lo que sigue

Orden de deploy: **#203 → #204 → #205**, uno por vez, cada uno con su runbook, y nunca un jueves entre 17:30 y 19:00 UTC. Antes de cada merge, rebasar sobre master: los tres chocan en `roadmap.md`.

- [x] **#204 (PR-056): pip-audit sobre los `.lock` + certifi 2026.11.20 y soupsieve 4.1.4.** Runbook `docs/runbooks/PR-056-deps-audit.md`. **Rebasado, mergeado y desplegado en los dos países el 2026-12-10.**
  - Santa Lucía: `make deploy`, plan esperado 1/3/1: se reemplaza la capa del extractor, que solo difiere en certifi y soupsieve.
    - **Resultado:** comparé el zip desplegado con el nuevo y solo cambiaban certifi y soupsieve. El apply fue **1/2/1**: otra vez el fantasma de `gold_purge`, ahora porque cambiaba el módulo del extractor. El extractor quedó con la capa `:9` y el plan de después dio `No changes`.
  - Uruguay: `make uy-silver-push && make uy-tf-plan && make uy-deploy`: el zip del fetch y la imagen silver.
    - **Resultado:** el plan dio **0/5/0**, no 2 cambios. Los 3 extra:
      - **La Lambda gold de UY:** cambio real. Recibe el `Builder` de PR-055.1 y PR-055.1.1, que nunca se había desplegado en Uruguay. Está diseñado para que las tablas de UY, sin particiones, hagan las mismas llamadas que antes.
      - **El zip de wheels del gate de UY:** solo cambió nuestro wheel `sorteos`, por `gold.py` y `lambda_gold.py`, que el job de calidad no usa. Los wheels de terceros son idénticos.
      - **La política IAM del pipeline:** fantasma, porque cita los ARN de las Lambdas que cambiaban.
    - El apply fue **0/4/0**, el plan de después dio `No changes` y las 3 Lambdas quedaron `Active`.
  - **Lección:** un plan puede traer cambios de PRs viejos que nunca se desplegaron en ese stack. Antes de aplicar, hay que revisar qué commits tocaron los archivos de cada recurso desde el último deploy.
  - [x] Verificar: la siguiente corrida de cada país sale verde (UY: la noche del 2026-12-10; SL: el jueves 2026-12-17).
    - **UY: verde** (2026-12-11, ver abajo). **SL: verde** (2026-12-17, ver abajo).
  - [x] El check `deps audit` salió verde en master después del merge.
  - [x] Decidir: ¿`deps audit (pip-audit on the locks)` pasa a ser check obligatorio en el ruleset Protect-master? Hay que darle **Save changes** al pie de la página.
    - **Resultado:** sí, obligatorio desde el 2026-12-11. El primer intento no quedó guardado (faltó **Save changes**); el segundo sí. Revisado por API: 11 checks obligatorios, todos con origen GitHub Actions.
- [x] **#205 (PR-057): el gate de calidad de SL instala GX desde un zip de wheels, ya no desde PyPI.** Runbook `docs/runbooks/PR-057-sl-dq-wheels.md`.
  - El primer CI falló en `terraform validate`: `filemd5()` sobre una ruta fija, sin el zip construido. Lo arreglé pasando la ruta como variable raíz. Revisar que el CI quede en verde antes del merge.
    - **Resultado:** rebasado el 2026-12-11 (solo chocó `roadmap.md`) y todo el CI en verde, `terraform validate` incluido. Mergeado ese mismo día.
  - `make deploy`, plan esperado 1/1/0: se crea el zip en S3 y cambian dos argumentos del job.
    - **Resultado:** el plan dio **1/1/0**, sin el fantasma de `gold_purge`. Se aplicó el plan guardado: **1/1/0**, y el plan de después dio `No changes`. `make upload-glue` volvió a subir 3 archivos que ya eran idénticos en S3.
  - Verificar con una corrida del job de calidad sola (§3; solo lee silver). Lo esperado: SUCCEEDED, PASS, la primera línea del script ~1 min después del arranque, nada de PyPI.
    - **Resultado:** SUCCEEDED y PASS con los mismos conteos que la corrida del 12-10 (sorteos: 15 expectativas, 128 filas; premios: 14 expectativas, 134.810 filas). Nada de PyPI. **El arranque no se cumplió:** 87 s, contra 79 s de la última corrida con PyPI. Instalar GX bajó de 26 s a 7 s, pero el resto del arranque de Glue fue más lento esta vez. Los ~21 minutos eran los peores casos de septiembre; últimamente PyPI respondía rápido. Lo que gana el PR es que PyPI caído o lento ya no puede romper el gate.
  - Con eso, más adelante se puede bajar `dq_timeout_minutes` de 60.
    - Todavía no: una corrida sola es ruido. La del jueves 2026-12-17 es la segunda medición.
    - **Segunda medición (2026-12-17): 86 s**, casi igual que los 87 s del 12-11. Decidí esperar una tercera, la del jueves 2026-12-24, antes de bajarlo. **Tercera (2026-12-24): 86 s** (ver la sección de ese día).
  - **Docs:** PR #209 (roadmap + resultados en los runbooks de PR-056 y PR-057), mergeado el 2026-12-11.
- [x] **Limpiar los worktrees** cuando se mergee cada PR: ~~`../wt-055-3`~~ (borrado 2026-12-10), ~~`../wt-pip-audit`~~ (borrado 2026-12-10), ~~`../wt-sl-dq-wheels`~~ (borrado 2026-12-11), ~~`../wt-docs-056-057`~~ (#209, borrado 2026-12-11), ~~`../wt-sl-calendar`~~ (#206, borrado 2026-12-17) y ~~`../wt-processed`~~ (#207, borrado 2026-12-17). Cada uno tiene una copia de `backend.hcl` y `terraform.tfvars` (están en `.gitignore`). Las ramas de #205 y #209 también se borraron en GitHub.

## Pendiente: viernes 2026-12-11

- [x] **Revisar la corrida nocturna de Uruguay del 2026-12-10** (23:30 de Montevideo). Es la primera con certifi y soupsieve nuevos y con el `Builder` de PR-055.1 en la Lambda gold.
  - **Resultado:** SUCCEEDED en 4 minutos, como las noches anteriores, y ninguna alarma. Las 3 Lambdas se desplegaron unas 4 horas antes, así que fue la primera corrida con el código nuevo.
    - Fetch: 9 pedidos, trajo las dos Quinielas del jueves 12-10 (los jueves no hay 5 de Oro).
    - Plata: los sorteos de 2026 pasaron de 610 a 612, con 0 en cuarentena y 0 huecos abiertos.
    - GX: SUCCEEDED (78 s cobrados).
    - Oro: las 6 tablas se publicaron juntas en una generación nueva, con las mismas filas que la noche anterior (1.260 / 44 / 44 / 276 / 6.276 / 44), y se retiró la generación del 12-09. El `Builder` funciona en Uruguay.
  - **Hallazgo: faltan los pozos del 5 de Oro desde el 12-02.** Ver la sección de abajo.
- [x] **Si sale verde:** rebasar #205 (PR-057) sobre master, porque choca en `roadmap.md`, y seguir su runbook.
  - **Resultado:** hecho; ver #205 arriba.
- [x] **Jueves 2026-12-17:** la corrida de Santa Lucía. Es la primera con la capa `:9` y con el rol de Step Functions reducido (ya sin Athena, Glue ni S3 de oro).
  - **Resultado:** verde. Ver la sección del jueves 2026-12-17 al final.

**Pendientes de las paradas que siguen abiertos** (ninguno empezado):

- ~~Retirar `module.network` (Parada 9)~~ **Hecho 2026-12-17** (PR-060, #215).
- ~~Sacar el bucket de datos del secreto (Parada 9)~~ **Hecho 2026-12-18** (PR-062, #218).
- Candado del state en el bucket (`use_lockfile`, en curso: PR-061) y ~~el state de bootstrap al bucket~~ (hecho, PR-064) (Parada 10).
- ~~Medir partition projection para silver de SL (Parada 6)~~ **Hecho 2026-12-09: no conviene** (1,5 % de particiones llenas; ver Parada 3). Queda la idea de que el transformer registre sus particiones.
- ~~Retirar `processed/` (Parada 6)~~ **Hecho 2026-12-17** (#207, PR-058), con la limpieza de los registros cripto de Lake Formation. Ver la sección del 2026-12-17 al final.
- Después: preguntas de jurado y el puente a ML (que sigue en pausa hasta que termine mi README).
- **Mediados de enero de 2027: el calendario oficial 2027 de Santa Lucía.** Sale un par de semanas después de año nuevo. Guardarlo como `images/listado_sorteos_2027.jpg`, agregar sus filas a `docs/santa-lucia/calendario_sorteos.csv` (ordinarios desde 3149 y extraordinarios desde 418) y repetir el cruce con plata (los pasos están en `docs/santa-lucia/README.md`, PR #206).
- **Idea para después de ML: manifiesto de Santa Lucía.** El CSV del calendario como lista de lo que debería existir, con un aviso si falta un sorteo mientras el sitio todavía lo muestra. Decidido el 2026-12-09 no hacerlo todavía: los controles actuales (corrida, dead-man de 7 días, recuperación manual) no dejaron pasar ningún hueco desde junio de 2024 (128 de 128).

## Viernes 2026-12-11 — pozos de Uruguay y `deps audit`

### Faltan los pozos del 5 de Oro desde el 12-02

- **Qué pasa:** los sorteos de 5 de Oro del 12-02, 12-06 y 12-09 no tienen link de pozos. Hasta el 11-29, el link aparecía a la noche siguiente.
- **No es nuestro parser:** en el HTML que guardamos de esos días no hay ningún link a `invalidas/`. Falta la fila entera de PDFs, incluidos los `DET_INVALIDAS`. El sitio no los publicó. Lo revisé con el bronce que ya estaba en S3, sin pedirle nada al sitio.
- **Por qué recién aparece el 12-09 en el reporte:** `awaiting_pozos` solo lista los días que ya salieron de la ventana de 7 días.
- **Qué pasa si nunca los publican:** el pipeline vuelve a pedir cada página durante 14 días (`POZOS_WAIT_DAYS`). Los últimos intentos son el 12-15 (para el 12-02), el 12-19 (12-06) y el 12-22 (12-09). Después deja de intentar **sin avisar**: ninguna alarma mira esto. Mientras tanto, `gold_pool_dynamics` no crece (6.276 filas el 12-09 y el 12-10).
- **Decisión (2026-12-11):** esperar sin hacer nada y revisar el lunes 12-14, antes de que se cierre la ventana del 12-02.

### ¿Qué es `deps audit`?

**Respuesta corta:** "Es el check de CI que agregó PR-056. Corre `pip-audit` sobre cada `requirements/*.lock`, o sea, sobre las versiones exactas de lo que se despliega, y lo compara con la base pública de vulnerabilidades conocidas. Si una versión está afectada, el check sale rojo. Existe porque Dependabot solo lee los `.txt`, y ahí no aparecen las dependencias indirectas: soupsieve viene con beautifulsoup4 y certifi con requests, así que nadie las miraba."

- **Cuándo corre:** en cada PR, en cada push a master, los lunes y a mano.
- **Excepción:** `uy-dq-glue-base.lock` solo se reporta, no falla. Son los paquetes que AWS ya trae en Glue 5.0, y esos no los puedo actualizar yo.
- **Dependabot no cambió:** sigue leyendo solo los `.txt` y abre PRs que suben versiones. `deps audit` solo avisa; el arreglo es manual: subir la versión en el `.lock` y volver a desplegar, como en PR-056.
- **Quién la hace:** `pip-audit` la mantiene la PyPA (Python Packaging Authority, los mismos de pip). La escribió Trail of Bits con apoyo de Google y después la cedieron a la PyPA. Los datos vienen de PyPI, que los toma de la PyPA Advisory Database en formato OSV. La versión está fijada en el workflow (`pip-audit==2.10.1`). *(Esto lo dijo Claude de memoria, salvo la versión y la fuente, que salen del workflow; verificarlo en el repo pypa/pip-audit antes de usarlo en la charla.)*

### ¿Qué cambia si `deps audit` es obligatorio?

**Respuesta corta:** "En los dos casos el check corre y se ve rojo. Lo único que cambia es si GitHub deja mergear mientras está rojo. Lo hice obligatorio: en un proyecto donde trabajo solo, un rojo que no bloquea se termina ignorando."

| | No obligatorio | Obligatorio (desde 2026-12-11) |
|---|---|---|
| Un PR que agrega un paquete vulnerable | Se ve rojo, pero se puede mergear | No se puede mergear hasta actualizar el lock |
| Sale un CVE nuevo en un paquete que ya tengo | El check del lunes sale rojo y avisa | **Todos** los PRs quedan bloqueados, incluso los de docs, hasta actualizarlo |
| Un CVE sin versión corregida | Ruido rojo | Bloquea todo hasta excluirlo a propósito en el workflow (`--ignore-vuln <ID>` con un comentario del porqué) |

- **Cómo se agrega:** Settings → Rules → Rulesets → Protect-master → *Require status checks to pass* → **+ Add checks** → buscar `deps audit` → elegir `deps audit (pip-audit on the locks)` con origen **GitHub Actions** → **Save changes** al pie de la página. Sin ese último clic no se guarda nada y GitHub no avisa. *Require branches to be up to date* se queda apagado.
- **Efecto en #206 y #207:** se abrieron antes de que existiera el workflow, así que `deps audit` nunca corrió en ellos y GitHub los va a mostrar como *"Expected — Waiting for status"*. Se arregla solo con el rebase sobre master que igual necesitan: el push hace correr el check.
- **Ya estaba hecho:** los checks de Uruguay (`terraform validate (terraform/uy)`, `uy dq` y `uy silver`) ya eran obligatorios. El pendiente de la Parada 12 está cerrado.

### Lo que sigue

- [x] **Lunes 2026-12-14:** ¿aparecieron los pozos del 12-02? Si no, decidir antes del 12-15. Ese día también corre por primera vez el `deps audit` de los lunes.
  - **Resultado (revisado el 2026-12-17):** no aparecieron, y la ventana del 12-02 se cerró. Ver la sección de abajo. El `deps audit` programado corrió y salió verde.
- [x] **Jueves 2026-12-17:** la corrida de Santa Lucía. Es la primera con la capa `:9`, el rol de Step Functions reducido y GX desde el zip. Medir el arranque del job de calidad (segunda medición para `dq_timeout_minutes`).
  - **Resultado:** verde, con 86 s de arranque. Ver la sección de abajo.
- [x] **Después del 12-17:** rebasar y correr #207 (PR-058, retirar `processed/`, que ya no espera a #203–#205) y #206 (el calendario). Mismo momento: limpiar los registros cripto de Lake Formation.

## Jueves 2026-12-17 — corrida de Santa Lucía y pozos de Uruguay

Todo lo revisé en solo lectura: el historial de Step Functions, los logs de Glue, CloudWatch y GitHub.

### La corrida de Santa Lucía: verde

- **SUCCEEDED en 6 minutos** (15:00 a 15:06 hora local) y ninguna alarma fuera de OK. Es la primera corrida con la capa `:9`, con el rol de Step Functions reducido y con GX instalado desde el zip. Las tres cosas funcionaron.
- **Entró un sorteo nuevo: el Ordinario 3146.** Por eso cambian las filas de tres tablas de oro, y no es un error.

| Tabla de oro | 12-10 | 12-17 |
|---|---|---|
| `gold_draw_summary` | 128 | 129 |
| `gold_winning_number_frequency` | 67.593 | 67.788 |
| `gold_terminations` | 100 | 100 |
| `gold_letters_distribution` | 32 | 32 |
| `gold_geo_winnings` | 170 | 170 |
| `gold_vendor_leaderboard` | 1.078 | 1.079 |
| `gold_time_series` | 31 | 31 |

- **Oro:** las 7 tablas cambiaron juntas a la generación `20261217T180632Z`, y se retiró `20261207T214843Z`.
- **Gate de calidad:** PASS. Sorteos: 15 expectativas y 129 filas. Premios: 14 expectativas y 135.704 filas.

### Arranque del job de calidad: segunda medición

| | 12-10 (PyPI) | 12-11 (zip, job solo) | 12-17 (zip, corrida programada) |
|---|---|---|---|
| Primera línea del script | 79 s | 87 s | **86 s** |
| Instalar GX | 26 s | 7 s | ~9 s |
| Duración del job (`ExecutionTime`) | 82 s | 103 s | 84 s |

- **Decisión (2026-12-17):** `dq_timeout_minutes` se queda en 60 hasta una tercera medición, la del jueves 2026-12-24. Con dos mediciones de 86–87 s, bajarlo a 15 minutos parece seguro, pero no hay apuro.

### Pozos del 5 de Oro: el sitio volvió, el del 12-02 se perdió

Lo saqué de los reportes del fetch de cada noche, sin pedirle nada al sitio:

- **El sitio volvió a publicar los pozos desde el 12-13.** Los del 12-13 y el 12-16 se bajaron la misma noche del sorteo.
- **El del 12-02 se perdió.** El 12-15 todavía estaba en `awaiting_pozos`, y en la corrida del 12-16 salió de la lista sin haberse bajado, sin ningún aviso. Pasó lo que estaba previsto.
- **Los del 12-06 y el 12-09 siguen en espera.** Hasta la noche del 12-16, el sitio no había completado esas páginas viejas. Sus últimos reintentos son el 12-19 y el 12-22.
- **En plata ya están marcados.** Los sorteos 2933 (12-02), 2934 (12-06) y 2935 (12-09) tienen `draw_number_inferred` en `dq_flags`, y el 2936 (12-13) y el 2937 (12-16) salieron sin marca. Lo comprobé en Athena (en `lottery_uy_db`, `year` es un entero y va sin comillas):

  ```sql
  SELECT draw_date, draw_number, dq_flags
  FROM lottery_uy_db.silver_draws
  WHERE game = '5_de_oro' AND year = 2026 AND draw_date >= DATE '2026-11-25'
  ORDER BY draw_date;
  ```

- **Decisión (2026-12-17):** aceptar la pérdida. Esos sorteos se quedan con el número inferido, como los 2924 a 2926, que tampoco tuvieron PDF de pozos. Por ahora no voy a hacer un refetch a mano ni a agregar una alarma. Si llegan los pozos del 12-06 o del 12-09, la marca se va sola.
- **Lección:** el pipeline deja de esperar un pozo sin avisar. Hoy eso solo se ve leyendo el reporte del fetch o viendo que `gold_pool_dynamics` no crece.

### `deps audit` del lunes

- Corrió y salió verde. El cron dice lunes a las 11:17 UTC, pero GitHub lo lanzó el martes 12-15 a las 08:43 UTC: los workflows programados pueden atrasarse.
- Dependabot abrió el #212 (sube `codeql-action` a 4.39.6). No es de HashiCorp, así que el congelamiento de Terraform (PR-059) no lo frena.

### Lo que sigue

- [x] **Ahora:** rebasar y correr #207 (PR-058, retirar `processed/`) y #206 (el calendario). Mismo momento: limpiar los registros cripto de Lake Formation.
  - **Resultado:** hecho el mismo 2026-12-17. Ver la sección de abajo.
- [ ] **Sábado 2026-12-19 y martes 2026-12-22:** ver si llegan los pozos del 12-06 y el 12-09 antes de que se cierre su ventana. Si no llegan, quedan inferidos como el 12-02.
- [ ] **Jueves 2026-12-24:** la corrida de Santa Lucía y la tercera medición del arranque del job de calidad.

## Jueves 2026-12-17 (noche) — `processed/` retirado y Lake Formation limpio

Mergeé #206 (el calendario), #207 (PR-058) y #213 (estas notas). Claude mergeó #212 (Dependabot: `codeql-action/upload-sarif` de 4.39.5 a 4.39.6, con el CI en verde) cuando se lo pedí.

### PR-058: retirar `processed/`

Antes de cada paso se leyó el estado real y coincidía con el runbook. Cada paso terminó con su chequeo en cero.

| Paso | Quién | Qué se hizo | Chequeo |
|---|---|---|---|
| §3 (solo lectura) | Claude | 267 versiones y 0 delete markers, como en el inventario del 12-09; ningún sorteo solo en `processed/`; ninguna vista lee las dos tablas | Limpio |
| §4a | Claude, usuario admin | Borró `lottery-premios-crawler` y `lottery-sorteos-crawler` | Quedan solo los 2 crawlers de plata |
| §4b | Claude, usuario admin | Revocó los grants del rol del crawler sobre `premios_premios` y `sorteos_sorteos` (de tabla y de columnas) y borró las dos tablas, con sus 78 particiones cada una | 0 grants; las dos tablas dan `EntityNotFoundException` |
| §4c | Claude, usuario admin | Revocó los 5 grants de ubicación (3 de mi usuario y 2 del rol del crawler) y quitó las 3 ubicaciones de `processed` de Lake Formation | 0 y 0 |
| §4d | Yo, root en CloudShell | Borré las 267 versiones | 0 versiones y 0 delete markers |

- **Lo que predice el §5 se cumplió:** la raíz del bucket muestra solo `gold/`, `raw/`, `silver/` y `uy/`; Athena sigue leyendo plata (`silver_sorteos_sorteos`: 129 sorteos); `make tf-plan` dio `No changes`, porque nada de esto estaba en Terraform.
- **Lo que no se tocó:** el rol `glue-crawler-role` y su política de S3, porque también los usan los crawlers de plata y están en Terraform.
- **El inventario** quedó con la fecha del borrado: `docs/inventory/lottery-partitioned-storage-prod_processed_2026-12-09.txt`. Solo lleva la fecha y no la hora: el bucket no registra eventos de datos en CloudTrail.
- **Si algo resultara leer `processed/`:** todos los sorteos están en `silver/`, más nuevos y con linaje, así que hay que apuntarlo a las tablas `silver_*`. El inventario dice exactamente qué archivos había.

### Lake Formation: los registros cripto

- Lo que había coincidía con la Parada 3: 5 grants `DATA_LOCATION_ACCESS` (4 sobre las 2 ubicaciones cripto y 1 mío sobre el bucket cripto de bronce, que nunca estuvo registrado) y 2 registros.
- Claude corrió los comandos de la Parada 3 tal cual, con `bash`. El chequeo final dio **0 y 0**. Con eso, la baja del proyecto cripto quedó cerrada del todo.
- **En Lake Formation quedan solo 3 ubicaciones registradas, todas de este proyecto:** `silver`, `uy/silver` y el bucket de resultados de Athena. Esta última sigue siendo una rareza para revisar después (Parada 3). **Actualización:** PR-063 la quitó el 2026-12-18; quedan 2.

### Respuesta corta para la charla

"¿Cómo borras algo de producción que no está en Terraform? Con un runbook: primero un inventario y chequeos de solo lectura que tienen que dar un número exacto, después los pasos de lo más reversible a lo menos reversible, cada uno con su chequeo en cero, y el borrado de datos al final, como root, porque la política del bucket no deja borrar a nadie más."

### Lo que sigue

- [ ] **Sábado 2026-12-19 y martes 2026-12-22:** ver si llegan los pozos del 12-06 y el 12-09.
- [ ] **Jueves 2026-12-24:** la corrida de Santa Lucía y la tercera medición del arranque del job de calidad.
- Pendientes de las paradas que siguen abiertos: ~~retirar `module.network`~~ (hecho, PR-060), ~~sacar el bucket de datos del secreto~~ (hecho, PR-062), `use_lockfile` (en curso, PR-061) y ~~el state de bootstrap al bucket~~ (hecho, PR-064). Después, preguntas de jurado y el puente a ML. La lista completa está en la revisión de pendientes de abajo.

## Jueves 2026-12-17 (noche) — `module.network` retirado (PR-060)

- **Por qué:** la VPC, las 3 subredes, las 2 tablas de rutas, las 3 asociaciones y el endpoint Gateway de S3 existían solo para SageMaker Studio, que PR-052 quitó el 2026-10-25. Costaban $0, pero había que explicarlos.
- **Antes de borrar (solo lectura):** la VPC no tenía ENIs, solo el security group `default`, ni IGW ni NAT, y no quedaba ningún EFS de SageMaker (suele quedar uno cuando se borra un dominio y frena el borrado de la VPC). Ninguna Lambda ni conexión de Glue la usaba. Mi `terraform.tfvars` no fijaba ninguna de las 3 variables que se iban.
- **El PR (#215):** quitó el módulo, sus 3 variables (`aws_availability_zone_a/b`, `enable_internet`), sus 3 hallazgos aceptados de checkov y la línea del `.tfvars.example`. README, el diagrama, `vpc-separation.md` y `DESIGN.md` dejaron de describir una VPC. Runbook: `docs/runbooks/PR-060-retire-network.md`.
- **Deploy (lo hizo Claude cuando se lo pedí, el 2026-12-18 cerca de las 00:00 UTC):** `make deploy` pide `yes` de forma interactiva, así que se hizo en sus dos mitades:
  1. `make tf-plan` desde `master`, que guarda el plan: **0/0/10**, todo `module.network.*`.
  2. `terraform apply tfplan`: **0 added, 0 changed, 10 destroyed**, en unos 10 segundos. Primero las asociaciones, después subredes, tablas de rutas y el endpoint, y al final la VPC.
  3. `make upload-glue`: los 3 artefactos salieron idénticos a la versión anterior (mismo ETag).
- **Verificación:** `lottery-vpc-prod` ya no existe, el state no tiene `module.network` y `make tf-plan` da `No changes`.
- **Lección:** un plan guardado (`terraform plan -out` y después `terraform apply tfplan`) es la misma confirmación que el `yes`, pero hecha leyendo: se aplica exactamente lo que se leyó, ni un recurso más.
- [x] ~~Falta ver: la corrida de Uruguay de la noche del 2026-12-18 y la de Santa Lucía del 2026-12-24~~: las dos en verde, sin cambios por la VPC.

## Revisión de pendientes y hallazgos (2026-12-17)

Repasé todos los pendientes y hallazgos anotados en estas notas, parada por parada.

### Cerrados

| Dónde | Pendiente o hallazgo | Cómo se cerró |
|---|---|---|
| Parada 3 | `processed/` muerto | PR-058 (#207), 2026-12-17 |
| Parada 3 | Registros cripto huérfanos en Lake Formation | Limpiados el 2026-12-17 (5 grants y 2 registros, 0 y 0) |
| Parada 3 | Medir *partition projection* para Santa Lucía | Medido el 2026-12-09: no conviene (1,5 % de particiones llenas) |
| Parada 6 | El oro de Santa Lucía se publica tabla por tabla | PR-055 (#199 a #203), verificado el 2026-12-10 |
| Parada 7 | Orden para Santa Lucía: oro, particiones, Glue | (1) hecho con PR-055; (2) descartado por la medición; (3) decidido dejar Glue Python Shell |
| Parada 8 | Dashboard de Uruguay | UY-046 (#194), 2026-12-01 |
| Parada 9 | Retirar `module.network` | PR-060 (#215), 2026-12-17 |
| Parada 11 | El gate de Santa Lucía instala GX desde PyPI | PR-057 (#205), 2026-12-11 |
| Parada 12 | Checks de Uruguay obligatorios | Ya lo eran (revisado el 2026-12-11) |
| Parada 12 | Escanear los `.lock` en CI | PR-056 (#204); `deps audit` obligatorio desde el 2026-12-11 |
| Mapa (guía) | 4 crawlers en vez de 2 | Eran los de `processed/`; PR-058 los retiró |
| Seguridad | Rotar el token de scrape.do | 2026-11-26, verificado con la corrida del 2026-12-03 |
| HashiCorp | Lockfile en solo lectura (PR-059) | #211; la fila del tracker pasó a `merged` en #214 |
| Uruguay | Pozos del 5 de Oro sin publicar | Decidido el 2026-12-17: aceptar; 2933 a 2935 quedan con `draw_number_inferred` |

### Siguen abiertos

| Dónde | Pendiente | Estado y lo que haría falta |
|---|---|---|
| Parada 9 | ~~Sacar el bucket de datos del secreto~~ | **Hecho el 2026-12-18** (PR-062, #218). Ver la sección del 2026-12-18 al final |
| Parada 10 (a) | ~~Candado del state en el bucket (`use_lockfile`)~~ | **Hecho el 2026-12-21** (PR-061: .1 #217, .2 #231, .3 #233). La tabla de DynamoDB ya no existe. Ver la sección del 2026-12-21 al final |
| Parada 10 (b) | ~~State de bootstrap al bucket~~ | **Hecho el 2026-12-18** (PR-064, #222). Lo hicimos antes de (a): el backend de bootstrap usa solo el candado de S3, así que el orden no importaba |
| Parada 3 (rareza) | ~~El bucket de resultados de Athena está registrado en Lake Formation~~ | **Hecho el 2026-12-18** (PR-063, #220). Corrección a lo que anoté el 12-17: no lo registraron a mano en junio de 2026. Lo creó el stack viejo el 2025-07-11 (el 2026-06-08 es solo su última modificación), y nunca funcionó, porque su rol no confía en Lake Formation |
| Parada 3 (rareza) | ~~Notebooks que apuntan a buckets o prefijos que ya no existen~~ | **Hecho el 2026-12-21** (#230): borré los 3 que leían `processed/`. Nadie los usaba, y ML va a leer de oro. Quedan `EDA_premios` y `EDA_sorteos`, que leen CSV locales |
| Parada 13 | ~~Comparar la estimación de costos con Cost Explorer~~ | **Hecho el 2026-12-18:** unos $2,10 al mes, no $3,10. Ver la sección del 2026-12-18 (tarde) al final |
| Parada 13 | Secrets Manager → SSM Parameter Store ($0,40 → $0) | **Desplegado (2026-12-24, PR-070).** Falta borrar el secreto después de un jueves en verde. Análisis y plan en los pendientes de la Parada 13. El secreto ya guarda solo el token (PR-062), así que el cambio es chico |
| PR-057 | Bajar `dq_timeout_minutes` de 60 | **Hecho (2026-12-24, PR-069):** 15 minutos en producción |
| Uruguay | Pozos del 12-06 y el 12-09 | **Cerrado (2026-12-23):** los dos se perdieron, cada uno después de 14 intentos |
| Lección | El pipeline deja de esperar un pozo sin avisar | Decidido no agregar una alarma por ahora |

### Para después (ya decidido)

- **Mediados de enero de 2027:** el calendario oficial 2027 de Santa Lucía y repetir el cruce con plata.
- **Después de ML:** el manifiesto de Santa Lucía, y que el transformer registre sus particiones en vez de los crawlers.
- **Después de mi README:** preguntas de jurado y el puente a ML.

### Orden propuesto para lo abierto

1. **`use_lockfile` (Parada 10a).** En curso: .1 hecho el 2026-12-18; .2 y .3 después de una semana con los dos candados.
2. ~~**Sacar el bucket del secreto (Parada 9).**~~ Hecho el 2026-12-18 (PR-062).
3. ~~**Quitar el registro de Lake Formation del bucket de resultados de Athena.**~~ Hecho el 2026-12-18 (PR-063).
4. ~~**State de bootstrap al bucket (Parada 10b)**~~ Hecho el 2026-12-18 (PR-064), antes de (1).
5. ~~**Cost Explorer**, cuando quiera: es solo lectura.~~ Hecho el 2026-12-18.

## Viernes 2026-12-18 (madrugada) — `use_lockfile` paso 1 y el bucket fuera del secreto

### PR-061.1: el candado del state también en S3

- **Qué es:** el state de Terraform se bloquea mientras alguien hace un plan o un apply, para que dos personas no lo pisen. Hasta ahora el candado era una fila en la tabla de DynamoDB `loteria-tf-locks`. Desde Terraform 1.11 puede ser un archivo `<key>.tflock` en el mismo bucket del state, y `dynamodb_table` quedó obsoleto (por eso el warning en cada plan).
- **Por qué en tres pasos:** en el paso 1 los dos stacks toman **los dos candados**. Así, una rama vieja que todavía use solo DynamoDB no puede colarse durante el cambio. El paso 2 quita `dynamodb_table` y el 3 borra la tabla desde bootstrap.
- **Hecho (#217, 2026-12-18):** `use_lockfile = true` junto a `dynamodb_table` en los dos `backend.tf` y `required_version >= 1.11`. Claude mergeó el PR y corrió el `init -reconfigure` del stack principal (`make tf-init` no lo pasa; `make uy-tf-init` sí, siempre). El plan de después dio `No changes`, y en el bucket apareció el `.tflock` con una versión y un delete marker: el candado se tomó y se soltó.
- **Lo que sigue:** el paso 2 después de una semana de planes con los dos candados (cerca del 12-24). Mi `backend.hcl` local también tiene `dynamodb_table` en la línea 14: hay que borrarlo ahí en ese paso.
- **Hallazgo:** en el bucket del state sigue `legacy/terraform.tfstate`, con 67 versiones. Es del stack viejo (`terraform-lottery/Prod`) que se borró en PR-015. No lo toqué.

### PR-062: el bucket de datos sale del secreto

- **El problema:** el secreto tenía el token de scrape.do y el ARN del bucket de datos. Un nombre de bucket no es un secreto, y Terraform ya se lo pasaba a todos como `PARTITIONED_BUCKET`, pero el extractor ignoraba esa variable y el transformer usaba el secreto como respaldo. Ese respaldo era la única razón por la que el rol de Glue del transformer podía leer el secreto, y con él el token.
- **El PR (#218):**
  - `get_secrets()` pasó a ser `get_scrape_do_token()`, que solo lee el token.
  - El extractor toma el bucket de `PARTITIONED_BUCKET` y falla al iniciar si falta.
  - El transformer ya no importa nada de Secrets Manager; `--PARTITIONED_BUCKET` vacío es un error.
  - El job perdió `--LOTERIA_SECRET_NAME` y su rol perdió `secretsmanager:GetSecretValue`.
  - 1.522 tests, cobertura 99,79 %.
- **Deploy (lo hizo Claude cuando se lo pedí):** plan guardado **0/5/0**, apply **0/4/0** (otra vez el fantasma de `gold_purge`) y `make upload-glue`. Después: el simulador de IAM dice `implicitDeny` para el rol del transformer sobre el secreto y `allowed` para el del extractor, y el plan dio `No changes`.
- **Corrida manual en vez de esperar al jueves** (`verify-062`, unos 5 minutos, ~20 créditos de scrape.do): SUCCEEDED.
  - El extractor, en un contenedor nuevo, leyó el token (el proxy respondió 200) y el bucket de la variable de entorno: encontró que el Ordinario 3146 ya estaba en plata y no bajó nada. Ninguna línea de log menciona el token.
  - El transformer tomó el bucket de su argumento y revisó 129 archivos contra 129 sorteos.
  - Calidad y oro en verde, con las mismas filas.
- **El secreto, recortado (lo hizo Claude en mi nombre):**
  - El secreto tenía 2 claves, no 3: la del bucket simple ya no estaba, seguramente desde la rotación del token del 2026-11-26.
  - Se quitó la del bucket de datos. Ahora tiene solo `scrape_do_token`, con el mismo token, y la descripción nueva ("Loteria pipeline: scrape.do token").
  - La versión anterior quedó como `AWSPREVIOUS`, por si hay que volver atrás.
  - Con esto se cierra también el pendiente que había dejado PR-041 para la clave del bucket simple.
- **Lección:** una corrida manual prueba un cambio un día antes que el jueves y sin esperar un sorteo nuevo. El extractor no necesita bajar nada para leer el bucket: revisa si el sorteo ya está en plata, y esa lectura usa la misma variable que la escritura.
- **Respuesta corta para la charla:** "¿Qué guardas en Secrets Manager? Solo el token del proxy. Los nombres de buckets van en variables de entorno, que pone Terraform. Así, solo el componente que necesita el token puede leerlo: el rol del transformer ya no tiene acceso, y lo comprobé con el simulador de IAM."

### Lo que sigue

- [ ] **Sábado 2026-12-19 y martes 2026-12-22:** ver si llegan los pozos del 12-06 y el 12-09.
- [ ] **Jueves 2026-12-24:** la corrida de Santa Lucía, que es la primera escritura en `raw/` con el bucket de la variable de entorno si hay sorteo nuevo, y la tercera medición del arranque del job de calidad. Ese día también se renuevan los créditos de scrape.do.
- [ ] **Cerca del 2026-12-24:** PR-061.2 (quitar `dynamodb_table`), y después PR-061.3.
- [ ] **Cuando quiera:** ~~quitar el registro de Lake Formation del bucket de resultados de Athena~~ (hecho, PR-063), el state de bootstrap al bucket y comparar con Cost Explorer.

## Viernes 2026-12-18 (madrugada) — el bucket de resultados de Athena sale de Lake Formation (PR-063)

- **Qué era:** Lake Formation tenía registrado el bucket entero de resultados de Athena, con el rol `glue-crawler-role`, fuera de Terraform.
- **De dónde salió:** lo creó el stack viejo el 2025-07-11 (`terraform-lottery/Prod/lake_formation.tf`). Cuando PR-015 borró ese stack, el registro siguió vivo en AWS. El 12-17 anoté que lo habían registrado a mano en junio de 2026; eso estaba mal: junio es solo su última modificación.
- **Por qué no hacía nada:**
  - Un registro con rol propio necesita que el rol confíe en `lakeformation.amazonaws.com`. `glue-crawler-role` solo confía en `glue.amazonaws.com`, así que Lake Formation nunca pudo usarlo.
  - No tenía grants, y ninguna base ni tabla apunta a ese bucket.
  - Athena escribe los resultados de los dos workgroups con las credenciales IAM de quien consulta, no a través de Lake Formation.
- **Cómo se quitó:** el PR #220 trae solo el runbook; no hay Terraform. Claude lo mergeó y quitó el registro cuando se lo pedí: un solo `deregister-resource`, sin grants que revocar antes.
- **Verificación:** una consulta en cada workgroup. Cada una lee plata a través de los registros que se quedan y escribe su resultado en el bucket que ya no está registrado. `lottery-wg` dio 129 sorteos y `lottery-uy-wg` 13.084, las dos SUCCEEDED.
- **Cómo quedó Lake Formation:** registra solo `silver` y `uy/silver`, las dos con el rol de servicio de Lake Formation y en Terraform.
- **Lección:** un recurso fuera de Terraform puede llevar años sin hacer nada y nadie se entera, porque no falla. Revisar qué rol usa y si ese rol confía en el servicio que lo necesita es la forma rápida de saber si de verdad hace algo.
- **Respuesta corta para la charla:** "¿Qué registra Lake Formation? Solo las dos capas de plata. Había un tercer registro, heredado del Terraform viejo, que nunca funcionó porque su rol no confiaba en Lake Formation. Lo encontré en la revisión de diseño, comprobé que nada lo usaba y lo quité con un runbook."

### Lo que sigue

- [ ] **Esta noche (2026-12-18):** la corrida de Uruguay usa `lottery-uy-wg` en el paso del oro.
- [ ] **Sábado 2026-12-19 y martes 2026-12-22:** ver si llegan los pozos del 12-06 y el 12-09.
- [ ] **Jueves 2026-12-24:** la corrida de Santa Lucía (primera escritura en `raw/` por el camino nuevo de PR-062 si hay sorteo, y tercera medición del arranque del job de calidad).
- [ ] **Cerca del 2026-12-24:** PR-061.2 y después PR-061.3.
- [ ] **Cuando quiera:** ~~el state de bootstrap al bucket~~ (hecho, PR-064), Cost Explorer y decidir qué hacer con `legacy/terraform.tfstate` en el bucket del state.

## Viernes 2026-12-18 (madrugada) — el state de bootstrap al bucket (PR-064)

- **Qué era:** el stack `terraform/bootstrap/` crea el bucket del state y la tabla de locks. Su propio state vivía en un archivo local, en `.gitignore`, solo en mi laptop y sin copia: el mismo riesgo que el state que ya perdí antes de PR-004.
- **El orden:** mis notas decían hacerlo después de `use_lockfile` (PR-061). Claude me preguntó y elegí hacerlo antes: el backend de bootstrap usa solo el candado de S3, no la tabla de DynamoDB que él mismo maneja, así que el orden no importaba. Y así el state dejó de vivir solo en la laptop desde hoy.
- **Antes de tocar nada:** copia de respaldo del archivo local en `~/backups/loteria-bootstrap-state-2026-12-18/`, y un plan con el state local que dio `No changes` (5 recursos).
- **El PR (#222):**
  - `backend.tf` con la key `bootstrap/terraform.tfstate` y solo el candado de S3.
  - `backend.hcl.example`; el `backend.hcl` real queda en `.gitignore`, como en los otros dos stacks.
  - `make bootstrap` inicializa contra el bucket y pasa la key al final, como Uruguay.
  - El README explica la primera corrida en una cuenta nueva: como el bucket todavía no existe, se aplica local y después se migra. Claude comprobó en un directorio de prueba que, con `backend.tf` presente, Terraform no deja hacer el plan sin backend.
- **La migración (la hizo Claude cuando se lo pedí):** creó `backend.hcl` y corrió `terraform init -migrate-state -force-copy`.
  - El state quedó en el bucket (8.513 bytes, el mismo tamaño que el original).
  - Los mismos 5 recursos, con los mismos IDs que la copia de respaldo.
  - `make bootstrap` dio `No changes` y el candado de S3 funcionó.
  - Terraform dejó el archivo local vacío y una copia `.backup`; los dos se movieron a la carpeta de respaldo.
- **Cómo quedó el bucket del state:** `bootstrap/`, `main/` y `uy/`, más el `legacy/` viejo, que sigue siendo un hallazgo sin decidir.
- **Lección:** un state "chiquito y fácil de reconstruir" igual es un punto único de pérdida. Moverlo cuesta un PR y un `init`; perderlo cuesta una tarde de `import`.
- **Respuesta corta para la charla:** "¿Dónde vive el state de bootstrap, si él crea el bucket? En el mismo bucket. La primera vez en una cuenta nueva se aplica local, porque el bucket no existe; después se migra. Hasta diciembre era un archivo local sin copia, y lo moví."

### Lo que sigue

- [ ] **Esta noche (2026-12-18):** la corrida de Uruguay.
- [ ] **Sábado 2026-12-19 y martes 2026-12-22:** los pozos del 12-06 y el 12-09.
- [ ] **Jueves 2026-12-24:** la corrida de Santa Lucía y la tercera medición del arranque del job de calidad.
- [ ] **Cerca del 2026-12-24:** PR-061.2 (quitar `dynamodb_table`; también de mi `backend.hcl` local) y PR-061.3 (borrar la tabla desde bootstrap, ya con el state remoto, y la regla de lifecycle para los `.tflock`).
- [ ] **Cuando quiera:** Cost Explorer y decidir qué hacer con `legacy/terraform.tfstate`.

## Viernes 2026-12-18 (tarde) — el state `legacy/` borrado (PR-065) y Cost Explorer

### La corrida de Uruguay ya probó los cambios de la madrugada

La nota de arriba decía "esta noche (2026-12-18)", pero la corrida del 12-17 a las 23:30 de Montevideo arrancó a las 02:30 UTC del 12-18: después de PR-062, PR-063 y PR-064. Pasó por Fetch, Silver, ValidateSilver y BuildGold, y terminó SUCCEEDED. El oro se construyó con `lottery-uy-wg` sin el registro de Lake Formation.

### PR-065: el state `legacy/` sale del bucket del state

- **Qué era:** el state que PR-004 reconstruyó por import para `terraform-lottery/Prod`. PR-005 a PR-015 lo fueron vaciando, y nadie lo escribía desde el 2026-07-13.
- **Lo que tenía adentro (leí las 67 versiones):**
  - La última versión, **0 recursos gestionados**: solo 5 data sources. El máximo fue 65.
  - **Ningún secreto** en ninguna versión.
  - Ningún backend apuntaba a esa key.
- **Respaldo primero:** las 67 versiones en `~/backups/loteria-legacy-state-2026-12-18/`, con tamaño y MD5 comprobados contra S3 y un `MANIFEST.tsv`.
- **El paso (lo hizo Claude cuando se lo pedí, #224 y #225):**
  - Un solo `delete-objects`, armado con el listado del propio respaldo. Justo antes se comprobó que el listado vivo era idéntico.
  - Resultado: 67 borradas, sin errores. `legacy/` quedó vacío, y `bootstrap/`, `main/` y `uy/` sin cambios.
- **Por qué no `aws s3 rm`:** el runbook de PR-015 lo dejaba como "opcional" con `aws s3 rm`. En un bucket con versionado, eso solo agrega un delete marker y las 67 versiones quedan. Para borrar de verdad hay que borrar cada versión por su ID.
- **Pendiente mío:** mi `terraform/backend.hcl` local todavía nombra `legacy/` en un comentario. Borrarlo cuando haga PR-061.2.

### Cost Explorer frente a la estimación de la Parada 13

Uso diciembre porque es el primer mes con solo este proyecto en la cuenta: antes estaban cripto, IoT y SageMaker. Diciembre todavía figura como "estimado" hasta que cierre el mes.

| Pieza | README | Real (ritmo de diciembre) |
|---|---|---|
| Alarmas de CloudWatch | $1,40 (14) | **~$0,30**: son 13 y las primeras 10 son gratis siempre |
| Job nocturno de GX de Uruguay | $0,60 | $0,54 (18 corridas, 147 DPU-segundos de promedio) |
| Secrets Manager | $0,40 | $0,40 |
| Crawlers y jobs de Santa Lucía | $0,70 | ~$0,26 a $0,30 (unos $0,06 por jueves) |
| S3 | centavos | **~$0,36**, casi todo requests de escritura y listado |
| DynamoDB, ECR, Athena | centavos | ~$0,08 |
| Snapshots de RDS (no estaban en la estimación) | — | ~$0,12 |
| **Total** | **~$3,10** | **~$2,10 al mes** |

- **Base diaria:** unos $0,05 (GX de Uruguay $0,018, secreto $0,013, S3 $0,012, RDS $0,004), más unos $0,06 cada jueves.
- **Por qué sobraba la estimación:** no contaba la capa gratis de las alarmas. Cost Explorer muestra CloudWatch en $0 a mitad de mes porque las 10 alarmas gratis se consumen primero.

### ¿De dónde salen los requests de S3?

- Son unos 2.400 requests de escritura y listado al día, todos los días, y algo más los jueves.
- **Lo descartado:** no hay logs de acceso ni métricas de requests en ningún bucket, y nada más de la cuenta escribe en S3.
- **La explicación más probable:** las tablas de plata de Uruguay usan *partition projection* con años de 2006 a 2040, o sea 3 juegos × 35 años = 105 prefijos por tabla.
  - Athena hace un LIST por cada prefijo proyectado, aunque esté vacío (2027 a 2040 lo están).
  - Las 6 consultas del oro leen 8 tablas entre todas, así que son unos 740 LIST por noche solo para empezar.
  - A eso se suma lo que escriben los CTAS y lo que lista el job de GX.
- **No está medido:** medirlo costaría casi lo mismo que el gasto (métricas de requests o eventos de datos de CloudTrail por un día). Achicar el rango a 2027 ahorraría unos $0,10 al mes, a cambio de subirlo cada año.
- **Decidido (2026-12-21): el rango se queda en 2006–2040.** Las tablas proyectadas por año son 4: `draws`, `draw_numbers` y `prizes` (3 juegos × 35 años = 105 prefijos cada una) y `quarantine` (35). El rango sale de `scripts/uy_catalog_schema.py`. Los años vacíos, 2027 a 2040, son el 40 % de los prefijos: con los ~740 LIST por noche, el desperdicio es de 5 a 10 centavos al mes, menos de $1,20 al año. Tampoco explica los ~2.400 requests diarios.
  - **Por qué no achicarlo a 2027:** si un enero se me olvida subirlo, la Lambda escribe el año nuevo en S3 pero Athena no lo ve. El oro se reconstruye cada noche sin esos sorteos y nada falla. Es el peor tipo de falla para este pipeline: perder datos sin enterarse.
  - **Por qué no una proyección por fecha con `NOW`:** `year` es una proyección `integer`, y esa no acepta `NOW`. Habría que cambiar el tipo de proyección y revisar las consultas del oro que comparan `year` como número. Es mucho trabajo y mucho riesgo por centavos.
  - **El aviso ya existe:** `tests/unit/sorteos/test_uy_catalog.py` empieza a fallar en 2039 (pasa mientras el año sea ≤ 2038), con tiempo de sobra antes del límite.
  - **El porcentaje de particiones llenas solo sube:** hoy es 60 % (63 de 105), arriba del 50 % que pide AWS, y cada año se llenan 3 prefijos más. En 2040 llega al 100 %.
  - **Respuesta corta para la charla:** "¿Por qué proyectas hasta 2040 si estamos en 2026? Porque achicarlo ahorra unos centavos al mes y me obliga a acordarme de subirlo cada enero. Si se me olvida, Athena deja de ver el año nuevo sin dar ningún error. Prefiero pagar los LIST vacíos. Un test me avisa dos años antes de llegar al límite."

### Hallazgo: dos snapshots viejos de RDS

- `lottery-db-dev-snapshot` y `lottery-db-prod-snapshot`, del 2025-06-09. Son MySQL 8.0 de 20 GB cada uno, sin cifrar, no compartidos, y quedan fuera de Terraform.
- Ya no queda ninguna instancia de RDS: el código se borró en `af028e77` (2025-06-10).
- Tablas, según el historial de git: `Header`, `Body`, `Premios`, `calendar_sorteos` y `letter_combinations` (la carga de diciembre de 2024).
- **Decidido:** respaldarlos y borrarlos con un runbook. Antes hay que ver qué tienen y compararlo con plata: si tienen sorteos que plata no tiene, esos datos no se pueden recuperar de otro lado, porque el sitio borra los sorteos a los ~6 meses.

### Respuesta corta para la charla

"¿Cuánto cuesta? Unos $2 al mes en AWS para los dos países, medido en Cost Explorer en diciembre. Mi estimación decía $3 porque no conté que las primeras 10 alarmas son gratis. Casi todo es costo fijo: el secreto, las alarmas y el job nocturno de calidad. El oro de Uruguay, que se reconstruye entero cada noche, cuesta menos en Athena que en los LIST de S3 que hace para leer las particiones."

### Lo que sigue

- [ ] **Snapshots de RDS:** ver qué tienen, compararlos con plata, respaldarlos y borrarlos con un runbook.
- [ ] **Sábado 2026-12-19 y martes 2026-12-22:** los pozos del 12-06 y el 12-09.
- [ ] **Jueves 2026-12-24:** la corrida de Santa Lucía y la tercera medición del arranque del job de calidad.
- [ ] **Cerca del 2026-12-24:** PR-061.2 (también mi `backend.hcl` local) y PR-061.3.
- [ ] **Principios de enero de 2027:** ver la factura cerrada de diciembre y confirmar los ~$2,10.

## Lunes 2026-12-21 — PR-061 terminado, notebooks fuera y la fase 3

### Repaso de pendientes

Revisé los hallazgos de las 13 paradas. Solo quedaba uno abierto, el de los notebooks, y hoy se cerró. Lo que sigue abierto son verificaciones con fecha y decisiones mías (ver "Lo que sigue" al final). Los snapshots de RDS se borraron el 12-19 con PR-066 (#227 y #228): no tenían ninguna tabla de usuario.

### La fase 3: Estados Unidos y Brasil, después de ML (#229)

- **Qué es:** lo hablé con Claude Duet, que abrió el PR #229. Solo toca el README. Claude lo revisó (14 checks en verde, sin conflictos) y lo mergeó.
- **El alcance:** cuando las primeras piezas de ML ya corran sobre Santa Lucía y Uruguay, entran **Estados Unidos (Powerball y Mega Millions)** y **Brasil (Mega-Sena)**. Argentina, Chile y México quedan diferidos.
- **Cómo:** un adaptador por país y juego sobre `src/sorteos/core/`, igual que `uy/`; el mismo modelo de plata, con `game_rules` por fechas de vigencia; un stack de Terraform por país (`us/`, `br/`) y el mismo gate de GX antes del oro.
- **El riesgo a medir primero:** algunas fuentes de Brasil solo responden a IPs brasileñas, y eso bloquearía una Lambda en `us-east-1`. Se mide antes de escribir código, como se hizo con Uruguay en `docs/uruguay/FINDINGS.md`.
- **El nombre:** en el README dice "phase 3" en inglés a propósito, porque `roadmap-ml.md` ya tiene una "Fase 3" (SageMaker).
- **Antes de un país nuevo:** subir lo común de las Lambdas de `uy/` a `core/` (Parada 2). Si no, cada país las copia.
- **Respuesta corta para la charla:** "El tercer país no es para tener más datos. Es la prueba de que el núcleo no depende del país: si agregar Brasil me obliga a tocar `core/`, el diseño falló."

### Pozos del 5 de Oro: el del 12-06 se perdió

Lo revisé en el manifiesto de DynamoDB, solo leyendo:

| Sorteo | Intentos | Último intento | Estado |
|---|---|---|---|
| 12-06 | 14 | noche del 12-19 | **Perdido:** nunca apareció el link de pozos |
| 12-09 | 12 | noche del 12-20 | Sin link. Le quedan los intentos del 12-21 y el 12-22 |

- El sitio sí publica los pozos nuevos (12-13, 12-16 y 12-20), pero no vuelve a completar las páginas viejas. Lo más probable es que el 12-09 termine inferido, como el 12-02 y el 12-06.

### Los notebooks que leían `processed/` (#230)

- Borré `lottery_eda_sagemaker`, `processed_vs_downloaded` y `visualization_sorteos_premios`. Ninguno podía correr, nadie los usa, y ML va a leer de oro.
- `eda_2024-01_2025.md` enlazaba a uno de ellos para una tabla con las ciudades de los top 10 vendedores. Quité ese enlace. No copié la tabla al documento porque nombra a personas particulares; sigue en el historial de git.
- Quedan `EDA_premios` y `EDA_sorteos`, que leen CSV locales.

### PR-061 terminado: el candado del state vive solo en S3

- **Paso 2 (#231):** quité `dynamodb_table` de los dos `backend.tf` y de `backend.hcl.example`.
  - **Por qué no esperé al 12-24:** el periodo con dos candados protege contra código viejo que todavía use solo DynamoDB, corriendo al mismo tiempo que el nuevo. Ese código ya no existía: no había PRs abiertos ni worktrees, el CI nunca inicializa un backend (`-backend=false`), el stack principal ya había aplicado con los dos candados y Uruguay ya había planeado con los dos.
  - **Una guarda nueva:** `make tf-init` y `make uy-tf-init` rechazan un `backend.hcl` que todavía tenga `dynamodb_table`. Un `-backend-config` agrega esa línea al bloque `backend` sin avisar, así que, con la tabla borrada, todos los planes habrían fallado.
  - **Mi `backend.hcl` local:** Claude borró la línea de `dynamodb_table` y el comentario viejo de `legacy/`, y corrió el `init -reconfigure`. Los dos planes dieron `No changes`, sin el aviso de `Deprecated Parameter`.
- **Paso 3 (#233):** la tabla salió de bootstrap.
  - Plan guardado `1/0/1`, aplicado desde el árbol principal: 1 agregado (las reglas de lifecycle) y 1 destruido (la tabla). La tabla solo tenía 3 ítems `-md5`, sin ningún candado, así que no hacía falta respaldarla.
  - **Las reglas de lifecycle:** una por stack (`bootstrap`, `main`, `uy`) sobre el prefijo completo `<key>/terraform.tfstate.tflock`. Cada plan deja una versión vieja y un delete marker en su `.tflock`. Las reglas borran esas versiones al día siguiente y quitan los delete markers que quedan solos. Las versiones del state no se tocan, se guardan para siempre. Lifecycle filtra por prefijo, no por sufijo; por eso va la key completa.
  - **Checkov:** ningún hallazgo nuevo. Salió del baseline la entrada de la tabla, y `CKV2_AWS_61` ("el bucket no tiene lifecycle") ahora pasa en el bucket del state.
  - **Verificación:** la tabla responde `ResourceNotFoundException`, las 3 reglas están `Enabled` y bootstrap, principal y Uruguay dan `No changes`. El resultado quedó en el tracker y en el runbook (#234).
- **Lección (worktree):** el primer plan del stack principal en el worktree quería destruir la suscripción de correo de las alarmas. No era el cambio: `terraform.tfvars` está en `.gitignore` y no se copia a un worktree, así que `alert_email` quedaba vacío. Con el archivo copiado, el plan salió limpio. Un plan raro en un worktree puede venir de un archivo que falta, no del código.
- **Respuesta corta para la charla:** "¿Cómo bloqueas el state? Con un archivo `.tflock` en el mismo bucket del state, la forma que recomienda Terraform desde la versión 1.11. Lo migré en tres pasos: los dos candados a la vez, después solo S3, después borrar la tabla. En ningún momento dos personas pudieron tener candados distintos sobre el mismo state. Una guarda en el Makefile impide que alguien vuelva a meter la tabla sin darse cuenta."

### SSM frente a Secrets Manager (#232)

- Quedó anotado como pendiente en la Parada 13: comparar pros y contras antes de decidir. El dato que más pesa: Secrets Manager tiene una ventana de recuperación de 7 a 30 días al borrar, y en SSM el borrado es inmediato.
- **Analizado y decidido el mismo día:** migrar a SSM después de la corrida del 24-12. No hace falta `kms:Decrypt` con `aws/ssm`, SSM guarda 100 versiones (sin `AWSPREVIOUS`) y el borrado inmediato pesa poco porque el token se recupera de scrape.do. Todo en la Parada 13.

### El calendario de fin de año (Santa Lucía)

Santa Lucía sortea los sábados. El jueves es el día en que corre el pipeline (12:00 de Guatemala), para traer el sorteo del sábado anterior.

| Fecha | Sorteo | Qué pasa |
|---|---|---|
| Sáb 12-19 | Ordinario 3147 | Ya se jugó. Todavía no está en el lake: la corrida del 12-17 fue antes |
| **Jue 12-24** | — | Nochebuena: **la corrida debería traer el 3147** |
| Sáb 12-26 | **No hay sorteo** (Navidad) | |
| Mié 12-30 | Ordinario 3148 | El último del año, en miércoles |
| Jue 12-31 | — | Si el sitio todavía no publicó el 3148, trae 0 sorteos nuevos sin que sea un error. Entra el 7 de enero |

- Si el sitio no funciona en Nochebuena, no se pierde nada: lo guarda unos 6 meses y la corrida siguiente lo trae.

### Lo que sigue

- [x] ~~Martes 2026-12-22: el último intento por los pozos del 12-09~~: no llegaron (ver la sección del 2026-12-23).
- [x] ~~Jueves 2026-12-24: la corrida de Santa Lucía~~: en verde, con el 3147 (ver la sección del 2026-12-24).
- [x] ~~Cerca del 2026-12-23: ver que las reglas de lifecycle limpiaron las versiones viejas de los `.tflock`~~: confirmado el 2026-12-24.
- [ ] **Jueves 2026-12-31:** puede traer 0 sorteos (el 3148 es del miércoles 30).
- [x] ~~El análisis de SSM frente a Secrets Manager~~: hecho el 2026-12-21, se migra (Parada 13).
- [x] ~~Después de la corrida del 24-12: migrar el token a SSM~~: desplegado el 2026-12-24 (PR-070).
- [x] ~~Decidir el rango de proyección de Uruguay~~: hecho el 2026-12-21, se queda en 2006–2040 (ver "¿De dónde salen los requests de S3?" en la sección del 2026-12-18).
- [ ] **Principios de enero de 2027:** ver la factura cerrada de diciembre y confirmar los ~$2,10.
- [ ] **Mediados de enero de 2027:** el calendario oficial 2027 de Santa Lucía y repetir el cruce con plata.

## Miércoles 2026-12-23 — pozos cerrados, una CVE sin parche y un laboratorio viejo

### Pozos del 5 de Oro: el del 12-09 también se perdió

- La noche del 12-22 fue el intento 14 y último. La página sigue igual que el primer día, sin el link de pozos.
- **Balance final:** 3 sorteos sin pozos publicados (12-02, 12-06 y 12-09). Los del 12-13, 12-16 y 12-20 sí llegaron.
- Lo demás de Uruguay está bien: las últimas 6 noches terminaron en SUCCEEDED, y la última tuvo 0 en cuarentena y 0 huecos abiertos. Las 13 alarmas están en `OK`.

### Las reglas de los `.tflock`: van bien, falta confirmar

- Las 3 reglas están activas y ya no quedan versiones del 12-18.
- Las 11 versiones del 12-21 seguían ahí. Es normal: con `NoncurrentDays: 1`, S3 redondea a la medianoche UTC siguiente, así que se podían borrar recién desde hoy a las 00:00 UTC, y el borrado es asíncrono.

### PR-067: una CVE de `pillow` que no tiene arreglo (#239)

- **Qué pasó:** `deps audit` se puso en rojo en `master` justo después de mergear el #238 (Dependabot, dos GitHub Actions). No fue culpa del PR: CVE-2026-137940 se publicó el 12-22.
- **El problema:** el check es obligatorio y no existe una versión corregida. 13.0.0 es la última y también está afectada. Sin hacer nada, ningún PR podía entrar.
- **Por qué la acepté:** el error está en `ImageMath` y solo tumba el proceso. `pillow` va únicamente en la imagen de silver de Uruguay, para `pdfplumber`, y ni mi código ni las librerías del PDF usan `ImageMath`.
- **Cómo:** `--ignore-vuln` con ese único ID y el motivo al lado. Cualquier otra CVE sigue haciendo fallar el check.
- **Respuesta corta para la charla:** "¿Qué haces con una vulnerabilidad que no tiene parche? Primero miro si el código afectado se usa. Aquí no se usa, así que la acepto por su ID, con el motivo escrito junto a la excepción y la condición para quitarla. Lo que no hago es apagar el check."

### Hallazgo: Dependabot no revisa Python desde el 23 de noviembre

- Fallaron las 6 corridas de `pip` desde entonces. La última no encontró `requirements/uy-fetch.lock`, que `uy-silver.txt` usa como restricción (`-c`). No sabía por qué empezó ese día; la causa está en la sección del 2026-12-24.
- **Qué se pierde:** los PRs con versiones nuevas. Las vulnerabilidades sí se revisan, porque `deps audit` corre cada semana sobre los `.lock`.
- **Consecuencia:** nada me va a avisar cuando salga el `pillow` corregido.
- **Lección:** un bot que falla en silencio se parece a un bot que no tiene nada que proponer.

### Un laboratorio viejo en la misma cuenta

- Encontré recursos de `serverless-task-api-project` que no recordaba. Las fechas y el código apuntan a mi repo `AWS_Community_Builder_Modular_Lab` (marzo de 2026), no a la lotería.
- Eran una API HTTP pública, una Lambda, una tabla vacía, un bucket con 3 archivos de prueba, un grupo de usuarios de Cognito, un rol, 2 políticas y 2 grupos de logs. La Lambda no se usaba desde marzo.
- **Lo que hizo Claude cuando se lo pedí:** respaldó los 3 archivos (MD5 comprobado), el código y la configuración en `~/backups/serverless-task-api-2026-12-23/`, y después borró todo. El usuario de prueba de Cognito no quedó en el respaldo.
- **Lección:** al terminar un laboratorio, `terraform destroy` el mismo día. Aquí no encontré el state, y hubo que borrar recurso por recurso.

### Lo que sigue

- [x] ~~Jueves 2026-12-24: la corrida de Santa Lucía~~: en verde, con el 3147 (ver la sección del 2026-12-24).
- [x] ~~12-24 o 12-25: confirmar que S3 borró las versiones viejas de los `.tflock`~~: confirmado el 12-24. No queda ninguna versión en los 3 stacks, solo un delete marker en cada uno, que la misma regla debería quitar.
- [x] ~~Después de la corrida del 24-12, si sale bien: migrar el token a SSM~~: desplegado el 2026-12-24 (PR-070).
- [ ] **Jueves 2026-12-31:** puede traer 0 sorteos (el 3148 es del miércoles 30).
- [x] ~~Cuando quiera: arreglar la parte de Python de Dependabot~~: hecho el 2026-12-24 (PR-068).
- [ ] **Cuando salga un `pillow` corregido:** subirlo en `uy-silver.txt`, correr `make uy-silver-lock` y quitar la excepción.
- [ ] **Principios de enero de 2027:** ver la factura cerrada de diciembre y confirmar los ~$2,10.
- [ ] **Mediados de enero de 2027:** el calendario oficial 2027 de Santa Lucía y repetir el cruce con plata.

## Jueves 2026-12-24 — la corrida de Nochebuena, Dependabot arreglado y el token en SSM

### La corrida de Santa Lucía: el 3147 entró

- `SUCCEEDED`, de 18:00:37 a 18:06:48 UTC. Las 13 alarmas quedaron en `OK`.
- **`raw/`:** se escribió el archivo del 3147. Es el primer sorteo nuevo que entra desde que el bucket salió del secreto (PR-062), así que ese camino queda comprobado.
- **Gate de calidad:** PASS, sin expectativas fallidas. 130 sorteos y 136.597 premios.
- **Oro:** las 7 tablas cambiaron juntas a la generación `20261224T180636Z`.

| Tabla de oro | 12-17 | 12-24 |
|---|---|---|
| `gold_draw_summary` | 129 | 130 |
| `gold_winning_number_frequency` | 67.788 | 67.930 |
| `gold_terminations` | 100 | 100 |
| `gold_letters_distribution` | 32 | 32 |
| `gold_geo_winnings` | 170 | 170 |
| `gold_vendor_leaderboard` | 1.079 | 1.079 |
| `gold_time_series` | 31 | 31 |

### Arranque del job de calidad: tercera medición

| | 12-11 | 12-17 | 12-24 |
|---|---|---|---|
| Primera línea del script | 87 s | 86 s | **86 s** |
| Duración del job (`ExecutionTime`) | 103 s | 84 s | 82 s |

- Las tres mediciones con el zip de wheels son casi iguales, así que ya se puede bajar `dq_timeout_minutes` de 60. La propuesta es 15 (hecho el mismo día, PR-069).
- **Ojo:** no alcanza con cambiar el número. La variable rechaza valores menores a 30, por los arranques de casi 22 minutos de septiembre, cuando GX se instalaba desde PyPI. El PR tiene que cambiar también esa validación y su explicación.

### PR-068: Dependabot vuelve a revisar Python (#241)

- **La causa:** Dependabot solo descarga una restricción `-c` si el archivo termina en `.txt` o `.in`. `uy-fetch.txt` y `uy-silver.txt` apuntan a un `.lock`, así que ese archivo nunca llegaba, `pip` fallaba y se caía la corrida completa, también para Santa Lucía.
- **Por qué empezó el 23 de noviembre:** ese día el #175 llevó los archivos de Uruguay a `master`.
- **El arreglo:** 4 archivos más en `exclude-paths`, los 3 `uy-*.txt` y `glue-5.0-base.txt`. Excluir solo el último no servía: `uy-dq.txt` lo referencia, y Dependabot también falla si un archivo incluido apunta a uno excluido.
- **Cómo se probó:** Claude corrió la herramienta oficial de Dependabot en local con las dos configuraciones. La vieja falló igual que en GitHub y la nueva terminó bien. Después del merge, la corrida real salió en verde, la primera desde el 16 de noviembre.
- **Lo que cuesta:** las versiones de Uruguay las subo a mano. `deps audit` sigue revisando sus vulnerabilidades.
- **Respuesta corta para la charla:** "¿Cómo pruebas un cambio en la configuración de un bot? Lo corro en local con las dos configuraciones. Primero tiene que fallar la vieja con el mismo error que veo en GitHub; si no, no estoy probando mi problema. Después tiene que pasar la nueva."

### PR-069: el job de calidad se corta a los 15 minutos (#243)

- **El dato que faltaba:** Glue guarda el historial de las 27 corridas del job, así que no hacía falta decidir solo con tres mediciones.

| Corridas | La más lenta, de principio a fin |
|---|---|
| 2 del 16 de septiembre (GX desde PyPI) | 1.307 s, casi 22 minutos |
| 21 entre el 17-09 y el 10-12 (GX desde PyPI) | 174 s |
| 4 desde el 11-12 (zip de wheels) | 116 s |

- 15 minutos son cinco veces la más lenta de las últimas 25. La validación pasó de un mínimo de 30 a uno de 5.
- **Aplicado:** `0/1/0`, y el plan posterior dio `No changes`.
- **El riesgo que acepto:** si un arranque vuelve a tardar 20 minutos, llega una alerta falsa de calidad y el oro no se reconstruye. El oro anterior queda en su lugar, y se arregla subiendo el valor y volviendo a correr.

### PR-070: el token de scrape.do vive en SSM (#244)

- **El parámetro:** `/loteria/prod/scrape_do_token`, un `SecureString` con la llave `aws/ssm`. Claude lo creó con una copia del token y comparó los dos valores sin mostrarlos: iguales.
- **El código:** `get_scrape_do_token()` lee de SSM. El valor es el token solo, sin JSON.
- **Los permisos:** el rol del extractor puede leer ese parámetro y ya no puede leer el secreto (comprobado con el simulador de IAM). No hizo falta `kms:Decrypt`, como había anotado en la Parada 13.
- **Terraform nunca lee el token:** arma el ARN con el nombre. Tampoco busca el secreto, así que borrarlo después no rompe ningún plan.
- **Aplicado:** el plan decía `0/5/0` y el apply `0/4/0`. La diferencia es `gold_purge`, el cambio fantasma de siempre. El plan posterior dio `No changes`.
- **La corrida manual:** `verify-070`, en verde de principio a fin (6 minutos).
  - El extractor arrancó de cero con el token de SSM y scrape.do respondió HTTP 200 dos veces. No bajó nada porque el 3147 ya estaba en el lake.
  - El gate dio PASS con las mismas filas, y las 7 tablas de oro quedaron con los mismos números en la generación `20261225T025154Z`.
  - Fue también la primera corrida con el timeout de 15 minutos: la primera línea del script salió a los 94 s y el job terminó en 120 s.
- **La rotación cambió:** el procedimiento nuevo está en el §5 de `docs/runbooks/PR-070-token-to-ssm.md`. Para volver atrás hay que leer la versión vieja y escribirla como una nueva.
- **El secreto viejo sigue ahí** como respaldo. Mientras exista, sigue costando $0,40 al mes.
- **Respuesta corta para la charla:** "¿Cómo migras un secreto sin cortar el servicio? Primero copio el valor al lugar nuevo y compruebo que sea igual, sin mostrarlo. Después cambio el código y el permiso juntos, y lo pruebo con una corrida real. El secreto viejo queda como marcha atrás hasta que una corrida programada salga bien, y se borra con una ventana de 30 días."

### El CI que no arrancaba

- Los checks del #244 quedaron parados unos minutos. Hubo dos pushes con 5 segundos de diferencia, el CI permite una corrida por PR, y la primera se quedó atascada a medio cancelar, con un job en cola sin máquina asignada. La segunda esperaba a que terminara.
- Se soltó sola a los pocos minutos y pasó en verde. No era el código.
- **Lección:** si los checks de un PR no se mueven, mirar si hay una corrida anterior del mismo PR sin cerrar. Otro push no ayuda, porque entra en la misma cola.

### Lo que sigue

- [ ] **Jueves 2026-12-31:** la primera corrida programada con el token en SSM y el timeout de 15 minutos (la manual del 24-12 ya salió en verde). Puede traer 0 sorteos (el 3148 es del miércoles 30), y aun así prueba las dos cosas.
- [ ] **Después de ese jueves, si sale en verde:** borrar el secreto `lottery_secret_prod_2` con la ventana de 30 días (§6 del runbook de PR-070) y quitar la fila de Secrets Manager de la tabla de costos del README.
- [ ] **Cuando salga un `pillow` corregido:** subirlo en `uy-silver.txt`, correr `make uy-silver-lock` y quitar la excepción. Lo tengo que mirar yo: Dependabot no revisa ese archivo.
- [ ] **Principios de enero de 2027:** ver la factura cerrada de diciembre y confirmar los ~$2,10.
- [ ] **Mediados de enero de 2027:** el calendario oficial 2027 de Santa Lucía y repetir el cruce con plata.
