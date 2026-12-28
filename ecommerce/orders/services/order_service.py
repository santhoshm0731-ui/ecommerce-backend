import uuid
from decimal import Decimal
from django.db import transaction
from rest_framework.exceptions import ValidationError
from ..models import Order, OrderItem, CheckoutSession
from payments.models import Payment
from cart.models import Cart, CartItem

@transaction.atomic
def finalize_online_order(
    razorpay_payment,
    razorpay_signature=None
):
    razorpay_order_id = razorpay_payment.get("order_id")
    razorpay_payment_id = razorpay_payment.get("id")

    if not razorpay_order_id or not razorpay_payment_id:
        raise ValidationError("Invalid payment details.")

    if razorpay_payment.get("status") != "captured":
        raise ValidationError("Payment is not captured.")

    payment_reference = Payment.objects.filter(
        razorpay_order_id=razorpay_order_id
    ).first()
    if payment_reference is None:
        raise ValidationError("Payment not found.")
    if payment_reference.checkout_session_id is None:
        raise ValidationError(
            "Payment does not belong to a checkout session."
        )

    cart = Cart.objects.select_for_update().filter(
        customer_id=payment_reference.customer_id
    ).first()
    session = CheckoutSession.objects.select_for_update().get(
        id=payment_reference.checkout_session_id
    )
    payment = Payment.objects.select_for_update().get(
        id=payment_reference.id,
        checkout_session=session
    )

    if payment.customer_id != session.customer_id:
        raise ValidationError("Payment ownership mismatch.")

    if payment.razorpay_order_id != razorpay_order_id:
        raise ValidationError("Razorpay order mismatch.")

    if payment.amount != session.total_amount:
        raise ValidationError("Checkout amount mismatch.")

    if razorpay_payment.get("amount") != int(payment.amount * 100):
        raise ValidationError("Payment amount mismatch.")

    if razorpay_payment.get("currency") != "INR":
        raise ValidationError("Payment currency mismatch.")

    if (
        payment.razorpay_payment_id
        and payment.razorpay_payment_id != razorpay_payment_id
        and payment.status in [
            "SUCCESS",
            "REFUND_INITIATED",
            "REFUNDED"
        ]
    ):
        raise ValidationError("Payment ID conflict.")

    existing_order = Order.objects.filter(
        checkout_session=session
    ).first()
    if existing_order is not None:
        if (
            payment.order_id != existing_order.id
            or payment.razorpay_payment_id != razorpay_payment_id
        ):
            raise ValidationError(
                "Payment reconciliation required."
            )
        return {
            "order_id": existing_order.id,
            "order_number": existing_order.order_number,
            "order_status": existing_order.status,
            "payment_status": payment.status,
            "checkout_status": session.status,
            "already_processed": True,
            "refund_required": False
        }
    if payment.status in ["REFUND_INITIATED", "REFUNDED"]:
        return {
            "order_id": None,
            "payment_status": payment.status,
            "checkout_status": session.status,
            "refund_required": (
                payment.status == "REFUND_INITIATED"
            )
        }
    if payment.status not in ["PENDING", "FAILED", "SUCCESS"]:
        raise ValidationError("Invalid payment status.")
    payment.razorpay_payment_id = razorpay_payment_id
    payment.status = "SUCCESS"
    payment_fields = [
        "razorpay_payment_id",
        "status"
    ]
    if razorpay_signature:
        payment.razorpay_signature = razorpay_signature
        payment_fields.append("razorpay_signature")

    payment.save(update_fields=payment_fields)

    if (
        session.status != CheckoutSession.Status.PENDING
        or not session.stock_reserved
        or session.stock_released
    ):
        session.status = CheckoutSession.Status.REFUND_REQUIRED
        session.save(
            update_fields=["status", "updated_at"]
        )
        return {
            "order_id": None,
            "payment_status": payment.status,
            "checkout_status": session.status,
            "refund_required": True
        }
    session_items = list(
        session.items.order_by("product_variant_id")
    )
    if not session_items:
        raise ValidationError("Checkout session is empty.")
    snapshot_total = sum(
        (item.subtotal for item in session_items),
        Decimal("0.00")
    )
    if snapshot_total != session.total_amount:
        raise ValidationError("Checkout total mismatch.")
    order = Order.objects.create(
        customer=session.customer,
        checkout_session=session,
        order_number=uuid.uuid4().hex[:12].upper(),
        total_amount=session.total_amount,
        shipping_address=session.shipping_address,
        payment_method="ONLINE",
        status="CONFIRMED"
    )
    OrderItem.objects.bulk_create([
        OrderItem(
            order=order,
            product_variant_id=item.product_variant_id,
            quantity=item.quantity,
            unit_price=item.unit_price,
            subtotal=item.subtotal
        )
        for item in session_items
    ])

    payment.order = order
    payment.save(update_fields=["order"])
    if cart is not None:
        for item in session_items:
            cart_item = CartItem.objects.filter(
                cart=cart,
                variant_id=item.product_variant_id
            ).first()
            if cart_item is None:
                continue
            if cart_item.quantity <= item.quantity:
                cart_item.delete()
            else:
                cart_item.quantity -= item.quantity
                cart_item.save(
                    update_fields=["quantity"]
                )

    session.status = CheckoutSession.Status.COMPLETED
    session.save(
        update_fields=["status", "updated_at"]
    )
    return {
        "order_id": order.id,
        "order_number": order.order_number,
        "order_status": order.status,
        "payment_status": payment.status,
        "checkout_status": session.status,
        "already_processed": False,
        "refund_required": False
    }