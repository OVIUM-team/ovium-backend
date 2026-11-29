# API de OVIUM

Desde la raíz del proyecto, con Python 3.10 o superior:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -m uvicorn app.main:app --reload
```

En otra terminal:

```sh
curl -fsS http://127.0.0.1:8000/health
```

La respuesta esperada es HTTP 200 con `{"status":"ok"}`.
`/health` comprueba que la aplicación responde y funciona sin una base de datos.

La configuración lee `DATABASE_URL` y `JWT_SECRET` del entorno o de
`.env`. Las variables del entorno tienen prioridad. Completa esos valores
cuando integres la base de datos y la autenticación. Guarda los valores
locales en `.env`, que Git ignora.

`app/routes` contiene los endpoints. Usa `app/models` para los modelos de
persistencia y `app/schemas` para los esquemas de entrada y salida.
Para Docker Compose, el punto de entrada es `app.main:app`. Inicia Uvicorn
con `--host 0.0.0.0` dentro del contenedor.

## Portal web

Configura `CORS_ORIGINS` como lista JSON de orígenes exactos del portal. Para
Vite en local, `.env.example` ya incluye `CORS_ORIGINS=["http://localhost:5173"]`.
Copia ese valor a `.env` si ya tienes uno y reinicia la API. En despliegue, usa el origen HTTPS del portal, sin ruta ni barra final.
Si la lista está vacía, las peticiones desde otros orígenes quedan bloqueadas
por el navegador.

## Autenticación y datos

- `POST /auth/login` recibe `username` (el correo de la cuenta) y `password`.
  Devuelve un JWT de 30 minutos con el rol y los ranchos.
- `GET /auth/session` valida `Authorization: Bearer <token>`.
- Configura `JWT_SECRET` con un valor aleatorio de al menos 32 bytes. Para
  SQL Server, usa el dialecto `mssql+pyodbc` con Microsoft ODBC Driver 18.
  El servidor requiere el esquema creado por las migraciones del equipo.
- Las tablas declaradas en `app/models` mapean las columnas del diagrama ER.
  La API no crea tablas al arrancar. Las migraciones deben garantizar un
  rancho por propietario, correos únicos e identificadores oficiales únicos.

## Ranchos y animales

- `GET /ranchos` lista los ranchos visibles. El productor puede crear su rancho
  con `POST /ranchos` y registrar subcuentas con `POST /ranchos/{id}/ramas`.
  Las cuatro autorizaciones de cada rama empiezan deshabilitadas por defecto.
- Los endpoints de animales están bajo `/ranchos/{id}/animales`. El listado
  filtra por `sexo`, `raza_id` y `estado`. `PUT` reemplaza los datos y la lista
  de identificadores en una transacción. `POST /{animal_id}/baja` registra
  fecha y motivo y conserva el animal.
- Una madre o un padre desconocido se representa con `null`. Un progenitor
  externo conocido se registra en el mismo inventario con sus datos de
  criador o propietario. La API no cruza datos entre ranchos.
- La arquitectura contempla una sola asociación que puede leer todos los
  ranchos. Un técnico lee sus ranchos afiliados. Para una rama, la API
  verifica la membresía y el permiso correspondiente en cada petición.

Para correr las pruebas de integración con una base SQLite temporal:

```sh
python -m pip install httpx httpx2
python -m unittest discover -s tests -v
```

## Entorno local con Docker Compose

En Windows, abre Docker Desktop en modo de contenedores Linux. Desde PowerShell
en la carpeta `ovium-backend`, copia la configuración si todavía no tienes
un archivo `.env`:

```powershell
Copy-Item .env.example .env
```

Edita `.env` y asigna a `MSSQL_SA_PASSWORD` una contraseña local de al menos
8 caracteres que combine mayúsculas, minúsculas, números y símbolos. Puedes
ponerla entre comillas simples para evitar que Compose interprete símbolos
como `$`. Si ya tienes `.env`, agrega esta variable a tu archivo.

Para verificar la conexión desde la API, copia el ejemplo comentado de
`DATABASE_URL` de `.env.example` a `.env`. Quita el `#` y cambia
`TU_CLAVE_CODIFICADA` por la contraseña de `sa` codificada para URL.
En PowerShell puedes obtenerla con `[uri]::EscapeDataString('tu contraseña local')`.
El ejemplo usa `master` para la prueba inicial. Para usar las rutas de la API,
configura la base de Ovium con las migraciones aplicadas y define `JWT_SECRET`.

