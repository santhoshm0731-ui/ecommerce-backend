from .models import Order, OrderItem
from rest_framework import serializers

class OrderSerializer(serializers.ModelSerializer):
    class Meta:
        model = Order
        fields = [
            "id",
            "customer",
            "order_number",
            "status",
            "total_amount",
            "shipping_address",
            "created_at",
            "payment_method"
        ]
        read_only_fields = [
            "id",
            "customer",
            "order_number",
            "status",
            "total_amount",
            "created_at",
            "payment_method"
        ]


class OrderItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderItem
        fields = [
            "id",
            "order",
            "product_variant",
            "quantity",
            "unit_price",
            "subtotal",
        ]
        read_only_fields = [
            "id",
            "order",
            "unit_price",
            "subtotal",
        ]

    def validate_quantity(self, value):
        if value <= 0:
            raise serializers.ValidationError(
                "Product quantity must be greater than 0."
            )
        return value

    def validate(self, attrs):
        variant = attrs.get(
            "product_variant",
            self.instance.product_variant if self.instance else None
        )

        quantity = attrs.get(
            "quantity",
            self.instance.quantity if self.instance else 1
        )

        if variant is None:
            raise serializers.ValidationError({
                "product_variant": "A product variant is required."
            })

        if not variant.is_active:
            raise serializers.ValidationError(
                "The selected variant is currently unavailable."
            )

        if not variant.product.is_active:
            raise serializers.ValidationError(
                "The product is currently unavailable."
            )

        if quantity > variant.stock:
            raise serializers.ValidationError({
                "quantity": "Requested quantity exceeds available stock."
            })

        return attrs

class CheckoutSerializer(serializers.Serializer):
    address_id=serializers.IntegerField(required=True)
    payment_method=serializers.ChoiceField(choices=Order.types, required=True)
    def validate_address_id(self,value):
        if not self.context['request'].user.addresses.filter(id=value).exists():
            raise serializers.ValidationError("Invalid address")
        return value

class OrderCancelSerializer(serializers.Serializer):
    order_id=serializers.IntegerField(required=True)
    def validate_order_id(self,value):
        if not self.context['request'].user.orders.filter(id=value).exists():
            raise serializers.ValidationError('Invalid order id.')
        return value

class AdminOrderSerializer(serializers.ModelSerializer):
    status=serializers.ChoiceField(choices=Order.STATUS_CHOICES,required=True)
    class Meta:
        model = Order
        fields = [
            "id",
            "customer",
            "order_number",
            "status",
            "total_amount",
            "shipping_address",
            "created_at",
            "payment_method"
        ]
        read_only_fields = [
            "id",
            "customer",
            "order_number",
            "total_amount",
            "created_at",
            "payment_method",
            "shipping_address"
        ]
    def validate_status(self,value):
        allowed_transitions = {
            "PENDING": [],
            "CONFIRMED": ["SHIPPED"],
            "SHIPPED": ["DELIVERED"],
            "DELIVERED": [],
            "CANCELLED": [],
        }
        current_status = self.instance.status
        if value not in allowed_transitions.get(current_status, []):
            raise serializers.ValidationError(
            f"Cannot change status from {current_status} to {value}."
            )
        return value

from django.utils import timezone
from .models import CheckoutSession


class CheckoutSessionSerializer(serializers.ModelSerializer):
    order_id = serializers.SerializerMethodField()
    payment_status = serializers.SerializerMethodField()
    can_resume = serializers.SerializerMethodField()
    class Meta:
        model = CheckoutSession
        fields = [
            "id",
            "status",
            "total_amount",
            "shipping_address",
            "expires_at",
            "created_at",
            "order_id",
            "payment_status",
            "can_resume"
        ]
        read_only_fields = fields

    def get_order_id(self, obj):
        order = getattr(obj, "order", None)
        return order.id if order else None

    def get_payment_status(self, obj):

        payment = getattr(obj, "payment", None)
        return payment.status if payment else None

    def get_can_resume(self, obj):

        payment = getattr(obj, "payment", None)
        return (
            obj.status == CheckoutSession.Status.PENDING
            and obj.expires_at > timezone.now()
            and obj.stock_reserved
            and not obj.stock_released
            and (
                payment is None
                or payment.status in ["PENDING", "FAILED"]
            )
        )