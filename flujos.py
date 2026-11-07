"""
Módulo: flujos.py
Flujos del bot. Cada flujo selecciona órdenes de Pages.fm, revisa su tracking
en Servientrega y aplica una acción (agregar tag, cambiar estado).
Varios flujos en la misma ejecución comparten la consulta de órdenes y de guías.
"""
import logging
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional

import db
from alertas import enviar_alerta
from api import get_orders, update_order
from config import (
    API_KEY, FILTER_STATUS, MAX_WORKERS,
    SUPABASE_URL, SUPABASE_SECRET_KEY,
    TAG_EN_AGENCIA, TEXTO_AGENCIA,
    TAG_ON_DELIVERY, TEXTO_DISTRIBUCION, REDISPARO_TAG,
    ESTADO_ENTREGADO, STATUS_ENTREGADO,
)
from servientrega import Tracking, consultar_guia

logger = logging.getLogger("ServientregaBot")


class ConfigIncompleta(Exception):
    """El flujo no se puede ejecutar con la configuración actual"""


# ==================== HELPERS DE ÓRDENES ====================
def guia_de(order: Dict) -> str:
    partner = order.get("partner") or {}
    return (partner.get("extend_code") or "").strip()


def tag_ids(order: Dict) -> List[int]:
    return [t.get("id") for t in order.get("tags", [])]


def con_tag(tags: List[int], tag: int) -> List[int]:
    """Agrega un tag sin duplicar y manteniendo el orden"""
    return list(dict.fromkeys(tags + [tag]))


def actualizar_orden(order: Dict, fields: Dict) -> bool:
    """
    Envía la actualización a Pages.fm y, si funciona, refleja los cambios en la
    orden local para que los flujos siguientes del mismo ciclo no usen tags viejos
    (el PUT reemplaza la lista completa de tags)
    """
    if not update_order(order["id"], fields):
        return False
    if "tags" in fields:
        order["tags"] = [{"id": t} for t in fields["tags"]]
    if "status" in fields:
        order["status"] = fields["status"]
    return True


# ==================== FLUJOS ====================
class Flujo:
    nombre = ""

    def seleccionar(self, order: Dict) -> bool:
        """¿La orden entra en este flujo? (solo se evalúan órdenes con guía)"""
        return True

    def preparar(self, ordenes: List[Dict]) -> None:
        """Carga lo que el flujo necesite antes de procesar (opcional)"""

    def procesar(self, order: Dict, tracking: Tracking, dry_run: bool) -> str:
        """Aplica la acción si corresponde. Devuelve el resultado para el resumen"""
        raise NotImplementedError


class FlujoAgencia(Flujo):
    """Agrega TAG_EN_AGENCIA cuando el paquete pasó por 'Ingresando en Agencia'"""
    nombre = "agencia"

    def seleccionar(self, order):
        return TAG_EN_AGENCIA not in tag_ids(order)

    def procesar(self, order, tracking, dry_run):
        eventos = tracking.eventos_con(TEXTO_AGENCIA)
        if not eventos:
            return "aun_no_en_agencia"

        logger.info(f"🟢 [{order['id']}] EN AGENCIA → {eventos[0].descripcion}")
        if dry_run:
            logger.info(f"   🧪 Se agregaría tag {TAG_EN_AGENCIA}")
            return "dry_run"

        ok = actualizar_orden(order, {"tags": con_tag(tag_ids(order), TAG_EN_AGENCIA)})
        return "actualizada" if ok else "error_actualizando"