```powershell
docker compose up --build -d --wait
docker compose ps
Invoke-RestMethod http://localhost:8000/health
```

SQL Server Express conserva sus datos en el volumen `sqlserver-data`. Desde
Windows, las herramientas de SQL Server y Alembic pueden conectarse a
`127.0.0.1,1433`. Desde la API en Docker, el servidor es `db:1433`.

`/health` verifica que la API responda por HTTP. Para verificar también el
driver y la conexión a SQL Server usando `DATABASE_URL`, ejecuta lo siguiente
desde PowerShell en el backend:

```powershell
docker compose exec -T api python -c "from app.config import Settings; from sqlalchemy import create_engine, text; url = Settings().database_url; assert url, 'Define DATABASE_URL en .env'; engine = create_engine(url, connect_args=dict(timeout=5)); conn = engine.connect(); result = conn.execute(text('SELECT 1')).scalar_one(); conn.close(); engine.dispose(); print(result)"
```

La consulta debe imprimir `1`.

Para levantar también el portal, coloca ambos repositorios en la misma carpeta,
con los nombres `ovium-backend` y `ovium-web`. En el repo web usa
`feature/proyecto-web-base` o una rama que ya incluya ese proyecto, y conserva
`http://localhost:5173` en `CORS_ORIGINS` del backend. Desde `ovium-backend`:

```sh
docker compose --profile web up --build -d --wait
```

Abre http://localhost:5173. Para ver los registros usa `docker compose logs`.
Para detener los servicios conservando los datos usa
`docker compose --profile web down`.

## Pesajes

`GET /ranchos/{rancho_id}/animales/{animal_id}/pesajes` devuelve la edad
actual y el historial cronológico. `POST` en la misma ruta registra `fecha`,
`tipo` y `peso` en kg. Los tipos del catálogo son `nacimiento`, `destete`,
`120_d`, `150_d` y `evaluacion`. Se puede enviar un UUID de captura, el peso
de evaluación y la circunferencia testicular.

La edad se expresa en meses calendario completos y días sobrantes. Sin
fecha de nacimiento, la edad es nula. La GDP se expresa en kg/día con cuatro
decimales y se calcula contra la fecha anterior de pesaje. Cuando hay
varios pesajes en esa fecha, se usa el primero por UUID para mantener un
resultado estable. La primera fecha del historial tiene GDP nula. La edad
actual usa la fecha de Ciudad de México y se recalcula en cada consulta.

### Alertas de destete

Aplica las migraciones con `alembic upgrade head` antes de iniciar la API.
La API busca partos elegibles al iniciar y después cada 300 segundos.
Configura `WEANING_ALERT_INTERVAL_SECONDS` para cambiar ese intervalo o usa
`0` para desactivar la generación en ese proceso.

- `GET /ranchos/{ranch_id}/alertas/destete` lista las alertas pendientes que ya se generaron.
- `POST /ranchos/{ranch_id}/alertas/destete/{parto_id}/confirmar` cambia a la madre de lactancia a mantenimiento y responde con 204.

## Migraciones y datos semilla (Diana)

Instala `requirements.txt` y configura `DATABASE_URL` en `.env` para una base
SQL Server **vacía**. En Windows se puede usar LocalDB con autenticación integrada:

```text
DATABASE_URL=mssql+pyodbc://@localhost/OviumPruebas?driver=ODBC+Driver+18+for+SQL+Server&trusted_connection=yes&TrustServerCertificate=yes
```

