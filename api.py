"""
Módulo: api.py
Maneja la comunicación con la API de Pages.fm
"""
import logging
import requests
from typing import List, Dict
from config import API_BASE_URL, SHOP_ID, API_KEY

HEADERS = {"Accept": "application/json", "Content-Type": "application/json"}

logger = logging.getLogger("ServientregaBot")


class ApiError(Exception):
    """Error al comunicarse con la API de Pages.fm"""


def _sin_key(texto: str) -> str:
    """Oculta la API key en mensajes de error (requests incluye la URL con el query string)"""
    return texto.replace(API_KEY, "***") if API_KEY else texto


def get_orders(filter_status: List[int], page_size: int = 100, max_pages: int = 50) -> List[Dict]:
    """
    Obtiene todas las órdenes filtradas por estado desde Pages.fm, recorriendo todas las páginas

    Args:
        filter_status: Estados de la orden (8 = Empacando, 2 = Enviado)
        page_size: Cantidad de resultados por página
        max_pages: Límite de seguridad de páginas a recorrer

    Returns:
        Lista de órdenes

    Raises:
        ApiError: si la API falla o responde con una estructura inesperada
    """
    url = f"{API_BASE_URL}/shops/{SHOP_ID}/orders"
    orders = []

    for page in range(1, max_pages + 1):
        params = {
            "api_key": API_KEY,
            "filter_status[]": filter_status,
            "page": page,
            "page_size": page_size,
        }

        try:
            resp = requests.get(url, headers=HEADERS, params=params, timeout=10)
            resp.raise_for_status()
            data = resp.json()
        except (requests.RequestException, ValueError) as e:
            # from None: evita que el traceback original (con la URL y la key) se imprima
            raise ApiError(f"Error al obtener órdenes (página {page}): {_sin_key(str(e))}") from None

        # Manejar ambos formatos de respuesta
        if isinstance(data.get("data"), list):
            entries = data["data"]
            total_pages = data.get("total_pages")
        elif isinstance(data.get("data"), dict):
            entries = data["data"].get("entries", [])
            total_pages = data["data"].get("total_pages")
        else:
            raise ApiError("Estructura inesperada en respuesta de API de órdenes")

        orders.extend(entries)

        if len(entries) < page_size or (total_pages and page >= total_pages):
            return orders

    logger.warning(f"⚠️ Se alcanzó el límite de {max_pages} páginas; puede haber órdenes sin revisar")
    return orders


def update_order(order_id: int, fields: Dict) -> bool:
    """
    Actualiza una orden en Pages.fm

    Args:
        order_id: ID de la orden
        fields: Diccionario con campos a actualizar (ej: {"tags": [5016, 31]})

    Returns:
        True si la API confirmó la actualización
    """
    if not API_KEY:
        logger.error("❌ Error: API_KEY no configurada.")
        return False

    url = f"{API_BASE_URL}/shops/{SHOP_ID}/orders/{order_id}"
    params = {"api_key": API_KEY}

    try:
        res = requests.put(
            url,
            headers=HEADERS,
            params=params,
            json=fields,
            timeout=10,
        )
        res.raise_for_status()
        data = res.json()
    except requests.HTTPError as e:
        logger.error(f"❌ Error HTTP {e.response.status_code} al actualizar la orden {order_id}")
        logger.error(f"📤 Payload enviado: {fields}")
        logger.error(f"📥 Respuesta: {_sin_key(e.response.text[:500])}")
        return False
    except (requests.RequestException, ValueError) as e:
        logger.error(f"❌ Error inesperado actualizando la orden {order_id}: {_sin_key(str(e))}")
        return False

    if not data.get("success"):
        logger.warning(f"⚠️ Falló actualización de la orden {order_id}: {_sin_key(str(data))[:500]}")
        return False

    logger.info(f"✅ Orden {order_id} actualizada correctamente: {fields}")
    return True
