"""
Configuración centralizada del bot de tracking Servientrega
"""
import os
from dotenv import load_dotenv

load_dotenv()

# ==================== API PAGES.FM ====================
API_BASE_URL = "https://pos.pages.fm/api/v1"
SHOP_ID = os.getenv("SHOP_ID", "100169963")
TABLE_NAME = os.getenv("TABLE_NAME", "loquesea")
API_KEY = os.getenv("API_KEY")

# ==================== SERVIENTREGA ====================
HOME_URL = "https://www.servientrega.com.ec/"
TRACKING_URL = "https://www.servientrega.com.ec/Tracking/Index"

# ==================== TAGS Y FILTROS ====================
TAG_PICKUP = 5016
TAG_EN_AGENCIA = 31
ADDRESS_KEYWORD = "retira en cs"
TARGET_STATUS = "Ingresando en Agencia"

# Estados de ordenes a obtener
# 8 = Empacando, 2 = Shipped -> Enviado
FILTER_STATUS = [8, 2]


# ==================== CONFIGURACIÓN DE SCRAPING ====================
DELAY_BETWEEN_REQUESTS = 3
DEBUG_MODE = False

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
}

# ==================== HORARIOS ====================
START_HOUR = int(os.getenv("START_HOUR", "3"))
END_HOUR = int(os.getenv("END_HOUR", "12"))
SCRAPE_INTERVAL_MINUTES = int(os.getenv("SCRAPE_INTERVAL_MINUTES", "10"))

# ==================== LOGS ====================
LOG_FOLDER = "logs"
