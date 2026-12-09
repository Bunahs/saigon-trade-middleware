
import asyncio
import logging
import os

from app.integrations.google_sheets.client import (
    GoogleSheetsClient,
)
from app.integrations.hubspot.client import HubSpotClient
from app.integrations.odoo.client import OdooJson2Client
from app.services.hubspot_contact_sync import (
    HubSpotContactSyncService,
)
from app.services.webhook_processor import (
    HubSpotWebhookProcessor,
    WebhookProcessingError,
)
from app.workers.webhook_worker import (
    claim_event_batch,
    mark_event_failure,
    mark_event_success,
)


logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)

logger = logging.getLogger("saigon_trade.worker")


def load_settings():
    try:
        poll_interval = float(
            os.getenv("WORKER_POLL_INTERVAL_SECONDS", "2")
        )
        batch_size = int(
            os.getenv("WORKER_BATCH_SIZE", "1")
        )
        max_attempts = int(
            os.getenv("WORKER_MAX_ATTEMPTS", "5")
        )
    except ValueError as exc:
        raise RuntimeError(
            "Invalid Worker configuration."
        ) from exc

    if poll_interval < 0.1:
        raise RuntimeError(
            "Worker poll interval must be at least 0.1 seconds."
        )

    if not 1 <= batch_size <= 50:
        raise RuntimeError(
            "Worker batch size must be between 1 and 50."
        )

    if not 1 <= max_attempts <= 20:
        raise RuntimeError(
            "Worker max attempts must be between 1 and 20."
        )

    return {
        "poll_interval": poll_interval,
        "batch_size": batch_size,
        "max_attempts": max_attempts,
    }


async def record_failure(
    event: dict,
    message: str,
    retryable: bool,
    max_attempts: int,
):
    event_id = event["id"]
    attempt_count = event["attempt_count"]

    try:
        updated = await asyncio.to_thread(
            mark_event_failure,
            event_id=event_id,
            error_message=message,
            retryable=retryable,
            max_attempts=max_attempts,
        )
    except Exception:
        logger.exception(
            "Could not persist webhook failure status.",
            extra={"event_id": event_id},
        )
        return

    if not updated:
        logger.warning(
            "Worker no longer owns the event lease.",
            extra={"event_id": event_id},
        )
        return

    will_retry = (
        retryable
        and attempt_count < max_attempts
    )

    if will_retry:
        logger.warning(
            "Webhook event scheduled for retry.",
            extra={
                "event_id": event_id,
                "attempt": attempt_count,
            },
        )
    else:
        logger.error(
            "Webhook event marked as failed.",
            extra={
                "event_id": event_id,
                "attempt": attempt_count,
            },
        )


async def process_one_event(
    processor: HubSpotWebhookProcessor,
    event: dict,
    max_attempts: int,
):
    event_id = event["id"]
    attempt_count = event["attempt_count"]

    try:
        await processor.process_event(event)

    except WebhookProcessingError as exc:
        await record_failure(
            event=event,
            message=str(exc),
            retryable=exc.retryable,
            max_attempts=max_attempts,
        )
        return

    except Exception:
        # Avoid storing unexpected exception details or Contact data.
        logger.exception(
            "Unexpected webhook processing error.",
            extra={
                "event_id": event_id,
                "attempt": attempt_count,
            },
        )

        await record_failure(
            event=event,
            message="Unexpected worker processing error.",
            retryable=True,
            max_attempts=max_attempts,
        )
        return

    try:
        updated = await asyncio.to_thread(
            mark_event_success,
            event_id,
        )
    except Exception:
        logger.exception(
            "Could not mark webhook event successful.",
            extra={"event_id": event_id},
        )
        return

    if updated:
        logger.info(
            "Webhook event processed successfully.",
            extra={
                "event_id": event_id,
                "attempt": attempt_count,
            },
        )
    else:
        logger.warning(
            "Webhook event completed but lease ownership was lost.",
            extra={"event_id": event_id},
        )


async def run_worker():
    settings = load_settings()

    logger.info(
        "Starting HubSpot webhook worker.",
        extra={
            "poll_interval": settings["poll_interval"],
            "batch_size": settings["batch_size"],
            "max_attempts": settings["max_attempts"],
        },
    )

    # Google Sheets uses a synchronous HTTP session.
    with GoogleSheetsClient.from_environment() as sheets:

        async with (
            HubSpotClient.from_environment() as hubspot,
            OdooJson2Client.from_environment() as odoo,
        ):
            contact_sync = HubSpotContactSyncService(
                hubspot_client=hubspot,
                odoo_client=odoo,
            )

            processor = HubSpotWebhookProcessor(
                contact_sync=contact_sync,
                google_sheets=sheets,
            )

            logger.info("Worker services initialized successfully.")

            while True:
                try:
                    events = await asyncio.to_thread(
                        claim_event_batch,
                        batch_size=settings["batch_size"],
                        provider="hubspot",
                    )

                except Exception:
                    logger.exception(
                        "Could not claim webhook events from PostgreSQL."
                    )
                    await asyncio.sleep(settings["poll_interval"])
                    continue

                if not events:
                    await asyncio.sleep(settings["poll_interval"])
                    continue

                # Process sequentially to reduce simultaneous
                # Google Sheets writes and lease contention.
                for event in events:
                    await process_one_event(
                        processor=processor,
                        event=event,
                        max_attempts=settings["max_attempts"],
                    )


if __name__ == "__main__":
    try:
        asyncio.run(run_worker())

    except KeyboardInterrupt:
        logger.info("Worker shutdown requested.")

    except Exception:
        logger.exception("Worker could not start.")
        raise SystemExit(1)
