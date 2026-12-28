import razorpay
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from ..models import CheckoutSession
from payments.models import Payment
from cart.models import Cart
from .stock_service import release_stock
from .order_service import finalize_online_order


def expire_checkout_session(session_id):
    return reconcile_checkout_session(session_id, expired_only=True)


def reconcile_checkout_session(session_id, *, expired_only=False):
    sessions = CheckoutSession.objects.filter(
        id=session_id, status=CheckoutSession.Status.PENDING
    )
    if expired_only:
        sessions = sessions.filter(expires_at__lte=timezone.now())
    session = sessions.first()
    if session is None:
        return "SKIPPED"
    payment = Payment.objects.filter(
        checkout_session=session
    ).first()
    checked_order_id = (
        payment.razorpay_order_id if payment else None
    )

    if payment:
        if not checked_order_id:
            return "RECONCILIATION_REQUIRED"

        client = razorpay.Client(
            auth=(
                settings.RAZORPAY_KEY_ID,
                settings.RAZORPAY_KEY_SECRET
            )
        )
        try:
            razorpay_order = client.order.fetch(
                checked_order_id
            )
            payment_response = client.order.payments(
                checked_order_id
            )
            razorpay_payments = payment_response["items"]
        except Exception:
            return "RETRY_REQUIRED"
        for razorpay_payment in razorpay_payments:
            if razorpay_payment.get("status") == "captured":
                if razorpay_payment.get("order_id") != checked_order_id:
                    return "RECONCILIATION_REQUIRED"
                result = finalize_online_order(
                    razorpay_payment=razorpay_payment
                )
                if result.get("refund_required"):
                    return "REFUND_REQUIRED"
                return "PAYMENT_COMPLETED"
        if razorpay_order.get("status") == "paid":
            return "RECONCILIATION_REQUIRED"
        for razorpay_payment in razorpay_payments:
            if razorpay_payment.get("status") != "failed":
                return "PAYMENT_UNRESOLVED"
        if razorpay_order.get("status") not in [
            "created",
            "attempted"
        ]:
            return "RECONCILIATION_REQUIRED"
    if session.expires_at > timezone.now():
        return "UNPAID"

    with transaction.atomic():
        Cart.objects.select_for_update().filter(
            customer_id=session.customer_id
        ).first()

        session = CheckoutSession.objects.select_for_update().get(
            id=session_id
        )

        if session.status != CheckoutSession.Status.PENDING:
            return "SKIPPED"

        if session.expires_at > timezone.now():
            return "SKIPPED"

        payment = (
            Payment.objects
            .select_for_update()
            .filter(checkout_session=session)
            .first()
        )

        current_order_id = (
            payment.razorpay_order_id if payment else None
        )

        if current_order_id != checked_order_id:
            return "RETRY_REQUIRED"

        if payment and payment.status not in [
            "PENDING",
            "FAILED"
        ]:
            return "RECONCILIATION_REQUIRED"

        session.status = CheckoutSession.Status.EXPIRED

        session.save(
            update_fields=["status", "updated_at"]
        )

        release_stock(session.id)

    return "EXPIRED"