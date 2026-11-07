"""
Módulo: servientrega.py
Consulta y parsea el tracking de guías en Servientrega
"""
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import List, Optional

import requests
from bs4 import BeautifulSoup

from config import HEADERS, TRACKING_URL

logger = logging.getLogger("ServientregaBot")

# Ecuador no tiene horario de verano: UTC-5 todo el año
ZONA_ECUADOR = timezone(timedelta(hours=-5))
FORMATO_FECHA = "%Y-%m-%d %H:%M"


# ==================== DATA CLASSES ====================
@dataclass
class Evento:
    """Un movimiento del timeline de tracking"""
    fecha: Optional[datetime]
    categoria: str  # ej: "EN PROCESAMIENTO", "ENTREGADO"
    descripcion: str  # ej: "En Distribucion a Cliente"


@dataclass
class Tracking:
    """Estado de tracking de un paquete"""
    guia: str
    estado_actual: Optional[str] = None  # texto de "Estado actual:" en la página
    eventos: List[Evento] = field(default_factory=list)  # del más reciente al más antiguo
    es_valido: bool = True  # False si la página no tiene la estructura esperada
    encontrada: bool = True  # False si Servientrega responde "Guía no localizada"

    @property
    def ultimo_evento(self) -> Optional[Evento]:
        return self.eventos[0] if self.eventos else None

    def estado_es(self, estado: str) -> bool:
        return (self.estado_actual or "").strip().upper() == estado.upper()

    def eventos_con(self, texto: str) -> List[Evento]:
        """Eventos cuya descripción contiene el texto (sin distinguir mayúsculas)"""
        texto = texto.lower()
        return [e for e in self.eventos if texto in e.descripcion.lower()]


# ==================== SCRAPING ====================
def consultar_guia(guia: str, reintentos: int = 3, espera: int = 3) -> Optional[Tracking]:
    """
    Hace GET a Servientrega con el número de guía y parsea el resultado

    Args:
        guia: Número de guía de Servientrega
        reintentos: Número de intentos
        espera: Tiempo base de espera entre intentos (en segundos)

    Returns:
        Tracking, o None si la página no se pudo obtener
    """
    for intento in range(1, reintentos + 1):
        try:
            logger.info(f"📡 Buscando guía {guia} (intento {intento}/{reintentos})")
            # Servientrega a veces tarda más de 10 s en responder (muchos "Read timed out")
            response = requests.get(
                TRACKING_URL, params={"guia": guia}, headers=HEADERS, timeout=20
            )

            # Errores 4xx no se arreglan reintentando (salvo 429 = demasiadas peticiones)
            if 400 <= response.status_code < 500 and response.status_code != 429:
                logger.error(f"❌ Guía {guia}: HTTP {response.status_code}, no se reintenta")
                return None

            response.raise_for_status()

            if len(response.text.strip()) < 80:
                raise ValueError("Respuesta muy corta de Servientrega (posible bloqueo)")

            return parsear_tracking(BeautifulSoup(response.content, "html.parser"), guia)

        except (requests.RequestException, ValueError) as e:
            logger.error(f"❌ Guía {guia}, error en intento {intento}: {e}")
            if intento < reintentos:
                time.sleep(espera * intento)

    logger.error(f"❌ Guía {guia}: fallaron todos los intentos")
    return None


# ==================== PARSEO ====================
def parsear_tracking(soup: BeautifulSoup, guia: str) -> Tracking:
    """Extrae el estado actual y los eventos del timeline"""
    tracking = Tracking(guia)

    estado = soup.select_one("div.estimated-delivery span")
    if estado:
        tracking.estado_actual = estado.get_text(strip=True) or None

    items = soup.select("div#timeline div.timeline-item")
    if not items and _es_guia_no_localizada(soup):
        tracking.encontrada = False
        logger.warning(f"⚠️ Guía {guia}: Servientrega responde 'Guía no localizada'")
        return tracking

    if not items:
        tracking.es_valido = False
        title = soup.title.string.strip() if soup.title and soup.title.string else "sin título"
        top_divs = [
            f"<{el.name} id='{el.get('id','')}' class='{' '.join(el.get('class', []))}'>"
            for el in soup.find_all(["div", "ul", "section"], limit=8)
        ]
        logger.critical(
            f"🚨 POSIBLE CAMBIO DE ESTRUCTURA HTML — guía {guia}\n"
            f"   Página cargó OK (200) pero no se encontró 'div#timeline .timeline-item'\n"
            f"   Título de la página : {title}\n"
            f"   Primeros elementos  : {top_divs}"
        )
        return tracking

    for item in items:
        evento = _parsear_evento(item)
        if evento:
            tracking.eventos.append(evento)

    # La página ya viene del más reciente al más antiguo; se ordena igual por seguridad.
    # Los eventos sin fecha quedan al final (sort estable mantiene el orden de la página).
    tracking.eventos.sort(
        key=lambda e: e.fecha or datetime.min.replace(tzinfo=timezone.utc), reverse=True
    )

    if not tracking.eventos:
        logger.warning(f"⚠️ No se encontraron eventos en el timeline para {guia}")

    return tracking


def _es_guia_no_localizada(soup: BeautifulSoup) -> bool:
    """Página de guía inexistente: no es un cambio de estructura"""
    return any(
        "guía no localizada" in h2.get_text(strip=True).lower() for h2 in soup.find_all("h2")
    )


def _parsear_evento(item) -> Optional[Evento]:
    """
    Estructura esperada:
        <div class="timeline-content">
            <h6>EN PROCESAMIENTO</h6>
            <p>2026-11-04 09:35</p>
            <p>En Distribucion a Cliente</p>
        </div>
    """
    content = item.find("div", class_="timeline-content")
    if not content:
        return None

    parrafos = [p.get_text(strip=True) for p in content.find_all("p")]
    if not parrafos:
        return None

    h6 = content.find("h6")
    fecha = _parsear_fecha(parrafos[0]) if len(parrafos) > 1 else None

    return Evento(
        fecha=fecha,
        categoria=h6.get_text(strip=True) if h6 else "",
        descripcion=parrafos[-1],
    )


def _parsear_fecha(texto: str) -> Optional[datetime]:
    try:
        return datetime.strptime(texto, FORMATO_FECHA).replace(tzinfo=ZONA_ECUADOR)
    except ValueError:
        return None