class FlujoDistribucion(Flujo):
    """
    Agrega TAG_ON_DELIVERY cada vez que aparece un nuevo evento 'En Distribucion a Cliente'
    como último movimiento de la guía. Si el paquete sale a distribución varios días,
    cada salida dispara el tag de nuevo. Las salidas ya notificadas se guardan en Supabase.
    """
    nombre = "distribucion"

    def __init__(self):
        if not (SUPABASE_URL and SUPABASE_SECRET_KEY):
            raise ConfigIncompleta("faltan SUPABASE_URL y/o SUPABASE_SECRET_KEY")
        if REDISPARO_TAG not in ("quitar_y_agregar", "agregar"):
            raise ConfigIncompleta(f"REDISPARO_TAG inválido: '{REDISPARO_TAG}'")
        self.notificados = set()

    def preparar(self, ordenes):
        self.notificados = db.eventos_registrados([guia_de(o) for o in ordenes], self.nombre)
        logger.info(f"🗄️ Salidas a distribución ya notificadas (Supabase): {len(self.notificados)}")

    def procesar(self, order, tracking, dry_run):
        if tracking.estado_es(ESTADO_ENTREGADO):
            return "ya_entregada"

        ultimo = tracking.ultimo_evento
        if not ultimo or TEXTO_DISTRIBUCION.lower() not in ultimo.descripcion.lower():
            return "no_en_distribucion"

        if ultimo.fecha is None:
            logger.warning(f"⚠️ [{order['id']}] Evento de distribución sin fecha, se omite")
            return "sin_fecha"

        clave = (tracking.guia, ultimo.fecha)
        if clave in self.notificados:
            return "ya_notificada"

        logger.info(f"🚚 [{order['id']}] EN DISTRIBUCIÓN desde {ultimo.fecha:%Y-%m-%d %H:%M}")
        if dry_run:
            logger.info(f"   🧪 Se dispararía tag {TAG_ON_DELIVERY} (modo {REDISPARO_TAG})")
            return "dry_run"

        if not self._disparar_tag(order):
            return "error_actualizando"

        self.notificados.add(clave)
        if not db.registrar_evento(tracking.guia, self.nombre, ultimo.fecha, order["id"]):
            logger.error(
                f"⚠️ [{order['id']}] Tag aplicado pero no se registró en Supabase: "
                f"se repetirá en el próximo ciclo"
            )
        return "notificada"

    def _disparar_tag(self, order: Dict) -> bool:
        tags = tag_ids(order)
        if TAG_ON_DELIVERY in tags and REDISPARO_TAG == "quitar_y_agregar":
            sin_tag = [t for t in tags if t != TAG_ON_DELIVERY]
            if not actualizar_orden(order, {"tags": sin_tag}):
                return False
        return actualizar_orden(order, {"tags": con_tag(tag_ids(order), TAG_ON_DELIVERY)})


class FlujoEntregado(Flujo):
    """
    Cuando Servientrega muestra 'Estado actual: ENTREGADO', cambia la orden a
    STATUS_ENTREGADO. Al salir de Empacando/Enviado la orden deja de revisarse.
    """
    nombre = "entregado"

    def procesar(self, order, tracking, dry_run):
        if not tracking.estado_es(ESTADO_ENTREGADO):
            return "aun_no_entregada"

        fields = {"status": STATUS_ENTREGADO}

        logger.info(f"📦 [{order['id']}] ENTREGADO")
        if dry_run:
            logger.info(f"   🧪 Se enviaría: {fields}")
            return "dry_run"

        return "actualizada" if actualizar_orden(order, fields) else "error_actualizando"


FLUJOS = {f.nombre: f for f in (FlujoAgencia, FlujoDistribucion, FlujoEntregado)}


# ==================== EJECUCIÓN ====================
def _consultar_seguro(guia: str) -> Optional[Tracking]:
    try:
        return consultar_guia(guia)
    except Exception:
        logger.exception(f"❌ Excepción consultando guía {guia}")
        return None


def consultar_guias(guias: List[str]) -> Dict[str, Optional[Tracking]]:
    """Consulta las guías en Servientrega de forma concurrente"""
    logger.info(f"🚀 Consultando {len(guias)} guías con {MAX_WORKERS} workers...")
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        return dict(zip(guias, executor.map(_consultar_seguro, guias)))


