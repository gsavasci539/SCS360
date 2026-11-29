import asyncio
import logging
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import selectinload

from app.core.database import AsyncSessionLocal
from app.core.security import PASSWORD_RESET_TOKEN_TTL, password_reset_expiry
from app.infrastructure.models.models import NotificationJob, NotificationStatus
from app.infrastructure.notifications.base import ProviderResult, safe_provider_error, safe_provider_response
from app.infrastructure.notifications.dispatcher import NotificationDispatcher

logger = logging.getLogger("scs360.worker")
dispatcher = NotificationDispatcher()
POLL_INTERVAL = 10


def claimable(now):
    return (NotificationJob.status == NotificationStatus.PENDING,
        or_(NotificationJob.scheduled_at <= now, and_(
            NotificationJob.reference_type == "PASSWORD_RESET",
            NotificationJob.created_at <= now - PASSWORD_RESET_TOKEN_TTL)),
        or_(NotificationJob.locked_until.is_(None), NotificationJob.locked_until <= now))


async def scrub_expired_reset_history(db, now):
    eligible = (
        NotificationJob.reference_type == "PASSWORD_RESET",
        NotificationJob.status.in_((NotificationStatus.SENT, NotificationStatus.FAILED, NotificationStatus.CANCELLED)),
        NotificationJob.created_at <= now - PASSWORD_RESET_TOKEN_TTL,
        NotificationJob.body != "",
        or_(NotificationJob.locked_until.is_(None), NotificationJob.locked_until <= now),
    )
    batch = select(NotificationJob.id).where(*eligible).order_by(NotificationJob.created_at, NotificationJob.id).limit(20)
    # Recheck eligibility on the UPDATE so a concurrent retry or lease is preserved.
    await db.execute(update(NotificationJob).where(*eligible, NotificationJob.id.in_(batch))
        .values(body="").execution_options(synchronize_session=False))
    await db.commit()


async def process_pending_jobs(session_factory=None, delivery=None):
    session_factory = session_factory or AsyncSessionLocal
    delivery = delivery or dispatcher
    async with session_factory() as db:
        now = datetime.now(UTC)
        await scrub_expired_reset_history(db, now)
        ids = (await db.execute(select(NotificationJob.id).where(*claimable(now))
            .order_by(NotificationJob.scheduled_at).limit(20))).scalars().all()
        for identifier in ids:
            token = uuid4()
            claimed = await db.execute(update(NotificationJob).where(
                NotificationJob.id == identifier, *claimable(datetime.now(UTC)))
                .values(lock_token=token, locked_until=datetime.now(UTC) + timedelta(minutes=5)))
            await db.commit()
            if claimed.rowcount != 1:
                continue
            job = (await db.execute(select(NotificationJob).where(NotificationJob.id == identifier)
                .options(selectinload(NotificationJob.recipients)))).scalar_one()
            try:
                if job.reference_type == "PASSWORD_RESET" and (
                    not job.body or password_reset_expiry(job.created_at) <= datetime.now(UTC)
                ):
                    for recipient in job.recipients:
                        if recipient.status != NotificationStatus.SENT:
                            recipient.status = NotificationStatus.CANCELLED
                            recipient.error_message = "Şifre sıfırlama bağlantısı artık geçerli değil"
                    job.status, job.body = NotificationStatus.CANCELLED, ""
                    job.processed_at = datetime.now(UTC)
                    job.locked_until, job.lock_token = None, None
                    await db.commit()
                    continue
                for recipient in job.recipients:
                    if recipient.status in {NotificationStatus.SENT, NotificationStatus.CANCELLED}:
                        continue
                    try:
                        result = await asyncio.wait_for(delivery.dispatch(job.channel,
                            recipient.recipient_address, job.subject, job.body), timeout=120)
                    except Exception as exc:
                        logger.warning("notification_provider_failed error_type=%s", type(exc).__name__)
                        result = ProviderResult(success=False, message="Bildirim sağlayıcısı yanıt vermedi")
                    recipient.provider_response = safe_provider_response(result.response)
                    recipient.error_message = safe_provider_error(None if result.success else result.message)
                    recipient.status = NotificationStatus.SENT if result.success else NotificationStatus.FAILED
                    if result.success:
                        recipient.sent_at = datetime.now(UTC)
                    job.locked_until = datetime.now(UTC) + timedelta(minutes=5)
                    # Commit each delivery so a later provider failure doesn't replay earlier recipients.
                    await db.commit()
                all_sent = bool(job.recipients) and all(recipient.status in {
                    NotificationStatus.SENT, NotificationStatus.CANCELLED} for recipient in job.recipients)
                if all_sent:
                    job.status, job.processed_at = NotificationStatus.SENT, datetime.now(UTC)
                    if job.reference_type == "PASSWORD_RESET":
                        # The reset link contains a bearer secret needed only for delivery.
                        job.body = ""
                else:
                    job.retry_count += 1
                    job.status = NotificationStatus.FAILED if not job.recipients or job.retry_count >= job.max_retries else NotificationStatus.PENDING
                    job.scheduled_at = datetime.now(UTC) + timedelta(seconds=min(3600, 60 * 2 ** min(job.retry_count, 6)))
                job.locked_until, job.lock_token = None, None
                await db.commit()
            except Exception as exc:
                await db.rollback()
                # The durable lease expires after a crashed attempt.
                logger.error("notification_job_attempt_failed error_type=%s", type(exc).__name__)


async def run_worker():
    logger.info("Notification outbox worker started")
    while True:
        try:
            await process_pending_jobs()
        except Exception as exc:
            logger.error("notification_worker_iteration_failed error_type=%s", type(exc).__name__)
        await asyncio.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    asyncio.run(run_worker())