El ejemplo anterior corresponde a una instancia local normal. Para LocalDB,
`python scripts/create_test_database.py` crea una base nueva con nombre
`OviumPruebas_<id>` y devuelve su URL exacta. Requiere LocalDB instalado y la
instancia `MSSQLLocalDB` iniciada (`sqllocaldb start MSSQLLocalDB`). No borra ni
reutiliza bases existentes. `TrustServerCertificate=yes` es solo para estas
pruebas locales; en despliegue se debe validar el certificado del servidor.

```sh
python -m alembic upgrade head
python -m alembic current
```

Revisiones, en orden:

1. `0001_nucleo`: usuarios, ranchos, membresías, razas, animales e identificadores.
2. `0002_eventos`: catálogos, partos, crías, pesajes, destetes, bajas, sanidad y fotos.
3. `0003_auditoria`: correcciones inmutables y operaciones de sincronización con ID único.
4. `0004_ajuste_modelo`: mediciones de evaluación y lactancia de 60/75/90 días (75 por defecto).
5. `0005_alerta_destete`: alertas de destete por parto (ver *Alertas de destete*).

El [modelo ER actualizado](docs/MODELO-ER.md) describe las columnas y relaciones.
No se usa `metadata.create_all` para desplegar. Las revisiones contienen sus
propias definiciones congeladas y no importan los modelos actuales.

**Bases preexistentes:** estas migraciones iniciales no convierten el script
experimental `base_datos.sql` (tablas PascalCase e IDs enteros) ni bases creadas
manualmente. No ejecutes `stamp head` para saltarte esa diferencia. Se requiere
un respaldo, comparación del esquema y un plan de conversión separado. Los
días de lactancia existentes fuera de 60/75/90 provocan un error explícito en
la revisión 0004; no se sustituyen silenciosamente.

### Datos ficticios de desarrollo

Después de migrar, define `DEMO_PASSWORD` en el entorno (mínimo 12 caracteres)
y ejecuta:

```sh
python -m app.seed --demo
```

El script crea catálogos de razas ovinas, partos de simple a quíntuple,
concepción MN/IA/TE, tipos de pesaje y un rancho demo con estas cuentas:

| Rol de sesión | Correo |
|---|---|
| Productor | productor@demo.ovium.test |
| Rama | rama@demo.ovium.test |
| Técnico | tecnico@demo.ovium.test |
| Asociación | asociacion@demo.ovium.test |

Usan la contraseña proporcionada, almacenada con Argon2 mediante el mismo
servicio que usa el login. Nunca se imprime ni se guarda la contraseña en Git.
La rama se representa como `usuario.tipo=productor` y `usuario_rancho.rol=rama`,
según la API existente. Sus permisos demo están habilitados explícitamente.
La carga es transaccional y repetible: no duplica registros, no reinicia claves
existentes y aborta ante datos demo modificados en vez de sobrescribirlos.
Ejecutar solo en desarrollo; no cargar usuarios demo en producción.

### Validación

```sh
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```

Las pruebas migran una SQLite temporal y validan repetibilidad, login de los
cuatro roles, identificadores únicos, integridad de relaciones, conservación
del animal dado de baja, inmutabilidad de correcciones y rechazo de operaciones
duplicadas. También compilan todas las revisiones al dialecto SQL Server.

Para ejecutar la prueba integral en SQL Server, define
`OVIUM_TEST_DATABASE_URL` con la URL de una base **nueva y vacía** y ejecuta
`python -m unittest discover -s tests -p test_database_workflow.py -v`.
La prueba conserva sus datos para inspección y se niega a usar una base con
tablas existentes. El workflow de GitHub ejecuta ambas variantes.

El registro de `sync_operacion` aporta la clave única y los estados; la futura
API de sincronización deberá guardar operación y evento en la misma transacción.
Las APIs nuevas de eventos, corrección y sincronización pertenecen a otras tarjetas.
El futuro registro de partos debe enviar `cierre_edicion` a 30 días de la captura.
El trigger impide cambiar un parto bloqueado, vencido o que ya tiene correcciones.
