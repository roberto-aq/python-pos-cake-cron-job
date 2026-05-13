"""
Punto de entrada principal para Cron Job en Render
Ejecuta el scraping de tracking de Servientrega una sola vez
"""
import os
from scraper import process_servientrega_orders
from datetime import datetime
import logging

logger = logging.getLogger("ServientregaBot")

if __name__ == "__main__":
    dry_run = os.getenv("DRY_RUN", "false").lower() == "true"

    logger.info(f"\n{'='*60}")
    logger.info(f"🚀 INICIO DE CRON JOB - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info(f"{'='*60}\n")

    try:
        process_servientrega_orders(dry_run=dry_run)
    except Exception as e:
        logger.error(f"❌ Error crítico en el cron job: {e}")
    
    logger.info(f"\n{'='*60}")
    logger.info(f"🏁 FIN DE CRON JOB - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info(f"{'='*60}\n")
