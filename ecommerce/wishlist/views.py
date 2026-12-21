from rest_framework.exceptions import ValidationError
from rest_framework.viewsets import ModelViewSet
from rest_framework.permissions import IsAuthenticated
from .models import Wishlist
from .serializers import WishlistSerializer

class WishlistView(ModelViewSet):
    serializer_class = WishlistSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Wishlist.objects.filter(
            customer=self.request.user
        ).select_related(
            "product"
        ).prefetch_related(
            "product__variants",
            "product__images"
        )

    def perform_create(self, serializer):
        product = serializer.validated_data["product"]

        if Wishlist.objects.filter(
            customer=self.request.user,
            product=product
        ).exists():
            raise ValidationError({
                "product": "This product is already in your wishlist."
            })
        if not product.is_active:
            raise ValidationError(
                {
                    "product": "This product is currently unavailable."
                }
            )
        serializer.save(customer=self.request.user)


