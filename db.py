"""
Módulo: db.py
Registro de eventos procesados en Supabase (tabla eventos_procesados, ver sql/)
Usa la Data API (PostgREST) directamente con la secret key
"""
import logging
from datetime import datetime, timezone
from typing import Iterable, Set, Tuple

import requests

from config import SUPABASE_URL, SUPABASE_SECRET_KEY

logger = logging.getLogger("ServientregaBot")

TABLA = "eventos_procesados"
GUIAS_POR_CONSULTA = 50  # evita URLs demasiado largas en el filtro in.(...)


class DBError(Exception):
    """Error al comunicarse con Supabase"""


def _endpoint() -> str:
    return f"{SUPABASE_URL.rstrip('/')}/rest/v1/{TABLA}"


def _headers() -> dict:
    return {"apikey": SUPABASE_SECRET_KEY, "Content-Type": "application/json"}


def eventos_registrados(guias: Iterable[str], tipo: str) -> Set[Tuple[str, datetime]]:
    """
    Devuelve los eventos ya procesados para las guías indicadas

    Returns:
        Conjunto de (guia, fecha_evento) con fecha en UTC

    Raises:
        DBError: si Supabase no responde correctamente
    """
    guias = sorted(set(guias))
    registrados = set()

    for i in range(0, len(guias), GUIAS_POR_CONSULTA):
        lote = guias[i:i + GUIAS_POR_CONSULTA]
        lista = ",".join(f'"{g.replace(chr(34), "")}"' for g in lote)
        params = {
            "select": "guia,fecha_evento",
            "tipo": f"eq.{tipo}",
            "guia": f"in.({lista})",
        }
        try:
            resp = requests.get(_endpoint(), headers=_headers(), params=params, timeout=15)
            resp.raise_for_status()
            filas = resp.json()
        except (requests.RequestException, ValueError) as e:
            raise DBError(f"Error consultando {TABLA}: {e}") from None

        for fila in filas:
            fecha = datetime.fromisoformat(fila["fecha_evento"]).astimezone(timezone.utc)
            registrados.add((fila["guia"], fecha))

    return registrados


def registrar_evento(guia: str, tipo: str, fecha_evento: datetime, order_id) -> bool:
    """
    Registra un evento como procesado

    Returns:
        True si quedó registrado (o ya lo estaba)
    """
    fila = {
        "guia": guia,
        "tipo": tipo,
        "fecha_evento": fecha_evento.isoformat(),
        "order_id": str(order_id),
    }
    try:
        resp = requests.post(
            _endpoint(),
            headers={**_headers(), "Prefer": "return=minimal"},
            json=fila,
            timeout=15,
        )
    except requests.RequestException as e:
        logger.error(f"❌ Error registrando evento en Supabase ({guia}, {tipo}): {e}")
        return False

    if resp.status_code == 409:
        logger.warning(f"⚠️ Evento ya registrado en Supabase ({guia}, {tipo}, {fecha_evento})")
        return True

    if not resp.ok:
        logger.error(
            f"❌ Supabase respondió {resp.status_code} al registrar ({guia}, {tipo}): {resp.text[:300]}"
        )
        return False

    return True
