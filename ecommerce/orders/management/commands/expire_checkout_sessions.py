import logging
from django.core.management.base import BaseCommand
from django.utils import timezone
from orders.models import CheckoutSession
from orders.services.expiry_service import (
    expire_checkout_session
)
logger = logging.getLogger(__name__)

class Command(BaseCommand):

    help = "Expire abandoned checkout sessions"

    def handle(self, *args, **options):
        session_ids = list(
            CheckoutSession.objects.filter(
                status=CheckoutSession.Status.PENDING,
                expires_at__lte=timezone.now()
            )
            .order_by("expires_at")
            .values_list("id", flat=True)
        )
        for session_id in session_ids:
            try:
                result = expire_checkout_session(
                    session_id
                )
                self.stdout.write(
                    f"Session {session_id}: {result}"
                )
            except Exception:
                logger.exception(
                    "Checkout expiry failed for session %s",
                    session_id
                )
                self.stderr.write(
                    f"Session {session_id}: ERROR"
                )
        self.stdout.write(
            self.style.SUCCESS(
                "Checkout expiry check completed."
            )
        )