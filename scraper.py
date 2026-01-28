"""
Servientrega Tracking Bot - Módulo de Scraping
Scrapea el estado de órdenes usando tracking de Servientrega
"""
import time
import requests
from bs4 import BeautifulSoup
from typing import Optional, List
from dataclasses import dataclass
import logging
from datetime import datetime
import os

from api import get_orders, update_order
from config import (
    TAG_PICKUP, TAG_EN_AGENCIA, 
    ADDRESS_KEYWORD, TARGET_STATUS, DELAY_BETWEEN_REQUESTS, 
    HEADERS, LOG_FOLDER
)

# ================== LOG SETUP ====================
os.makedirs(LOG_FOLDER, exist_ok=True)

LOG_FILENAME = os.path.join(
    LOG_FOLDER, f"bot_{datetime.now().strftime('%Y-%m-%d')}.log"
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILENAME, encoding="utf-8"),
        logging.StreamHandler(),
    ],
)

logger = logging.getLogger("ServientregaBot")


# ==================== DATA CLASS ====================
@dataclass
class TrackingInfo:
    """Información del estado de tracking de un paquete"""
    tracking_number: str
    package_in_agency: bool = False
    matched_status: Optional[str] = None
    is_valid: bool = True
    all_statuses: list = None

    def __post_init__(self):
        if self.all_statuses is None:
            self.all_statuses = []


# ==================== SCRAPING ====================
def build_tracking_url(tracking_number: str) -> str:
    """Construye la URL de seguimiento con método GET"""
    BASE_URL = "https://www.servientrega.com.ec/Tracking/"
    TRACKING_TYPE = "GUIA"
    return f"{BASE_URL}?guia={tracking_number}&tipo={TRACKING_TYPE}"


def fetch_tracking_page(
    tracking_number: str, retries: int = 3, backoff: int = 3
) -> Optional[BeautifulSoup]:
    """
    Hace GET a Servientrega con el número de guía
    
    Args:
        tracking_number: Número de guía de Servientrega
        retries: Número de intentos
        backoff: Tiempo de espera entre intentos (en segundos)
        
    Returns:
        BeautifulSoup object o None si falla
    """
    attempt = 1
    url = build_tracking_url(tracking_number)

    while attempt <= retries:
        try:
            logger.info(
                f"📡 Buscando guía {tracking_number} (intento {attempt}/{retries})"
            )

            response = requests.get(url, headers=HEADERS, timeout=10)
            response.raise_for_status()

            if len(response.text.strip()) < 80:
                logger.warning(
                    "⚠️ Respuesta muy corta de Servientrega (posible bloqueo)"
                )
                raise Exception("Respuesta sospechosa")

            logger.info("✓ Respuesta recibida correctamente")
            return BeautifulSoup(response.content, "html.parser")

        except Exception as e:
            logger.error(f"❌ Error en intento {attempt}: {e}")

            if attempt == retries:
                logger.error("❌ Fallaron todos los intentos")
                return None

            sleep_time = backoff * attempt
            logger.info(f"⏳ Reintentando en {sleep_time} segundos...\n")
            time.sleep(sleep_time)

        attempt += 1

    return None


def extract_timeline_events(soup: BeautifulSoup) -> List[str]:
    """Extrae todos los eventos del timeline de tracking"""
    events = []
    timeline_ul = soup.find("ul", class_="timeline")

    if not timeline_ul:
        return []

    for li in timeline_ul.find_all("li", class_="event"):
        p = li.find("p")
        if p:
            events.append(p.get_text(strip=True))

    return events


def extract_tracking_info(soup: BeautifulSoup, tracking_number: str) -> TrackingInfo:
    """Extrae y procesa la información de tracking"""
    tracking_info = TrackingInfo(tracking_number)
    timeline = soup.find("ul", class_="timeline")

    if not timeline or not timeline.find_all("li", class_="event"):
        tracking_info.is_valid = False
        logger.warning(f"⚠️ No se encontró timeline para guía {tracking_number}")
        return tracking_info

    events = extract_timeline_events(soup)
    tracking_info.all_statuses = events

    if not events:
        logger.warning(
            f"⚠️ No se encontraron eventos en el timeline para {tracking_number}"
        )

    # Buscar el estado objetivo
    for event in events:
        if TARGET_STATUS.lower() in event.lower():
            tracking_info.package_in_agency = True
            tracking_info.matched_status = event
            break

    return tracking_info


