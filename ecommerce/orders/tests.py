from unittest.mock import patch

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from payments.models import Payment
from .models import Order


class RefundStatusTests(APITestCase):
    def setUp(self):
        user = get_user_model().objects.create(email="a@example.org", phone="1111111111")
        self.client.force_authenticate(user)
        self.order = Order.objects.create(
            customer=user, status="CANCELLED", payment_method="ONLINE",
            order_number="test01", total_amount=1560,
        )
        self.payment = Payment.objects.create(
            customer=user, order=self.order, amount=1560, status="REFUND_INITIATED",
            razorpay_payment_id="pay_test", razorpay_order_id="order_test",
        )
        self.url = f"/api/auth/orders/{self.order.pk}/check-refund/"
        gateway = patch("orders.views.razorpay.Client")
        self.api = gateway.start().return_value.payment
        self.addCleanup(gateway.stop)
        self.refund = dict(payment_id="pay_test", amount=156000, currency="INR",
                           status="processed", id="rfnd_test")
        self.api.fetch_multiple_refund.return_value = {"items": [self.refund]}

    def test_processed_refund_is_saved_once(self):
        for _ in range(2):
            result = self.client.post(self.url)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.data["payment_status"], "REFUNDED")
        self.api.fetch_multiple_refund.assert_called_once_with(
            "pay_test", {"count": 100}, timeout=10
        )
        self.api.refund.assert_not_called()
        details = self.client.get(f"/api/auth/orders/{self.order.pk}/")
        self.assertEqual(details.data["status"], "CANCELLED")
        self.assertEqual(details.data["payment_status"], "REFUNDED")

    def test_no_full_processed_match(self):
        for change in ({"status": "pending"}, {"status": "failed"}, {"amount": 1},
                       {"payment_id": "pay_other"}, {"currency": "USD"}):
            with self.subTest(change=change):
                self.api.fetch_multiple_refund.return_value = {"items": [self.refund | change]}
                result = self.client.post(self.url)
                self.assertEqual(result.data["payment_status"], "REFUND_INITIATED")
                self.payment.refresh_from_db()
                self.assertEqual(self.payment.status, "REFUND_INITIATED")

    def test_unavailable_gateway(self):
        self.api.fetch_multiple_refund.side_effect = TimeoutError
        with self.assertLogs("orders.views", level="ERROR"):
            self.assertEqual(self.client.post(self.url).status_code, 502)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, "REFUND_INITIATED")

    def test_other_customer(self):
        other = get_user_model().objects.create(email="b@example.org", phone="2222222222")
        self.client.force_authenticate(other)
        self.assertEqual(self.client.post(self.url).status_code, 404)
        self.api.fetch_multiple_refund.assert_not_called()

    def test_uncancelled_order(self):
        self.order.status = "CONFIRMED"
        self.order.save()
        self.assertEqual(self.client.post(self.url).status_code, 409)
        self.api.fetch_multiple_refund.assert_not_called()
