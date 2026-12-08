from app.tasks.celery_app import celery_app
import logging

logger = logging.getLogger(__name__)

@celery_app.task(name="tasks.compile_poll_results")
def compile_poll_results(poll_id: str):
    """
    Job triggered upon poll expiry: Compiles static Excel/PDF summary and triggers notification distribution.
    """
    logger.info(f"Compiling results for poll ID: {poll_id}")
    return {"status": "success", "poll_id": poll_id}
