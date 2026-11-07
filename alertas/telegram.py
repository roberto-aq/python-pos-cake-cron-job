"""
Canal de alertas: Telegram
Variables de entorno: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
"""
import logging
import os

import requests
from dotenv import load_dotenv

load_dotenv()

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

logger = logging.getLogger("ServientregaBot")


def _sin_token(texto: str) -> str:
    """Oculta el token en mensajes de error (va dentro de la URL de Telegram)"""
    return texto.replace(TELEGRAM_BOT_TOKEN, "***") if TELEGRAM_BOT_TOKEN else texto


def enviar(mensaje: str) -> bool:
    """
    Envía un mensaje al chat de Telegram configurado

    Returns:
        True si Telegram lo aceptó; False si falló o no está configurado
    """
    if not (TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID):
        logger.warning("⚠️ Alerta no enviada: faltan TELEGRAM_BOT_TOKEN y/o TELEGRAM_CHAT_ID")
        return False

    try:
        response = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
            json={"chat_id": TELEGRAM_CHAT_ID, "text": mensaje},
            timeout=15,
        )
        response.raise_for_status()
        logger.info("📨 Alerta enviada por Telegram")
        return True
    except requests.RequestException as e:
        logger.error(f"❌ No se pudo enviar la alerta por Telegram: {_sin_token(str(e))}")
        return False
