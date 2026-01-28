"""
Módulo: api.py
Maneja la comunicación con la API de Pages.fm
"""
import requests
from typing import List, Dict, Optional
from config import API_BASE_URL, SHOP_ID, API_KEY

HEADERS = {"Accept": "application/json", "Content-Type": "application/json"}


def get_orders(filter_status: list = [8, 2], page: int = 1, page_size: int = 100) -> List[Dict]:
    """
    Obtiene órdenes filtradas por estado desde Pages.fm
    
    Args:
        filter_status: Estado de la orden (8 = Empacando)
        page: Número de página
        page_size: Cantidad de resultados por página
        
    Returns:
        Lista de órdenes
    """
    url = f"{API_BASE_URL}/shops/{SHOP_ID}/orders"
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

        # Manejar ambos formatos de respuesta
        if isinstance(data.get("data"), list):
            return data["data"]
        elif isinstance(data.get("data"), dict):
            return data["data"].get("entries", [])
        else:
            print("⚠️ Estructura inesperada en respuesta de API.")
            return []

    except requests.RequestException as e:
        print(f"❌ Error al obtener órdenes: {e}")
        return []


def update_order(order_id: int, fields: Dict) -> Optional[Dict]:
    """
    Actualiza una orden en Pages.fm
    
    Args:
        order_id: ID de la orden
        fields: Diccionario con campos a actualizar (ej: {"tags": [5016, 31]})
        
    Returns:
        Respuesta de la API o None si falla
    """
    if not API_KEY:
        print("❌ Error: API_KEY no configurada.")
        return None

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

        if data.get("success"):
            print(f"✅ Orden {order_id} actualizada correctamente: {fields}")
            return data
        else:
            print(f"⚠️ Falló actualización de la orden {order_id}: {data}")
            return data

    except requests.HTTPError as e:
        print(f"❌ Error HTTP al actualizar la orden {order_id}: {e}")
        print("📤 Payload enviado:", fields)
        print("📥 Respuesta:", res.text)
        return None
    except Exception as e:
        print(f"❌ Error inesperado actualizando la orden {order_id}: {e}")
        return None
