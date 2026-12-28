from . models import Payment
from rest_framework import serializers


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model=Payment
        fields=[
            'id','customer','order','razorpay_order_id','razorpay_payment_id',
            'razorpay_signature','amount','status','created_at'
        ]

        read_only_fields=[
            'customer','razorpay_order_id','razorpay_payment_id','razorpay_signature',
            'amount','status','created_at'
        ]

class CreatePaymentSerializer(serializers.Serializer):

    checkout_session_id = serializers.IntegerField(
        min_value=1
    )

class VerifyPaymentSerializer(serializers.Serializer):
    razorpay_order_id=serializers.CharField(required=True,max_length=100)
    razorpay_payment_id=serializers.CharField(required=True,max_length=100)
    razorpay_signature=serializers.CharField(required=True,max_length=100)




