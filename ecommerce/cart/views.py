from rest_framework.viewsets import ModelViewSet
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import ValidationError
from django.db import transaction
from .models import Cart, CartItem
from .serializers import CartSerializer, CartItemSerializer


class CartView(ModelViewSet):
    serializer_class = CartSerializer
    permission_classes = [IsAuthenticated]

    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        return Cart.objects.filter(
            customer=self.request.user
        )

    def perform_create(self, serializer):
        user = self.request.user

        if Cart.objects.filter(customer=user).exists():
            raise ValidationError("Cart already exists.")


        serializer.save(customer=user)


class CartItemView(ModelViewSet):
    serializer_class = CartItemSerializer
    permission_classes = [IsAuthenticated]

    http_method_names = [
        "get",
        "post",
        "patch",
        "delete",
        "head",
        "options",
    ]

    def get_queryset(self):
        return CartItem.objects.filter(
            cart__customer=self.request.user
        ).select_related(
            "variant",
            "variant__product",
            "cart"
        ).prefetch_related(
            "variant__product__images",
            "variant__product__variants"
        )

    def get_locked_cart(self):
        user = self.request.user

        cart = Cart.objects.select_for_update().filter(
            customer=user
        ).first()

        if cart is None:
            raise ValidationError(
                "Please create your cart before modifying cart items."
            )

        return cart

    def create(self, request, *args, **kwargs):
        with transaction.atomic():
            self.locked_cart = self.get_locked_cart()

            return super().create(
                request, *args, **kwargs
            )

    def update(self, request, *args, **kwargs):
        with transaction.atomic():
            self.locked_cart = self.get_locked_cart()

            return super().update(
                request, *args, **kwargs
            )

    def destroy(self, request, *args, **kwargs):
        with transaction.atomic():
            self.locked_cart = self.get_locked_cart()

            return super().destroy(
                request, *args, **kwargs
            )

    def perform_create(self, serializer):
        cart = self.locked_cart

        variant = serializer.validated_data["variant"]
        requested_quantity = serializer.validated_data["quantity"]

        cart_item = CartItem.objects.filter(
            cart=cart,
            variant=variant
        ).first()

        if cart_item:
            new_quantity = cart_item.quantity + requested_quantity

            if new_quantity > variant.stock:
                raise ValidationError({
                    "quantity": "Requested quantity exceeds available stock."
                })

            cart_item.quantity = new_quantity

            cart_item.save(
                update_fields=["quantity", "updated_at"]
            )

            serializer.instance = cart_item

        else:
            if requested_quantity > variant.stock:
                raise ValidationError({
                    "quantity": "Requested quantity exceeds available stock."
                })

            serializer.save(cart=cart)