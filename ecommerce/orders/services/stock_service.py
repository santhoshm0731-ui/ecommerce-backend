from django.db import transaction
from rest_framework.exceptions import ValidationError
from ..models import CheckoutSession
from products.models import ProductVariant


@transaction.atomic
def reserve_stock(checkout_session_id):

    session = CheckoutSession.objects.select_for_update().get(
        id=checkout_session_id
    )

    if session.status != CheckoutSession.Status.PENDING:
        raise ValidationError(
            "Checkout session is not pending."
        )

    if session.stock_released:
        raise ValidationError(
            "Stock reservation has already been released."
        )

    if session.stock_reserved:
        return session

    items = list(
        session.items.order_by("product_variant_id")
    )

    if not items:
        raise ValidationError(
            "Checkout session is empty."
        )

    variant_ids = [
        item.product_variant_id
        for item in items
    ]

    variants = {
        variant.id: variant
        for variant in ProductVariant.objects
        .select_for_update()
        .filter(id__in=variant_ids)
        .order_by("id")
    }

    for item in items:
        variant = variants[item.product_variant_id]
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
        if variant.stock < item.quantity:
            raise ValidationError(
                "Requested quantity exceeds available stock."
            )
    for item in items:
        variant = variants[item.product_variant_id]
        variant.stock -= item.quantity
        variant.save(update_fields=["stock"])
    session.stock_reserved = True
    session.save(
        update_fields=[
            "stock_reserved",
            "updated_at"
        ]
    )
    return session

@transaction.atomic
def release_stock(checkout_session_id):
    session = CheckoutSession.objects.select_for_update().get(
        id=checkout_session_id
    )
    if session.status not in [
        CheckoutSession.Status.CANCELLED,
        CheckoutSession.Status.EXPIRED
    ]:
        raise ValidationError(
            "Stock cannot be released for this session."
        )
    if not session.stock_reserved:
        return session
    if session.stock_released:
        return session
    items = list(
        session.items.order_by("product_variant_id")
    )
    variant_ids = [
        item.product_variant_id
        for item in items
    ]
    variants = {
        variant.id: variant
        for variant in ProductVariant.objects
        .select_for_update()
        .filter(id__in=variant_ids)
        .order_by("id")
    }
    for item in items:
        variant = variants[item.product_variant_id]
        variant.stock += item.quantity
        variant.save(update_fields=["stock"])
    session.stock_released = True
    session.save(
        update_fields=[
            "stock_released",
            "updated_at"
        ]
    )
    return session