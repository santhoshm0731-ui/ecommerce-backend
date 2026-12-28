from django.db import models
from django.conf import settings
from products.models import ProductVariant
from django.utils import timezone


class Order(models.Model):

    STATUS_CHOICES = [
        ("PENDING", "Pending"),
        ("CONFIRMED", "Confirmed"),
        ("SHIPPED", "Shipped"),
        ("DELIVERED", "Delivered"),
        ("CANCELLED", "Cancelled"),
    ]

    types = [
        ("ONLINE", "online"),
        ("COD", "cod")
    ]
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="orders",
        on_delete=models.PROTECT
    )
    order_number = models.CharField(
        max_length=30,
        unique=True
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="PENDING"
    )
    total_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )
    shipping_address = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)
    payment_method=models.CharField(default='ONLINE',choices=types,max_length=15)
    checkout_session = models.OneToOneField(
        "CheckoutSession",
        on_delete=models.PROTECT,
        related_name="order",
        null=True,
        blank=True
    )

    def __str__(self):
        return self.order_number


class OrderItem(models.Model):

    order = models.ForeignKey(
        Order,
        on_delete=models.PROTECT,
        related_name="items"
    )

    product_variant = models.ForeignKey(
        "products.ProductVariant",
        on_delete=models.PROTECT,
        related_name="order_items"
    )

    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.DecimalField(
        max_digits=10,
        decimal_places=2
    )

    subtotal = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    def __str__(self):
        return f"{self.order.order_number} - {self.product_variant.sku}"

class CheckoutSession(models.Model):

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"
        EXPIRED = "EXPIRED", "Expired"
        REFUND_REQUIRED = "REFUND_REQUIRED", "Refund Required"

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="checkout_sessions"
    )
    shipping_address = models.TextField()
    total_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING
    )

    stock_reserved = models.BooleanField(
        default=False
    )

    stock_released = models.BooleanField(
        default=False
    )

    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(
        auto_now_add=True
    )
    updated_at = models.DateTimeField(
        auto_now=True
    )
    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(total_amount__gte=0),
                name="checkout_session_total_non_negative"
            )
        ]
        indexes = [
            models.Index(
                fields=["status", "expires_at"],
                name="checkout_status_expiry_idx"
            )
        ]
    def __str__(self):
        return f"Checkout {self.pk} - {self.status}"

class CheckoutSessionItem(models.Model):
    checkout_session = models.ForeignKey(
        CheckoutSession,
        on_delete=models.CASCADE,
        related_name="items"
    )
    product_variant = models.ForeignKey(
        ProductVariant,
        on_delete=models.PROTECT,
        related_name="checkout_session_items"
    )

    quantity = models.PositiveIntegerField()

    unit_price = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    subtotal = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "checkout_session",
                    "product_variant"
                ],
                name="unique_checkout_session_variant"
            ),

            models.CheckConstraint(
                condition=models.Q(quantity__gt=0),
                name="checkout_item_quantity_positive"
            ),

            models.CheckConstraint(
                condition=models.Q(unit_price__gte=0),
                name="checkout_item_price_non_negative"
            ),

            models.CheckConstraint(
                condition=models.Q(subtotal__gte=0),
                name="checkout_item_subtotal_non_negative"
            ),

            models.CheckConstraint(
                condition=models.Q(
                    subtotal=models.F("unit_price") *
                    models.F("quantity")
                ),
                name="checkout_item_subtotal_valid"
            )
        ]

    def __str__(self):
        return (
            f"Checkout {self.checkout_session_id} - "
            f"Variant {self.product_variant_id} - "
            f"Quantity {self.quantity}"
        )