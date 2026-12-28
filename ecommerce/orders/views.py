from decimal import Decimal
import uuid
from django.conf import settings
from rest_framework import status
from rest_framework.response import Response
from rest_framework.status import HTTP_201_CREATED,HTTP_400_BAD_REQUEST,HTTP_200_OK
from .services.checkout_service import create_checkout_session
from payments.models import Payment
from products.models import ProductVariant
from .models import Order,OrderItem,CheckoutSession
from .serializers import OrderSerializer,OrderItemSerializer,CheckoutSerializer,OrderCancelSerializer,AdminOrderSerializer
from rest_framework.viewsets import ModelViewSet, ReadOnlyModelViewSet
from rest_framework.permissions import IsAuthenticated,IsAdminUser
from cart.models import Cart,CartItem
from rest_framework.exceptions import ValidationError
from rest_framework.views import APIView
from django.db import transaction
import razorpay
import logging
logger = logging.getLogger(__name__)
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from .services.expiry_service import reconcile_checkout_session
from .models import CheckoutSession
from .serializers import CheckoutSessionSerializer

class OrderView(viewsets.ReadOnlyModelViewSet):

    permission_classes = [IsAuthenticated]

    serializer_class = OrderSerializer

    def get_queryset(self):

        return (
            Order.objects
            .filter(customer=self.request.user)
            .select_related("payment")
            .prefetch_related(
                "items__product_variant__product"
            )
            .order_by("-created_at")
        )

    @action(detail=True, methods=["post"], url_path="check-refund")
    def check_refund(self, request, pk=None):
        order = self.get_object()
        payment = getattr(order, "payment", None)
        if (
            order.status != "CANCELLED"
            or order.payment_method != "ONLINE"
            or not payment
            or payment.customer_id != request.user.pk
            or payment.amount != order.total_amount
            or payment.amount <= 0
            or not payment.razorpay_payment_id
            or payment.status not in ("REFUND_INITIATED", "REFUNDED")
        ):
            return Response(
                {"message": "No refund is available to check for this order."},
                status=status.HTTP_409_CONFLICT,
            )
        if payment.status == "REFUNDED":
            return Response({"payment_status": payment.status})

        # Query existing refunds only. Never issue a refund during a status check.
        client = razorpay.Client(
            auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET)
        )
        try:
            result = client.payment.fetch_multiple_refund(
                payment.razorpay_payment_id, {"count": 100}, timeout=10
            )
            refunds = result["items"]
            if not isinstance(refunds, list):
                raise ValueError("Invalid refund list")
        except Exception:
            logger.exception("Refund lookup failed for order %s", order.pk)
            return Response(
                {"message": "Unable to verify the refund with Razorpay. Please try again."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        # Order cancellation requests a single full INR refund.
        matching = [
            refund for refund in refunds
            if isinstance(refund, dict)
            and refund.get("payment_id") == payment.razorpay_payment_id
            and refund.get("currency") == "INR"
            and refund.get("amount") == int(payment.amount * 100)
        ]
        if any(refund.get("status") == "processed" for refund in matching):
            # A webhook may have already updated the payment during the lookup.
            Payment.objects.filter(
                pk=payment.pk,
                order=order,
                customer=request.user,
                amount=payment.amount,
                razorpay_payment_id=payment.razorpay_payment_id,
                status="REFUND_INITIATED",
            ).update(status="REFUNDED")

        payment.refresh_from_db(fields=["status"])
        data = {"payment_status": payment.status}
        if payment.status == "REFUND_INITIATED":
            if matching and all(refund.get("status") == "failed" for refund in matching):
                data["message"] = "Razorpay reported a failed refund. Please contact support."
            else:
                data["message"] = "Razorpay has not confirmed a full refund yet. Check again later."
        return Response(data)

class OrderItemView(ReadOnlyModelViewSet):
    serializer_class = OrderItemSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get","head", "options"]

    def get_queryset(self):
        user=self.request.user
        return (
            OrderItem.objects.filter(order__customer=user)
        ).select_related("order", "product_variant")

class CheckoutView(APIView):
    permission_classes = [IsAuthenticated]
    http_method_names = ["post", "head", "options"]

    def post(self, request):

        user = request.user

        checkout_serializer = CheckoutSerializer(
            data=request.data,
            context={"request": request}
        )

        checkout_serializer.is_valid(raise_exception=True)

        address_id = checkout_serializer.validated_data["address_id"]

        payment_method = checkout_serializer.validated_data[
            "payment_method"
        ]

        if payment_method not in ["COD", "ONLINE"]:
            raise ValidationError("Invalid payment method.")

        # Validate address

        address = user.addresses.filter(
            id=address_id
        ).first()

        if address is None:
            raise ValidationError("Address not found.")

        shipping_address = (
            f"{address.home_no}, {address.building_name}, "
            f"{address.street}, {address.nearby_landmark}, "
            f"{address.city}, {address.state}, "
            f"{address.country} - {address.zip_code}"
        )

        # ONLINE CHECKOUT

        if payment_method == "ONLINE":

            session = create_checkout_session(
                customer=user,
                shipping_address=shipping_address
            )

            return Response(
                {
                    "message": "Checkout session created successfully.",
                    "checkout_session_id": session.id,
                    "payment_method": "ONLINE",
                    "total_amount": str(session.total_amount),
                    "expires_at": session.expires_at,
                    "status": session.status
                },
                status=HTTP_201_CREATED
            )

        # COD CHECKOUT

        with transaction.atomic():

            cart = Cart.objects.select_for_update().filter(
                customer=user
            ).first()

            if cart is None:
                raise ValidationError("Cart not found.")

            # Prevent checkout while online session is pending

            if CheckoutSession.objects.filter(
                customer=user,
                status=CheckoutSession.Status.PENDING
            ).exists():

                raise ValidationError(
                    "Resolve your pending online checkout "
                    "before placing another order."
                )

            cart_items = list(
                CartItem.objects.filter(cart=cart)
                .order_by("variant_id")
            )

            if not cart_items:
                raise ValidationError("Cart is empty.")

            variant_ids = [
                item.variant_id
                for item in cart_items
            ]

            variants = (
                ProductVariant.objects
                .select_for_update()
                .filter(id__in=variant_ids)
                .order_by("id")
            )

            locked_variants = {
                variant.id: variant
                for variant in variants
            }

            total_amount = Decimal("0.00")

            # Validate stock and calculate total

            for item in cart_items:

                variant = locked_variants[item.variant_id]

                if item.quantity <= 0:
                    raise ValidationError(
                        "Quantity must be greater than 0."
                    )

                if not variant.is_active:
                    raise ValidationError(
                        "The selected product variant is not active."
                    )

                if not variant.product.is_active:
                    raise ValidationError(
                        "The selected product is not active."
                    )

                if item.quantity > variant.stock:
                    raise ValidationError(
                        "Requested quantity exceeds available stock."
                    )
                subtotal = variant.price * item.quantity
                total_amount += subtotal
            order_number = uuid.uuid4().hex[:12].upper()
            order = Order.objects.create(
                customer=user,
                order_number=order_number,
                total_amount=total_amount,
                shipping_address=shipping_address,
                payment_method="COD",
                status="CONFIRMED"
            )
            for item in cart_items:
                variant = locked_variants[item.variant_id]
                quantity = item.quantity
                unit_price = variant.price
                subtotal = unit_price * quantity
                OrderItem.objects.create(
                    order=order,
                    product_variant=variant,
                    quantity=quantity,
                    unit_price=unit_price,
                    subtotal=subtotal
                )
                variant.stock -= quantity
                variant.save(update_fields=["stock"])
            CartItem.objects.filter(cart=cart).delete()

        return Response(
            {
                "message": "Order created successfully.",
                "order_id": order.id,
                "order_number": order.order_number,
                "total_amount": order.total_amount
            },
            status=HTTP_201_CREATED
        )

class OrderCancelView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        refund_id = None
        refund_amount = None
        user = request.user
        serializer = OrderCancelSerializer(
            data=request.data,
            context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        order_id = serializer.validated_data["order_id"]
        with transaction.atomic():
            order = (
                Order.objects
                .select_for_update()
                .filter(customer=user, id=order_id)
                .first()
            )
            if not order or order.status != "CONFIRMED":
                return Response(
                    {
                        "message": "Sorry, you are not allowed "
                                   "to cancel this order now."
                    },
                    status=HTTP_400_BAD_REQUEST
                )
            if order.payment_method == "ONLINE":
                payment = (
                    Payment.objects
                    .select_for_update()
                    .filter(
                        order=order,
                        customer=user,
                        status="SUCCESS"
                    )
                    .first()
                )
                if payment is None or not payment.razorpay_payment_id:
                    return Response(
                        {
                            "message": "Payment reconciliation required."
                        },
                        status=status.HTTP_409_CONFLICT
                    )
                if payment.amount != order.total_amount:
                    return Response(
                        {
                            "message": "Payment amount mismatch."
                        },
                        status=status.HTTP_409_CONFLICT
                    )
                refund_id = payment.razorpay_payment_id
                refund_amount = int(payment.amount * 100)
                if refund_amount <= 0:
                    raise ValidationError(
                        "Invalid refund amount."
                    )
                payment.status = "REFUND_INITIATED"
                payment.save(
                    update_fields=["status"]
                )
            order_items = list(
                OrderItem.objects.filter(order=order)
                .order_by("product_variant_id")
            )
            variant_ids = [
                item.product_variant_id
                for item in order_items
            ]
            inventory = {
                variant.id: variant
                for variant in ProductVariant.objects
                .select_for_update()
                .filter(id__in=variant_ids)
                .order_by("id")
            }
            for item in order_items:
                variant = inventory[item.product_variant_id]
                variant.stock += item.quantity
            ProductVariant.objects.bulk_update(
                list(inventory.values()),
                ["stock"]
            )
            order.status = "CANCELLED"
            order.save(
                update_fields=["status"]
            )
        if refund_id:
            client = razorpay.Client(
                auth=(
                    settings.RAZORPAY_KEY_ID,
                    settings.RAZORPAY_KEY_SECRET
                )
            )
            try:
                client.payment.refund(
                    refund_id,
                    {"amount": refund_amount}
                )
            except Exception:
                logger.exception(
                    "Refund requires reconciliation for order %s",
                    order_id
                )
                return Response(
                    {
                        "message": "Order cancelled, but refund "
                                   "requires reconciliation.",
                        "order_status": "CANCELLED",
                        "refund_reconciliation_required": True
                    },
                    status=HTTP_200_OK
                )
            return Response(
                {
                    "message": "Order cancelled and refund "
                               "request submitted successfully.",
                    "order_status": "CANCELLED",
                    "refund_requested": True
                },
                status=HTTP_200_OK
            )
        return Response(
            {
                "message": "Order cancelled successfully.",
                "order_status": "CANCELLED"
            },
            status=HTTP_200_OK
        )


class AdminOrderView(ModelViewSet):
    serializer_class = AdminOrderSerializer
    permission_classes = [IsAdminUser]
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        return (
            Order.objects.select_related("customer")
            .prefetch_related("items", "items__product_variant")
            .order_by("-created_at")
        )

class CheckoutSessionView(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet
):
    permission_classes = [IsAuthenticated]
    serializer_class = CheckoutSessionSerializer
    http_method_names = ["get", "post", "head", "options"]

    @action(detail=True, methods=["post"])
    def reconcile(self, request, pk=None):
        session = self.get_object()
        outcome = reconcile_checkout_session(session.pk)
        session.refresh_from_db()
        data = self.get_serializer(session).data
        if session.status == CheckoutSession.Status.PENDING and outcome != "UNPAID":
            data["can_resume"] = False
            data["verification_pending"] = True
        return Response(data)

    def get_queryset(self):
        queryset = (
            CheckoutSession.objects
            .filter(customer=self.request.user)
            .select_related("order", "payment")
            .order_by("-created_at")
        )
        if self.action == "list":
            queryset = queryset.filter(
                status=CheckoutSession.Status.PENDING
            )
        return queryset

