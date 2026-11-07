"""
Configuración centralizada del bot de tracking Servientrega
"""
import os
from dotenv import load_dotenv

load_dotenv()

# ==================== API PAGES.FM ====================
API_BASE_URL = "https://pos.pages.fm/api/v1"
SHOP_ID = os.getenv("SHOP_ID", "100169963")
API_KEY = os.getenv("API_KEY")

# Estados de ordenes a obtener
# 8 = Empacando, 2 = Shipped -> Enviado
FILTER_STATUS = [8, 2]

# ==================== SUPABASE ====================
# Guarda los eventos ya procesados (necesario para el flujo de distribución)
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_SECRET_KEY = os.getenv("SUPABASE_SECRET_KEY")

# ==================== ALERTAS ====================
# Canales por los que se avisa cuando Servientrega cambia su página o deja de
# responder, separados por coma. Cada canal lee sus propias variables (ver alertas/)
ALERTAS_CANALES = [
    c.strip().lower() for c in os.getenv("ALERTAS_CANALES", "telegram").split(",") if c.strip()
]

# ==================== SERVIENTREGA ====================
TRACKING_URL = "https://www.servientrega.com.ec/Tracking/Index/"

# ==================== FLUJO AGENCIA ====================
TAG_EN_AGENCIA = 31
TEXTO_AGENCIA = "Ingresando en Agencia"

# ==================== FLUJO DISTRIBUCIÓN ====================
# Etiqueta "En distribucion a cliente" (activable en Empacando y Enviado)
TAG_ON_DELIVERY = 36
TEXTO_DISTRIBUCION = "En Distribucion a Cliente"

# Qué hacer si la orden ya tiene TAG_ON_DELIVERY y sale de nuevo a distribución:
# "quitar_y_agregar" = quita el tag y lo vuelve a poner (2 PUT) para re-disparar el mensaje
# "agregar"          = reenvía la lista de tags sin cambios
REDISPARO_TAG = os.getenv("REDISPARO_TAG", "quitar_y_agregar")

# ==================== FLUJO ENTREGADO ====================
ESTADO_ENTREGADO = "ENTREGADO"
STATUS_ENTREGADO = 3  # status_name "delivered" en Pages.fm

# ==================== CONFIGURACIÓN DE SCRAPING ====================
# Con 5 workers Servientrega devolvía muchos 500/timeouts
MAX_WORKERS = int(os.getenv("MAX_WORKERS", "3"))

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
}

# ==================== LOGS ====================
LOG_FOLDER = "logs"
