# pos-cake-cron-job

Bot de tracking de Servientrega que scrapea el estado de envios de ordenes desde [POS Cake (Pages.fm)](https://pos.pages.fm) y actualiza automaticamente sus tags y estado segun el movimiento del paquete.

## Funcionamiento

1. Obtiene las ordenes en estado Empacando (8) y Enviado (2) desde la API de Pages.fm (todas las paginas)
2. Cada flujo selecciona las ordenes con numero de guia que le corresponden
3. Scrapea de forma concurrente el tracking de cada guia en Servientrega (una sola vez aunque corran varios flujos)
4. Cada flujo aplica su accion

### Flujos

| Flujo | Ordenes revisadas | Condicion en Servientrega | Accion |
|-------|-------------------|---------------------------|--------|
| `agencia` | Sin tag 31 | Algun evento "Ingresando en Agencia" | Agrega tag 31 "En Agencia" |
| `distribucion` | Todas | El ultimo evento es "En Distribucion a Cliente" y esa salida no fue notificada | Agrega tag 36 "En distribucion a cliente" (lo re-dispara en cada nueva salida a distribucion) |
| `entregado` | Todas | "Estado actual: ENTREGADO" | Cambia a estado 3 "delivered" (la orden deja de revisarse) |

El flujo `distribucion` guarda en Supabase cada salida a distribucion ya notificada (guia + fecha del evento). Asi, si el paquete no se entrega y vuelve a salir otro dia, el tag se dispara de nuevo.

## Estructura del proyecto

```
├── main.py            # Punto de entrada (cron job)
├── flujos.py          # Flujos y orquestacion
├── servientrega.py    # Scraping y parseo del tracking
├── api.py             # Comunicacion con la API de Pages.fm
├── db.py              # Registro de eventos en Supabase
├── alertas/           # Alertas (canal elegido con ALERTAS_CANALES)
│   ├── __init__.py    # enviar_alerta(): punto unico usado por el bot
│   └── telegram.py    # Canal Telegram
├── config.py          # Configuracion centralizada
├── sql/               # Esquema de la base de datos en Supabase
├── requirements.txt   # Dependencias
└── logs/              # Logs diarios generados automaticamente
```

## Supabase

Ejecuta `sql/001_eventos_procesados.sql` en el SQL Editor del proyecto. La tabla solo es accesible con la secret key (RLS activo, sin acceso para `anon` / `authenticated`).

## Variables de entorno

Crea un archivo `.env` en la raiz del proyecto con las siguientes variables:

### Requeridas

| Variable | Descripcion |
|----------|-------------|
| `API_KEY` | API key de Pages.fm. **Sin esta variable el bot no puede comunicarse con la API.** |
| `SUPABASE_URL` | URL del proyecto de Supabase (requerida por el flujo `distribucion`) |
| `SUPABASE_SECRET_KEY` | Secret key de Supabase (`sb_secret_...`). **Nunca exponerla ni subirla al repositorio.** |

### Opcionales

| Variable | Descripcion | Valor por defecto |
|----------|-------------|-------------------|
| `SHOP_ID` | ID de la tienda en Pages.fm | `100169963` |
| `REDISPARO_TAG` | Si la orden ya tiene el tag 36: `quitar_y_agregar` (2 PUT) o `agregar` (reenvia los tags) | `quitar_y_agregar` |
| `MAX_WORKERS` | Consultas simultaneas a Servientrega | `3` |
| `DRY_RUN` | `true` = no modifica ordenes | `false` |
| `ALERTAS_CANALES` | Canales de alerta separados por coma (vacio = sin alertas) | `telegram` |
| `TELEGRAM_BOT_TOKEN` | Token del bot de Telegram para alertas. **Nunca subirlo al repositorio.** | — |
| `TELEGRAM_CHAT_ID` | Chat que recibe las alertas | — |

### Ejemplo de `.env`

```env
API_KEY=tu_api_key_aqui
SHOP_ID=100169963
SUPABASE_URL=https://tu-proyecto.supabase.co
SUPABASE_SECRET_KEY=sb_secret_...
TELEGRAM_BOT_TOKEN=123456:ABC...
TELEGRAM_CHAT_ID=123456789
```

## Instalacion

```bash
python -m venv .venv
source .venv/bin/activate  # Linux/Mac
# .venv\Scripts\activate   # Windows
pip install -r requirements.txt
```

## Uso

```bash
python main.py --flujo agencia distribucion   # cada hora
python main.py --flujo entregado              # una vez al dia
python main.py --flujo distribucion --dry-run # prueba sin modificar ordenes
python main.py --flujo distribucion --orden 3467  # procesa solo esa orden (pruebas reales)
```

Sin `--flujo` ejecuta solo `agencia`. Si algun flujo falla por configuracion, API o base de datos, el proceso termina con codigo 1.

Pensado para ejecutarse como cron jobs (por ejemplo en Render):

| Cron job | Comando | Horario |
|----------|---------|---------|
| Agencia + distribucion | `python main.py --flujo agencia distribucion` | `0 * * * *` |
| Entregado | `python main.py --flujo entregado` | `0 4 * * *` (23:00 Ecuador; Render usa UTC) |

## Alertas

El proceso tambien termina con codigo 1 si Servientrega deja de funcionar para todas las guias consultadas: ninguna se pudo leer (sin respuesta, pagina sin la estructura esperada o todas "Guia no localizada"), ninguna muestra "Estado actual" o ningun evento tiene fecha legible. El motivo queda en el log como `🚨 ALERTA SERVIENTREGA` y se envia por los canales de `ALERTAS_CANALES`. Una guia rara aislada solo genera un warning.

El bot solo llama a `enviar_alerta()` (`alertas/__init__.py`) y no conoce el canal. Para cambiar de canal se cambia `ALERTAS_CANALES`. Para agregar uno nuevo: crear `alertas/<canal>.py` con una funcion `enviar(mensaje) -> bool` que lea sus propias variables de entorno, y registrarla en `CANALES`.

Configuracion de Telegram (`alertas/telegram.py`):

1. Crear un bot con [@BotFather](https://t.me/BotFather) (`/newbot`) y copiar el token en `TELEGRAM_BOT_TOKEN`.
2. Enviarle cualquier mensaje al bot desde la cuenta que recibira las alertas.
3. Abrir `https://api.telegram.org/bot<TOKEN>/getUpdates` y copiar `message.chat.id` en `TELEGRAM_CHAT_ID`.
4. Probar: `python -c "from alertas import enviar_alerta; enviar_alerta('Prueba de alerta')"`

Sin estas variables el bot funciona igual, pero no envia alertas.

## Despliegue en Render

Se usan dos servicios de tipo **Cron Job** apuntando al mismo repositorio y rama. Render cobra por segundo de ejecucion, con un minimo de $1 al mes por cron job.

### 1. Antes de desplegar

1. **Supabase:** la tabla `eventos_procesados` debe existir (ver [Supabase](#supabase)).
2. **Telegram:** tener el token y el chat id, y haber probado el envio (ver [Alertas](#alertas)).
3. **Prueba local:** `python main.py --flujo agencia distribucion entregado --dry-run` debe terminar sin errores.
4. **Codigo subido:** hacer push de la rama que usara Render.

### 2. Crear los cron jobs

En el dashboard: **New > Cron Job**, conectar el repositorio y completar:

| Campo | Cron "agencia + distribucion" | Cron "entregado" |
|-------|-------------------------------|------------------|
| Branch | rama a desplegar | la misma |
| Runtime | Python 3 | Python 3 |
| Build Command | `pip install -r requirements.txt` | `pip install -r requirements.txt` |
| Command | `python main.py --flujo agencia distribucion` | `python main.py --flujo entregado` |
| Schedule | `0 * * * *` (cada hora) | `0 4 * * *` (23:00 Ecuador) |

El horario de Render esta en **UTC**. Ecuador es UTC-5 todo el ano.

Si se reutilizan cron jobs existentes, revisar que la rama y el comando sean los de la tabla.

### 3. Variables de entorno

En cada cron job (o en un **Environment Group** compartido por los dos):

| Variable | Valor |
|----------|-------|
| `API_KEY` | API key de Pages.fm |
| `SUPABASE_URL` | URL del proyecto de Supabase |
| `SUPABASE_SECRET_KEY` | Secret key de Supabase (`sb_secret_...`) |
| `TELEGRAM_BOT_TOKEN` | Token del bot de Telegram |
| `TELEGRAM_CHAT_ID` | Chat que recibe las alertas |
| `PYTHON_VERSION` | `3.14.2` (opcional; ver nota) |

Las opcionales (`SHOP_ID`, `REDISPARO_TAG`, `MAX_WORKERS`, `ALERTAS_CANALES`) solo hacen falta si se quiere cambiar su valor por defecto. **No** definir `DRY_RUN` en produccion.

Nota sobre Python: los servicios creados desde el 2026-11-03 usan Python 3.14 por defecto. Los servicios mas antiguos usan una version anterior; para usar la misma version que en desarrollo, definir `PYTHON_VERSION` (con la version completa, ej. `3.14.2`).

### 4. Verificar

1. En cada cron job: **Runs > Trigger Run** para ejecutarlo una vez sin esperar el horario.
2. Revisar el log de la ejecucion: debe terminar con `🏁 FIN DE CRON JOB` y sin `ERROR` ni `🚨`.
3. El estado de la ejecucion debe ser exitoso. Si el proceso termina con codigo 1 (configuracion, API, Supabase o alerta de Servientrega), Render la marca como fallida.

Render nunca ejecuta dos corridas del mismo cron job a la vez: si una corrida se alarga, la siguiente espera a que termine. Los archivos de `logs/` no se conservan entre ejecuciones; el historial queda en **Runs** de cada cron job.
