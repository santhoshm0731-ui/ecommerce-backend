from products.serializers import ProductVariantSerializer, ProductSerializer
from .models import Order, OrderItem
from rest_framework import serializers

class OrderItemSerializer(serializers.ModelSerializer):

    variant_details = ProductVariantSerializer(
        source="product_variant",
        read_only=True
    )

    product_details = ProductSerializer(
        source="product_variant.product",
        read_only=True
    )

    class Meta:
        model = OrderItem

        fields = [
            "id",
            "order",
            "product_variant",
            "variant_details",
            "product_details",
            "quantity",
            "unit_price",
            "subtotal",
        ]

        read_only_fields = fields

class OrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(
        many=True,
        read_only=True
    )

    payment_status = serializers.SerializerMethodField()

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
            "payment_method",
            "payment_status",
            "items",
        ]

        read_only_fields = fields

    def get_payment_status(self, obj):

        if obj.payment_method == "COD":
            return None

        payment = getattr(obj, "payment", None)

        return payment.status if payment else None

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