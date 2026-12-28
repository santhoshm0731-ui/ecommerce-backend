from datetime import timedelta
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from ..models import CheckoutSession, CheckoutSessionItem
from .stock_service import reserve_stock
from products.models import ProductVariant
from cart.models import Cart, CartItem

@transaction.atomic
def create_checkout_session(customer, shipping_address):
    cart = Cart.objects.select_for_update().filter(
        customer=customer
    ).first()
    if not cart:
        raise ValidationError("Cart does not exist.")

    existing_session = CheckoutSession.objects.filter(
        customer=customer,
        status=CheckoutSession.Status.PENDING
    ).first()
    if existing_session:
        raise ValidationError({
            "checkout_session_id": existing_session.id,
            "detail": "You already have a pending checkout session."
        })
    cart_items = list(
        CartItem.objects.filter(cart=cart)
        .order_by("variant_id")
    )
    if not cart_items:
        raise ValidationError("Your cart is empty.")
    variant_ids = [
        item.variant_id
        for item in cart_items
    ]
    variants = {
        variant.id: variant
        for variant in ProductVariant.objects
        .select_for_update()
        .filter(id__in=variant_ids)
        .order_by("id")
    }
    total_amount = Decimal("0.00")
    session_items = []
    for item in cart_items:
        variant = variants[item.variant_id]
        if item.quantity <= 0:
            raise ValidationError(
                "Invalid product quantity."
            )
        if not variant.is_active:
            raise ValidationError(
                "Product variant is not available."
            )
        if not variant.product.is_active:
            raise ValidationError(
                "Product is not available."
            )
        if item.quantity > variant.stock:
            raise ValidationError(
                "Requested quantity exceeds available stock."
            )
        unit_price = variant.price
        subtotal = unit_price * item.quantity
        total_amount += subtotal
        session_items.append({
            "product_variant": variant,
            "quantity": item.quantity,
            "unit_price": unit_price,
            "subtotal": subtotal
        })
    if total_amount <= 0:
        raise ValidationError(
            "Online payment amount must be greater than zero."
        )
    session = CheckoutSession.objects.create(
        customer=customer,
        shipping_address=shipping_address,
        total_amount=total_amount,
        status=CheckoutSession.Status.PENDING,
        expires_at=timezone.now() + timedelta(minutes=15)
    )
    CheckoutSessionItem.objects.bulk_create([
        CheckoutSessionItem(
            checkout_session=session,
            **item
        )
        for item in session_items
    ])
    reserve_stock(session.id)
    return session