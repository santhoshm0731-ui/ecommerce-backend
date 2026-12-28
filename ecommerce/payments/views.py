import razorpay
from django.conf import settings
from django.db import transaction
from rest_framework import status
from rest_framework.response import Response
from django.utils import timezone
from orders.models import CheckoutSession
from rest_framework.exceptions import ValidationError
import json
import logging
logger = logging.getLogger(__name__)
from .models import Payment
from .serializers import PaymentSerializer,CreatePaymentSerializer,VerifyPaymentSerializer
from rest_framework.viewsets import ReadOnlyModelViewSet
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated,AllowAny
from orders.services.order_service import finalize_online_order


class PaymentView(ReadOnlyModelViewSet):
    serializer_class = PaymentSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ['get','head','options']

    def get_queryset(self):
        user=self.request.user
        return (
            Payment.objects.filter(customer=user)
        )

class CreatePaymentView(APIView):
    permission_classes = [IsAuthenticated]
    http_method_names = ["post", "head", "options"]

    def post(self, request):

        user = request.user

        serializer = CreatePaymentSerializer(
            data=request.data,
            context={"request": request}
        )

        serializer.is_valid(raise_exception=True)

        checkout_session_id = serializer.validated_data[
            "checkout_session_id"
        ]

        with transaction.atomic():

            # Lock checkout session

            session = (
                CheckoutSession.objects
                .select_for_update()
                .filter(
                    id=checkout_session_id,
                    customer=user
                )
                .first()
            )

            if session is None:
                return Response(
                    {"message": "Checkout session not found."},
                    status=status.HTTP_404_NOT_FOUND
                )

            # Validate session status

            if session.status != CheckoutSession.Status.PENDING:
                raise ValidationError(
                    "Checkout session is not pending."
                )

            # Validate expiry

            if session.expires_at <= timezone.now():
                raise ValidationError(
                    "Checkout session has expired."
                )

            # Validate stock reservation

            if not session.stock_reserved or session.stock_released:
                raise ValidationError(
                    "Stock reservation is not available."
                )

            if session.total_amount <= 0:
                raise ValidationError(
                    "Invalid payment amount."
                )

            # Check existing payment

            payment = (
                Payment.objects
                .select_for_update()
                .filter(checkout_session=session)
                .first()
            )

            created = False

            if payment is not None:

                if payment.customer_id != user.id:
                    raise ValidationError(
                        "Invalid payment ownership."
                    )

                if payment.amount != session.total_amount:
                    raise ValidationError(
                        "Payment amount mismatch."
                    )

                if payment.status not in ["PENDING", "FAILED"]:
                    return Response(
                        {
                            "message": "Payment already processed.",
                            "payment_status": payment.status
                        },
                        status=status.HTTP_409_CONFLICT
                    )

                if not payment.razorpay_order_id:
                    raise ValidationError(
                        "Invalid Razorpay order."
                    )

            else:

                client = razorpay.Client(
                    auth=(
                        settings.RAZORPAY_KEY_ID,
                        settings.RAZORPAY_KEY_SECRET
                    )
                )

                try:
                    razorpay_order = client.order.create({
                        "amount": int(session.total_amount * 100),
                        "currency": "INR",
                        "receipt": f"checkout_{session.id}"
                    })

                except Exception:
                    return Response(
                        {
                            "message": "Unable to initiate payment."
                        },
                        status=status.HTTP_502_BAD_GATEWAY
                    )

                payment = Payment.objects.create(
                    customer=user,
                    checkout_session=session,
                    order=None,
                    razorpay_order_id=razorpay_order["id"],
                    amount=session.total_amount,
                    status="PENDING"
                )

                created = True

        return Response(
            {
                "checkout_session_id": session.id,
                "razorpay_order_id": payment.razorpay_order_id,
                "amount": int(payment.amount * 100),
                "currency": "INR",
                "key": settings.RAZORPAY_KEY_ID
            },
            status=(
                status.HTTP_201_CREATED
                if created
                else status.HTTP_200_OK
            )
        )

