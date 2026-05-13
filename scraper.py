"""
Servientrega Tracking Bot - Módulo de Scraping
Scrapea el estado de órdenes usando tracking de Servientrega
VERSIÓN SIN FILTRO - Procesa todas las órdenes con scraping concurrente
"""
import time
import requests
from bs4 import BeautifulSoup
from typing import Optional, List
from dataclasses import dataclass
import logging
from datetime import datetime
import os
from concurrent.futures import ThreadPoolExecutor, as_completed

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

# Configuración de concurrencia
MAX_WORKERS = 5  # Número de threads simultáneos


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
    BASE_URL = "https://www.servientrega.com.ec/Tracking/Index/"
    return f"{BASE_URL}?guia={tracking_number}"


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
    timeline_div = soup.find("div", id="timeline")

    if not timeline_div:
        return []

    for item in timeline_div.find_all("div", class_="timeline-item"):
        content = item.find("div", class_="timeline-content")
        if content:
            paragraphs = content.find_all("p")
            if paragraphs:
                events.append(paragraphs[-1].get_text(strip=True))

    return events


def extract_tracking_info(soup: BeautifulSoup, tracking_number: str) -> TrackingInfo:
    """Extrae y procesa la información de tracking"""
    tracking_info = TrackingInfo(tracking_number)
    timeline = soup.find("div", id="timeline")

    if not timeline or not timeline.find_all("div", class_="timeline-item"):
        tracking_info.is_valid = False
        title = soup.title.string.strip() if soup.title else "sin título"
        top_divs = [
            f"<{el.name} id='{el.get('id','')}' class='{' '.join(el.get('class', []))}'>"
            for el in soup.find_all(["div", "ul", "section"], limit=8)
        ]
        logger.critical(
            f"🚨 POSIBLE CAMBIO DE ESTRUCTURA HTML — guía {tracking_number}\n"
            f"   Página cargó OK (200) pero no se encontró 'div#timeline'\n"
            f"   Título de la página : {title}\n"
            f"   Primeros elementos  : {top_divs}"
        )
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
    Obtiene TODAS las órdenes sin ningún filtro
    Solo excluye las que ya tienen tag 31 (En Agencia)
    """
    logger.info("🔄 Obteniendo todas las órdenes...")
    orders = get_orders()  # SIN filtro de estado

    if not orders:
        logger.warning("⚠️ No se encontraron órdenes.")
        return []

    filtered = []
    omitidas_con_tag = 0
    omitidas_sin_guia = 0

    for order in orders:
        order_id = order['id']
        tags = [t.get("id") for t in order.get("tags", [])]

        # Solo excluir si ya fue procesada (ya tiene tag "En Agencia")
        if TAG_EN_AGENCIA in tags:
            logger.info(f"⏭️ Orden {order_id} ya tiene tag 'En Agencia' (31), omitiendo...")
            omitidas_con_tag += 1
            continue

        # Verificar que tenga guía
        partner = order.get("partner") or {}
        guia = (partner.get("extend_code") or "").strip()
        
        if guia:
            filtered.append(order)
        else:
            logger.info(f"⏭️ Orden {order_id} no tiene guía, omitiendo...")
            omitidas_sin_guia += 1

    logger.info(f"📌 Total de órdenes obtenidas: {len(orders)}")
    logger.info(f"🔍 Órdenes con guía para scraping: {len(filtered)}")
    logger.info(f"⏭️ Órdenes omitidas (ya tienen tag 31): {omitidas_con_tag}")
    logger.info(f"⏭️ Órdenes omitidas (sin guía): {omitidas_sin_guia}\n")

    return filtered
    
# ==================== PROCESAMIENTO CON CONCURRENCIA ====================
def process_single_order(order_data):
    """
    Procesa una sola orden (función para ejecutar en thread)
    
    Returns:
        tuple: (order_id, status, info)
        status puede ser: 'en_agencia', 'en_transito', 'error', 'sin_guia'
    """
    order = order_data["order"]
    idx = order_data["idx"]
    total = order_data["total"]
    
    order_id = order["id"]
    partner = order.get("partner") or {}
    guia = (partner.get("extend_code") or "").strip()

    if not guia:
        logger.error(f"❌ [{idx}/{total}] Orden {order_id}: No tiene guía extend_code")
        return (order_id, 'sin_guia', None)

    logger.info(f"🔎 [{idx}/{total}] Revisando orden {order_id}, guía: {guia}")

    info = scrape_tracking(guia)

    if info is None:
        logger.warning(f"❌ [{order_id}] Scraping fallido (error HTTP o timeout)")
        return (order_id, 'error', None)

    if not info.is_valid:
        return (order_id, 'html_invalido', None)

    if not info.package_in_agency:
        logger.info(f"⏳ [{order_id}] Aún no está en agencia")
        return (order_id, 'en_transito', info)

    logger.info(f"🟢 [{order_id}] EN AGENCIA → {info.matched_status}")
    return (order_id, 'en_agencia', info)


def process_servientrega_orders(dry_run: bool = False):
    """
    Función principal que ejecuta todo el flujo con procesamiento concurrente:
    1. Obtiene órdenes elegibles (SIN filtro de estado)
    2. Scrapea el tracking de forma simultánea
    3. Actualiza las que están en agencia (omitido si dry_run=True)
    """
    if dry_run:
        logger.info("🧪 MODO DRY RUN — no se modificará ninguna orden")
    orders = filter_orders_for_scraping()

    if not orders:
        logger.info("ℹ️ No hay órdenes elegibles.")
        return

    total = len(orders)
    in_agencia = 0
    en_transito = 0
    errores = 0
    sin_guia = 0
    html_invalido = 0

    logger.info(f"🚀 Iniciando scraping simultáneo para {total} órdenes con {MAX_WORKERS} workers...")

    # Preparar datos para procesar
    order_data_list = [
        {"order": order, "idx": idx, "total": total}
        for idx, order in enumerate(orders, 1)
    ]

    # Procesar órdenes de forma concurrente
    orders_to_update = []
    
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        # Enviar todas las tareas
        future_to_order = {
            executor.submit(process_single_order, data): data 
            for data in order_data_list
        }
        
        # Recoger resultados a medida que terminan
        for future in as_completed(future_to_order):
            order_data = future_to_order[future]
            try:
                order_id, status, info = future.result()
                
                if status == 'sin_guia':
                    sin_guia += 1
                elif status == 'error':
                    errores += 1
                elif status == 'html_invalido':
                    html_invalido += 1
                elif status == 'en_transito':
                    en_transito += 1
                elif status == 'en_agencia':
                    in_agencia += 1
                    orders_to_update.append(order_data["order"])
                    
            except Exception as e:
                logger.error(f"❌ Excepción procesando orden: {e}")
                errores += 1

    # Actualizar todas las órdenes que están en agencia
    if dry_run:
        logger.info(f"\n🧪 DRY RUN — se omite la actualización de {len(orders_to_update)} órdenes en agencia:")
        for order in orders_to_update:
            logger.info(f"   🔸 Orden {order['id']} → se agregaría tag {TAG_EN_AGENCIA}")
    else:
        logger.info(f"\n📝 Actualizando {len(orders_to_update)} órdenes en agencia...")
        for order in orders_to_update:
            order_id = order["id"]
            current_tags = [t["id"] for t in order.get("tags", [])]
            new_tags = list(set(current_tags + [TAG_EN_AGENCIA]))
            try:
                update_order(order_id, {"tags": new_tags})
                logger.info(f"📦 Etiqueta 'En Agencia' añadida a {order_id}")
            except Exception as e:
                logger.error(f"❌ Error actualizando orden {order_id}: {e}")

    # ========== RESUMEN FINAL ==========
    logger.info("\n📊 RESUMEN DEL CICLO (SIN FILTRO DE ESTADO)")
    logger.info("=" * 50)
    logger.info(f"🟦 Órdenes procesadas : {total}")
    logger.info(f"🟩 En agencia         : {in_agencia}")
    logger.info(f"🟨 Aún en tránsito    : {en_transito}")
    logger.info(f"⚠️  Sin guía           : {sin_guia}")
    logger.info(f"❌ Error HTTP/timeout  : {errores}")
    logger.info(f"🔴 HTML no reconocido : {html_invalido}")
    logger.info("=" * 50)
    if html_invalido > 0:
        logger.critical(
            f"🚨 ATENCIÓN: {html_invalido} guía(s) devolvieron página válida "
            f"pero sin la estructura esperada. Revisar logs CRITICAL arriba — "
            f"posible cambio de HTML en Servientrega."
        )
    logger.info("⏱️ Ciclo completado.\n")