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

### Ejemplo de `.env`

```env
API_KEY=tu_api_key_aqui
SHOP_ID=100169963
SUPABASE_URL=https://tu-proyecto.supabase.co
SUPABASE_SECRET_KEY=sb_secret_...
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