class RazorPayWebhookView(APIView):

    permission_classes = [AllowAny]
    authentication_classes = []
    http_method_names = ["post", "head", "options"]

    def post(self, request):
        raw_body = request.body.decode("utf-8")
        signature = request.headers.get(
            "X-Razorpay-Signature"
        )
        if not signature:
            return Response(
                {"message": "Missing signature."},
                status=status.HTTP_400_BAD_REQUEST
            )
        client = razorpay.Client(
            auth=(
                settings.RAZORPAY_KEY_ID,
                settings.RAZORPAY_KEY_SECRET
            )
        )
        try:
            client.utility.verify_webhook_signature(
                raw_body,
                signature,
                settings.RAZORPAY_WEBHOOK_SECRET
            )
        except razorpay.errors.SignatureVerificationError:
            return Response(
                {"message": "Invalid webhook signature."},
                status=status.HTTP_400_BAD_REQUEST
            )
        try:
            data = json.loads(raw_body)
        except json.JSONDecodeError:
            return Response(
                {"message": "Invalid webhook payload."},
                status=status.HTTP_400_BAD_REQUEST
            )
        event = data.get("event")
        payload = data.get("payload", {})
        payment_entity = (
            payload.get("payment", {}).get("entity", {})
        )
        refund_entity = (
            payload.get("refund", {}).get("entity", {})
        )
        if event == "payment.captured":
            razorpay_order_id = payment_entity.get("order_id")
            payment = Payment.objects.filter(
                razorpay_order_id=razorpay_order_id
            ).first()
            if payment is None:
                logger.error(
                    "Captured payment has no local record: %s",
                    razorpay_order_id
                )
                return Response(
                    {"message": "Payment reconciliation required."},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE
                )
            if payment.checkout_session_id is None:
                logger.error(
                    "Legacy payment requires reconciliation: %s",
                    payment.id
                )
                return Response(
                    {"message": "Legacy payment requires reconciliation."},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE
                )
            result = finalize_online_order(
                razorpay_payment=payment_entity
            )
            return Response(
                {
                    "message": "Captured payment processed.",
                    **result
                },
                status=status.HTTP_200_OK
            )

        elif event == "payment.failed":
            razorpay_order_id = payment_entity.get("order_id")
            with transaction.atomic():
                payment_reference = Payment.objects.filter(
                    razorpay_order_id=razorpay_order_id
                ).first()
                if payment_reference is None:
                    return Response(
                        {"message": "Payment not found."},
                        status=status.HTTP_200_OK
                    )
                if payment_reference.checkout_session_id:
                    CheckoutSession.objects.select_for_update().get(
                        id=payment_reference.checkout_session_id
                    )
                payment = Payment.objects.select_for_update().get(
                    id=payment_reference.id
                )
                if payment.status == "PENDING":
                    payment.status = "FAILED"
                    payment.save(
                        update_fields=["status"]
                    )
            return Response(
                {"message": "Failed payment event processed."},
                status=status.HTTP_200_OK
            )
        elif event == "refund.processed":
            razorpay_payment_id = refund_entity.get("payment_id")
            if not razorpay_payment_id:
                return Response(
                    {"message": "Invalid refund payload."},
                    status=status.HTTP_400_BAD_REQUEST
                )
            with transaction.atomic():
                payment = Payment.objects.select_for_update().filter(
                        razorpay_payment_id=razorpay_payment_id
                    ).first()

                if payment is None:
                    logger.error(
                        "Refund payment not found: %s",
                        razorpay_payment_id
                    )
                    return Response(
                        {"message": "Refund reconciliation required."},
                        status=status.HTTP_503_SERVICE_UNAVAILABLE
                    )
                if payment.status == "REFUNDED":
                    return Response(
                        {"message": "Refund already processed."},
                        status=status.HTTP_200_OK
                    )
                if payment.status != "REFUND_INITIATED":
                    logger.warning(
                        "Unexpected refund for payment: %s",
                        payment.id
                    )
                    return Response(
                        {"message": "Refund reconciliation required."},
                        status=status.HTTP_503_SERVICE_UNAVAILABLE
                    )
                if (
                    refund_entity.get("status") != "processed"
                    or refund_entity.get("amount")
                    != int(payment.amount * 100)
                ):
                    return Response(
                        {"message": "Refund details require reconciliation."},
                        status=status.HTTP_503_SERVICE_UNAVAILABLE
                    )
                payment.status = "REFUNDED"
                payment.save(
                    update_fields=["status"]
                )
            return Response(
                {"message": "Refund processed successfully."},
                status=status.HTTP_200_OK
            )
        return Response(
            {"message": "Event ignored."},
            status=status.HTTP_200_OK
        )

