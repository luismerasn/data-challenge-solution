# Retail Sales Lakehouse — Data Engineer Challenge

Plataforma extremo a extremo de datos analíticos y en tiempo real para una cadena internacional de moda (`ES`, `FR`, `GB`, `MX`, `PT`). Integra fuentes heterogéneas (API HTTP y Kafka/Redpanda) en un **Lakehouse Medallón sobre Snowflake**, enriquece ventas en **streaming (< 1 s)** hacia Kafka, expone una **Serving API de baja latencia en FastAPI (`:5000`)** con DTOs desacoplados y presenta un **Cuadro de Mando Ejecutivo en React (`:8080`)**.

---

## Arquitectura de la Solución

```mermaid
flowchart LR
    subgraph Origen["Sistemas Origen Simulados"]
      H["API HTTP (:3001)<br/>Tiendas, FX, Exports POS-B"]
      K[["Kafka / Redpanda (:19092)<br/>pos-a.tickets · catalog.products"]]
    end

    subgraph Batch["Pipeline Batch en Snowflake (Python + SQL)"]
      B[("BRONZE<br/>VARIANT Raw + Batch Audit")]
      SV[("SILVER<br/>Deduplicación + SCD Tipo 2")]
      G[("GOLD<br/>Modelo Estrella + V_SALES_LINES")]
      B --> SV --> G
    end

    subgraph Stream["Motor Streaming Tiempo Real (de-stream)"]
      ST[("Estado Point-in-Time<br/>en Memoria")]
      EN["TicketEnricher<br/>Control v1/v2 + Limpieza"]
      OUT[["Kafka Topic<br/>sales.enriched"]]
      ST --> EN --> OUT
    end

    subgraph Serving["Capa de Consumo (Docker)"]
      API["FastAPI (:5000)<br/>DTOs + Snapshot Cache"]
      WEB["React + Nginx (:8080)<br/>Dashboard Analítico"]
      API --> WEB
    end

    H --> B
    K --> B
    H -.->|Sync incremental| ST
    K --> ST
    K --> EN
    G --> API
```

---

## Requisitos y Configuración Inicial

### Requisitos del entorno
* **Docker** y **Docker Compose v2**
* **Python 3.12+** (para comandos CLI de ingesta/despliegue en host y suite de tests)
* **`make`**
* Cuenta **Snowflake** aprovisionada mediante `setup/snowflake_setup.sql` (sin requerir `ACCOUNTADMIN` en ejecución)

### Autenticación y variables de entorno
1. Generar el par de claves RSA en `./secrets/rsa_key.p8` y `./secrets/rsa_key.pub` (ignoradas por Git) y asignar la clave pública al usuario de servicio ejecutando `setup/snowflake_setup.sql`.
2. Copiar `.env.example` a `.env` y completar los parámetros de conexión:

```ini
SNOWFLAKE_ACCOUNT=org-cuenta
SNOWFLAKE_USER=DE_SVC
SNOWFLAKE_PRIVATE_KEY_PATH=./secrets/rsa_key.p8
SNOWFLAKE_PRIVATE_KEY_PASSPHRASE=
SNOWFLAKE_ROLE=DE_CANDIDATE
SNOWFLAKE_WAREHOUSE=DE_WH
SNOWFLAKE_DATABASE=DE_TEST

SOURCE_BASE_URL=http://localhost:3001
SOURCE_API_KEY=de-test-2026
KAFKA_BOOTSTRAP_SERVERS=localhost:19092
```

> Cuando los servicios corren contenedorizados (`de-stream`, `de-api`), leen automáticamente `SOURCE_BASE_URL_DOCKER` y `KAFKA_BOOTSTRAP_SERVERS_DOCKER` si están definidas (con *fallback* a `host.docker.internal`).

---

## Cómo Ejecutar el Proyecto (`Makefile`)

Todos los comandos se ejecutan desde la raíz del repositorio respetando el contrato de evaluación:

```bash
# 1. Levantar sistemas origen simulados (HTTP :3001 y Redpanda :19092)
make source

# 2. Desplegar esquemas BRONZE, SILVER, GOLD, tablas y vista V_SALES_LINES (idempotente)
make deploy

# 3. Arrancar el enriquecimiento de eventos en tiempo real hacia sales.enriched (segundo plano)
make stream

# 4. Ejecutar carga histórica por rango o integración diaria (idempotentes)
make backfill FROM=2026-10-01 TO=2026-10-20
make run-day DATE=2026-10-21

# 5. Levantar la Serving API en :5000 y el Dashboard React en :8080 (segundo plano)
make api
make web

# 6. Ejecutar tests unitarios/integración, autochequeo de contratos y test de carga k6
make test
make selfcheck API=http://localhost:5000 KAFKA=localhost:19092
make load-test

# 7. Detener todos los servicios propios en segundo plano (stream, api, web)
make stop
```

* **Serving API (Swagger UI)**: `http://localhost:5000/docs`
* **Dashboard Ejecutivo React**: `http://localhost:8080`

---

## Estructura del Repositorio