def scrape_tracking(tracking_number: str) -> Optional[TrackingInfo]:
    """Función principal de scraping para un número de guía"""
    soup = fetch_tracking_page(tracking_number)
    if not soup:
        return None
    return extract_tracking_info(soup, tracking_number)


# ==================== FILTRO DE ÓRDENES ====================
def filter_orders_for_scraping():
    """
    Filtra las órdenes que deben ser scrapeadas:
    - Estado 8 (Empacando)
    - Tag 5016 (Pick up at office) O dirección con "RETIRA EN CS"
    - Excluye órdenes que ya tienen tag 31 (En Agencia)
    """
    logger.info("🔄 Obteniendo órdenes con estado 'Empacando'...")
    orders = get_orders(filter_status=8)

    if not orders:
        logger.warning("⚠️ No se encontraron órdenes en estado Empacando.")
        return []

    filtered = []

    for order in orders:
        tags = [t.get("id") for t in order.get("tags", [])]
        address = order.get("shipping_address", {}).get("address", "").lower()

        # Evitar reprocesar órdenes ya marcadas
        if TAG_EN_AGENCIA in tags:
            continue

        has_pickup_tag = TAG_PICKUP in tags
        address_matches = ADDRESS_KEYWORD in address

        if has_pickup_tag or address_matches:
            filtered.append(order)

    logger.info(f"📌 Órdenes encontradas: {len(orders)}")
    logger.info(f"🔍 Órdenes elegibles para scraping: {len(filtered)}")

    return filtered


# ==================== PROCESAMIENTO PRINCIPAL ====================
def process_servientrega_orders():
    """
    Función principal que ejecuta todo el flujo:
    1. Obtiene órdenes elegibles
    2. Scrapea el tracking de cada una
    3. Actualiza las que están en agencia
    """
    orders = filter_orders_for_scraping()

    if not orders:
        logger.info("ℹ️ No hay órdenes elegibles.")
        return

    total = len(orders)
    in_agencia = 0
    en_transito = 0
    errores = 0

    logger.info(f"🚀 Iniciando scraping para {total} órdenes...")

    for idx, order in enumerate(orders, 1):
        order_id = order["id"]
        partner = order.get("partner") or {}
        guia = (partner.get("extend_code") or "").strip()

        if not guia:
            logger.error(f"❌ [{idx}] Orden {order_id}: No tiene guía extend_code")
            errores += 1
            continue

        logger.info(f"🔎 [{idx}] Revisando orden {order_id}, guía: {guia}")

        info = scrape_tracking(guia)

        if not info or not info.is_valid:
            logger.warning(f"❌ [{order_id}] Guía inválida o scraping fallido")
            errores += 1
            continue

        if not info.package_in_agency:
            logger.info(f"⏳ [{order_id}] Aún no está en agencia")
            en_transito += 1
            continue

        logger.info(f"🟢 [{order_id}] EN AGENCIA → {info.matched_status}")
        in_agencia += 1

        # Actualizar tags
        current_tags = [t["id"] for t in order.get("tags", [])]
        new_tags = list(set(current_tags + [TAG_EN_AGENCIA]))
        update_order(order_id, {"tags": new_tags})

        logger.info(f"📦 Etiqueta 'En Agencia' añadida a {order_id}")

        time.sleep(DELAY_BETWEEN_REQUESTS)

    # ========== RESUMEN FINAL ==========
    logger.info("\n📊 RESUMEN DEL CICLO")
    logger.info("----------------------------")
    logger.info(f"🟦 Órdenes revisadas: {total}")
    logger.info(f"🟩 En agencia: {in_agencia}")
    logger.info(f"🟨 Aún en tránsito: {en_transito}")
    logger.info(f"❌ Con errores: {errores}")
    logger.info("⏱️ Ciclo completado.\n")