class VerifyPaymentView(APIView):
    permission_classes = [IsAuthenticated]
    http_method_names = ["post", "head", "options"]

    def post(self, request):
        user = request.user
        serializer = VerifyPaymentSerializer(
            data=request.data,
            context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        razorpay_order_id = serializer.validated_data[
            "razorpay_order_id"
        ]
        razorpay_payment_id = serializer.validated_data[
            "razorpay_payment_id"
        ]
        razorpay_signature = serializer.validated_data[
            "razorpay_signature"
        ]
        payment = Payment.objects.filter(
            customer=user,
            razorpay_order_id=razorpay_order_id
        ).first()
        if payment is None:
            return Response(
                {"message": "Payment not found."},
                status=status.HTTP_404_NOT_FOUND
            )
        if payment.checkout_session_id is None:
            return Response(
                {"message": "Legacy payment requires reconciliation."},
                status=status.HTTP_409_CONFLICT
            )
        client = razorpay.Client(
            auth=(
                settings.RAZORPAY_KEY_ID,
                settings.RAZORPAY_KEY_SECRET
            )
        )
        try:
            client.utility.verify_payment_signature({
                "razorpay_order_id": payment.razorpay_order_id,
                "razorpay_payment_id": razorpay_payment_id,
                "razorpay_signature": razorpay_signature
            })
        except razorpay.errors.SignatureVerificationError:
            return Response(
                {"message": "Invalid payment signature."},
                status=status.HTTP_400_BAD_REQUEST
            )
        try:
            razorpay_payment = client.payment.fetch(
                razorpay_payment_id
            )
        except Exception:
            return Response(
                {
                    "message": "Unable to verify payment with Razorpay."
                },
                status=status.HTTP_502_BAD_GATEWAY
            )
        if (
            razorpay_payment.get("id") != razorpay_payment_id
            or razorpay_payment.get("order_id")
            != payment.razorpay_order_id
            or razorpay_payment.get("amount")
            != int(payment.amount * 100)
            or razorpay_payment.get("currency") != "INR"
        ):
            return Response(
                {"message": "Payment details mismatch."},
                status=status.HTTP_400_BAD_REQUEST
            )
        if razorpay_payment.get("status") != "captured":
            return Response(
                {
                    "message": "Payment capture not confirmed.",
                    "checkout_session_id": payment.checkout_session_id,
                    "payment_status": payment.status,
                    "order_id": None
                },
                status=status.HTTP_409_CONFLICT
            )
        result = finalize_online_order(
            razorpay_payment=razorpay_payment,
            razorpay_signature=razorpay_signature
        )
        if result.get("refund_required"):
            return Response(
                {
                    "message": "Payment received. Refund reconciliation required.",
                    **result
                },
                status=status.HTTP_200_OK
            )
        if (
            result.get("order_id")
            and result.get("order_status") == "CONFIRMED"
            and result.get("payment_status") == "SUCCESS"
        ):
            return Response(
                {
                    "message": "Payment successful. Order confirmed.",
                    **result
                },
                status=status.HTTP_200_OK
            )
        return Response(
            {
                "message": "Payment already processed. Check current status.",
                **result
            },
            status=status.HTTP_200_OK
        )
