"""
Paquete: alertas
Punto único para avisar cuando el bot no puede trabajar. El resto del bot solo
llama a enviar_alerta() y no sabe por qué canal sale el mensaje.

Cambiar de canal: variable de entorno ALERTAS_CANALES (ej: "telegram").
Agregar un canal: crear alertas/<canal>.py con una función enviar(mensaje) -> bool
y registrarla en CANALES.
"""
import logging
from typing import Callable, Dict

from alertas import telegram
from config import ALERTAS_CANALES

logger = logging.getLogger("ServientregaBot")

CANALES: Dict[str, Callable[[str], bool]] = {
    "telegram": telegram.enviar,
}


def enviar_alerta(mensaje: str) -> bool:
    """
    Envía el mensaje por cada canal configurado en ALERTAS_CANALES

    Returns:
        True si al menos un canal lo envió
    """
    if not ALERTAS_CANALES:
        logger.warning("⚠️ Alerta no enviada: ALERTAS_CANALES está vacío")
        return False

    enviada = False
    for nombre in ALERTAS_CANALES:
        canal = CANALES.get(nombre)
        if canal is None:
            logger.error(f"❌ Canal de alertas desconocido: '{nombre}' (disponibles: {', '.join(CANALES)})")
            continue
        try:
            enviada = canal(mensaje) or enviada
        except Exception:
            logger.exception(f"❌ Error enviando alerta por '{nombre}'")
    return enviada
