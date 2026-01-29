# pos-cake-cron-job

Bot de tracking de Servientrega que scrapea el estado de envios de ordenes desde [POS Cake (Pages.fm)](https://pos.pages.fm) y actualiza automaticamente las que ya se encuentran en agencia.

## Funcionamiento

1. Obtiene las ordenes desde la API de Pages.fm
2. Filtra las que tienen numero de guia y aun no tienen el tag "En Agencia"
3. Scrapea de forma concurrente el tracking de cada guia en Servientrega
4. Si el paquete tiene el estado "Ingresando en Agencia", agrega el tag correspondiente a la orden

## Estructura del proyecto

```
├── main.py          # Punto de entrada (cron job)
├── scraper.py       # Logica de scraping y procesamiento de ordenes
├── api.py           # Comunicacion con la API de Pages.fm
├── config.py        # Configuracion centralizada
├── requirements.txt # Dependencias
└── logs/            # Logs diarios generados automaticamente
```

## Variables de entorno

Crea un archivo `.env` en la raiz del proyecto con las siguientes variables:

### Requeridas

| Variable | Descripcion |
|----------|-------------|
| `API_KEY` | API key de Pages.fm. **Sin esta variable el bot no puede comunicarse con la API.** |

### Opcionales

| Variable | Descripcion | Valor por defecto |
|----------|-------------|-------------------|
| `SHOP_ID` | ID de la tienda en Pages.fm | `100169963` |
| `TABLE_NAME` | Nombre de la tabla en Pages.fm | `loquesea` |
| `START_HOUR` | Hora de inicio del rango de ejecucion (UTC) | `3` |
| `END_HOUR` | Hora de fin del rango de ejecucion (UTC) | `12` |
| `SCRAPE_INTERVAL_MINUTES` | Intervalo entre ejecuciones en minutos | `10` |

### Ejemplo de `.env`

```env
API_KEY=tu_api_key_aqui
SHOP_ID=100169963
START_HOUR=3
END_HOUR=12
SCRAPE_INTERVAL_MINUTES=10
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
python main.py
```

Pensado para ejecutarse como cron job (por ejemplo en Render).
