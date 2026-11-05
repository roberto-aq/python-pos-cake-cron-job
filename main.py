"""
Punto de entrada principal para Cron Jobs en Render
Ejecuta uno o varios flujos una sola vez:
    python main.py --flujo agencia distribucion
    python main.py --flujo entregado
"""
import argparse
import logging
import os
import sys
from datetime import datetime

from api import ApiError
from config import LOG_FOLDER
from flujos import FLUJOS, ConfigIncompleta, ejecutar

logger = logging.getLogger("ServientregaBot")


def configurar_logs() -> None:
    os.makedirs(LOG_FOLDER, exist_ok=True)
    log_filename = os.path.join(LOG_FOLDER, f"bot_{datetime.now().strftime('%Y-%m-%d')}.log")
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[
            logging.FileHandler(log_filename, encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Bot de tracking Servientrega → Pages.fm")
    parser.add_argument(
        "--flujo",
        nargs="+",
        choices=sorted(FLUJOS),
        default=["agencia"],
        help="Flujos a ejecutar (por defecto: agencia)",
    )
    parser.add_argument(
        "--orden",
        nargs="+",
        metavar="ID",
        help="Procesa solo estas órdenes (para pruebas)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="No modifica órdenes (equivale a DRY_RUN=true)",
    )
    args = parser.parse_args()
    dry_run = args.dry_run or os.getenv("DRY_RUN", "false").lower() == "true"

    configurar_logs()

    logger.info(f"\n{'='*60}")
    logger.info(f"🚀 INICIO DE CRON JOB - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info(f"   Flujos: {', '.join(args.flujo)}")
    logger.info(f"{'='*60}\n")

    try:
        ok = ejecutar(args.flujo, dry_run=dry_run, solo_ordenes=args.orden)
    except (ApiError, ConfigIncompleta) as e:
        logger.error(f"❌ Error crítico en el cron job: {e}")
        ok = False
    except Exception:
        logger.exception("❌ Error crítico en el cron job")
        ok = False

    logger.info(f"\n{'='*60}")
    logger.info(f"🏁 FIN DE CRON JOB - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info(f"{'='*60}\n")

    # Código de salida ≠ 0 para que Render marque la ejecución como fallida
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