```text
├── sql/
│   ├── 01_bronze.sql          # Tablas RAW (VARIANT) + metadatos de auditoría
│   ├── 02_silver.sql          # Tablas tipadas, deduplicadas e historizadas (SCD Tipo 2)
│   └── 03_gold.sql            # Modelo en estrella (DIM_*, FACT_SALES_LINES) y GOLD.V_SALES_LINES
├── src/
│   ├── config.py              # Carga centralizada de variables de entorno
│   ├── snowflake_client.py    # Conector Snowflake autenticado por clave privada RSA (PKCS8)
│   ├── deploy.py              # Despliegue idempotente de scripts DDL
│   ├── extract_http.py        # Extracción resiliente (reintentos/rate-limit) de tiendas, FX y POS-B
│   ├── extract_kafka.py       # Extracción por lotes desde Kafka con gestión de offsets
│   ├── transform.py           # Transformaciones SQL MERGE (SCD2, limpieza, Point-in-Time Joins)
│   ├── cli.py                 # CLI para deploy, run-day y backfill optimizado en bloque
│   ├── service_manager.py     # Utilidad auxiliar de control de procesos locales
│   ├── stream/                # Motor de streaming en tiempo real (pos-a.tickets -> sales.enriched)
│   │   ├── state.py           # Estado temporal Point-in-Time en memoria (tiendas, catálogo, FX)
│   │   ├── enricher.py        # Limpieza de anomalías, control de versiones y mapeo al contrato
│   │   └── app.py             # Consumidor/productor Kafka transaccional por micro-lotes
│   ├── api/                   # Serving API en FastAPI (:5000)
│   │   ├── dtos.py            # DTOs Pydantic de salida y errores RFC 7807 (Problem Details)
│   │   ├── exceptions.py      # Excepciones de dominio (400 / 404)
│   │   ├── repository.py      # Acceso a Gold + Snapshot analítico en memoria con refresco automático
│   │   ├── services.py        # Reglas de negocio, calendario completo (has_data) y rankings
│   │   ├── routers.py         # Rutas HTTP desacopladas mediante inyección de dependencias
│   │   └── app.py             # Configuración FastAPI, CORS, lifespan y manejadores RFC 7807
│   └── web/                   # Aplicación React 18 + Vite servida por Nginx (:8080)
└── tests/                     # Suite pytest (pipeline Snowflake, streaming y Serving API)
```

---

## Decisiones de Diseño y *Trade-offs*

* **Medallón, SCD Tipo 2 e Idempotencia (Snowflake)**:
  * `BRONZE` guarda el JSON íntegro (`VARIANT`) para reprocesabilidad; `SILVER` historiza cambios de precios, familias y regiones con intervalos SCD2 (`LEAD()`) y unifica husos horarios (`pos-a` en UTC vs `pos-b` en hora local); `GOLD` modela en estrella mediante `MERGE INTO` idempotentes.
  * **Calidad y tipos de cambio**: se prioriza la última versión del ticket (`version DESC`), se filtran líneas anuladas (`qty = 0`), terminales de test (`XX-TST-999`) y la inversión bruto/neto de `pos-b` v4.2 (`LEAST(ABS(net), ABS(gross))`), aplicando *forward-fill* (`fx.rate_date <= business_date`) para cubrir fines de semana y cuadrar al céntimo con `/v1/control-totals`.
* **Streaming en Tiempo Real (`sales.enriched`)**:
  * Corre desacoplado de Snowflake sobre Kafka + HTTP para evitar consumo continuo de warehouse y publicar en milisegundos (`< 1 min`).
  * Precarga `catalog.products` antes de abrir `pos-a.tickets`, conserva versiones previas ante descatalogaciones (`op = 'D'`), descarta JSON corruptos y `HEARTBEAT`, e impide que reentregas tardías de `v1` pisen correcciones `v2`.
* **Serving API (`:5000`) con DTOs y Caché Analítica**:
  * Capas separadas (`Routers -> DTOs Pydantic -> Services -> Repository`) con errores estándar RFC 7807 (`application/problem+json`) sin exponer el modelo físico.
  * Para no penalizar cada petición con la latencia de red y colas OLAP de Snowflake (ni impedir la auto-suspensión del warehouse), mantiene un *snapshot* pre-agregado en memoria que solo se recarga cada 60 s si cambió `LAST_ALTERED` en `GOLD` (**`p(95) = 201 ms` y `0%` fallos** con 150 VUs en `k6`, frescura `<= 60 s`).
* **Dashboard React (`:8080`)**:
  * Build multi-etapa (`node:20-alpine` -> `nginx:1.27-alpine`) sin requerir Node en el host y descubrimiento dinámico de fechas (`/v1/meta/freshness`) y tiendas (`/v1/stores`) sin valores fijos.

---

## Qué se ha Dejado Fuera

* **Servidor MCP opcional (`:7000/mcp`)**: se priorizó la exactitud de datos y los SLAs de los bloques principales, aunque `KpiService` quedó desacoplado para añadirlo fácilmente.
* **Caché externa (Redis / RocksDB)**: en un despliegue de nodo único los agregados y el catálogo caben en pocos MB de RAM y se reconstruyen solos al arrancar.

---

## Qué Haría con Más Tiempo

* Sustituir `executemany` por subida de ficheros comprimidos a un *Stage* + `COPY INTO` (o Snowpipe Streaming) y modelar Silver/Gold con **dbt Core** + **Dagster/Airflow**.
* Externalizar la caché de la API a **Redis** para escalar múltiples réplicas horizontalmente.
* Añadir una **Dead-Letter Queue (`pos-a.tickets.dlq`)** para auditar mensajes corruptos y métricas OpenTelemetry.
* Exponer el **Servidor MCP (`:7000/mcp`)** reutilizando `KpiService`.