def ejecutar(
    nombres: List[str], dry_run: bool = False, solo_ordenes: Optional[List[str]] = None
) -> bool:
    """
    Ejecuta los flujos indicados:
    1. Obtiene las órdenes (estados FILTER_STATUS) una sola vez
    2. Cada flujo selecciona sus órdenes
    3. Consulta en Servientrega todas las guías necesarias (sin repetir)
    4. Cada flujo procesa sus órdenes

    Args:
        solo_ordenes: IDs de órdenes a procesar (para pruebas); None = todas

    Returns:
        False si algún flujo no se pudo ejecutar (para que el cron marque fallo)
    """
    if dry_run:
        logger.info("🧪 MODO DRY RUN — no se modificará ninguna orden")
    if not API_KEY:
        raise ConfigIncompleta("API_KEY no configurada")

    exito = True
    flujos = []
    for nombre in nombres:
        try:
            flujos.append(FLUJOS[nombre]())
        except ConfigIncompleta as e:
            logger.error(f"❌ Flujo '{nombre}' omitido: {e}")
            exito = False

    if not flujos:
        return False

    logger.info("🔄 Obteniendo órdenes...")
    ordenes = get_orders(FILTER_STATUS)

    if solo_ordenes:
        pedidas = set(solo_ordenes)
        ordenes = [o for o in ordenes if str(o["id"]) in pedidas]
        faltantes = pedidas - {str(o["id"]) for o in ordenes}
        logger.info(f"🎯 Procesando solo las órdenes: {', '.join(sorted(pedidas))}")
        if faltantes:
            logger.error(
                f"❌ Órdenes no encontradas entre las de estado {FILTER_STATUS}: "
                f"{', '.join(sorted(faltantes))}"
            )
            exito = False

    con_guia = [o for o in ordenes if guia_de(o)]
    logger.info(f"📌 Total de órdenes obtenidas: {len(ordenes)}")
    logger.info(f"⏭️ Órdenes omitidas (sin guía): {len(ordenes) - len(con_guia)}")

    seleccion = {}
    for flujo in list(flujos):
        elegidas = [o for o in con_guia if flujo.seleccionar(o)]
        try:
            flujo.preparar(elegidas)
        except Exception as e:
            logger.error(f"❌ Flujo '{flujo.nombre}' omitido: {e}")
            flujos.remove(flujo)
            exito = False
            continue
        seleccion[flujo.nombre] = elegidas
        logger.info(f"🔍 Flujo '{flujo.nombre}': {len(elegidas)} órdenes a revisar")

    guias = sorted({guia_de(o) for lista in seleccion.values() for o in lista})
    trackings = consultar_guias(guias) if guias else {}

    for flujo in flujos:
        resumen = Counter()
        for order in seleccion[flujo.nombre]:
            tracking = trackings.get(guia_de(order))
            if tracking is None:
                resumen["error_servientrega"] += 1
            elif not tracking.encontrada:
                resumen["guia_no_localizada"] += 1
            elif not tracking.es_valido:
                resumen["html_invalido"] += 1
            else:
                try:
                    resumen[flujo.procesar(order, tracking, dry_run)] += 1
                except Exception:
                    logger.exception(f"❌ Excepción procesando orden {order['id']} en '{flujo.nombre}'")
                    resumen["error_procesando"] += 1
        _log_resumen(flujo.nombre, len(seleccion[flujo.nombre]), resumen)

    if trackings and not servientrega_funciona(trackings):
        exito = False

    logger.info("⏱️ Ciclo completado.\n")
    return exito


def servientrega_funciona(trackings: Dict[str, Optional[Tracking]]) -> bool:
    """
    Detecta si Servientrega cambió su página o dejó de responder. Solo alerta cuando
    el problema afecta a TODAS las guías: una guía rara aislada no es un cambio de
    estructura. Si devuelve False se envía una alerta por Telegram y el cron termina con error.
    """
    sin_respuesta = sum(1 for t in trackings.values() if t is None)
    no_localizadas = sum(1 for t in trackings.values() if t is not None and not t.encontrada)
    html_invalido = sum(1 for t in trackings.values() if t is not None and not t.es_valido)
    validos = [t for t in trackings.values() if t is not None and t.encontrada and t.es_valido]
    con_eventos = [t for t in validos if t.eventos]

    problema = None
    if not validos:
        problema = (
            f"ninguna de las {len(trackings)} guías se pudo leer "
            f"(sin respuesta: {sin_respuesta}, sin estructura esperada: {html_invalido}, "
            f"no localizadas: {no_localizadas})"
        )
    elif all(t.estado_actual is None for t in validos):
        problema = "ninguna guía muestra 'Estado actual' (div.estimated-delivery span)"
    elif con_eventos and all(e.fecha is None for t in con_eventos for e in t.eventos):
        problema = "ningún evento tiene fecha legible (¿cambió el formato de fecha?)"

    if problema:
        logger.critical(
            f"🚨 ALERTA SERVIENTREGA: {problema}. "
            f"Posible cambio en la página de tracking; el bot no puede trabajar."
        )
        enviar_alerta(
            f"🚨 Bot Servientrega → Pancake\n"
            f"{problema}.\n"
            f"Posible cambio en la página de tracking de Servientrega: el bot no puede trabajar."
        )
        return False

    if html_invalido:
        logger.warning(
            f"⚠️ {html_invalido} guía(s) sin la estructura esperada (las demás sí). "
            f"Revisar logs CRITICAL arriba."
        )
    return True


def _log_resumen(nombre: str, total: int, resumen: Counter) -> None:
    logger.info(f"\n📊 RESUMEN FLUJO '{nombre.upper()}'")
    logger.info("=" * 50)
    logger.info(f"🟦 Órdenes revisadas : {total}")
    for resultado, cantidad in resumen.most_common():
        logger.info(f"   {resultado:<20}: {cantidad}")
    logger.info("=" * 50)
