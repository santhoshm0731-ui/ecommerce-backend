from django.test import TestCase

from products.models import Category, Product, ProductVariant, SubCategory
from products.serializers import ProductVariantSerializer


class ProductVariantSerializerTests(TestCase):
    def setUp(self):
        category = Category.objects.create(
            name="Clothing",
            description="Clothing products",
        )
        subcategory = SubCategory.objects.create(
            category=category,
            name="Tops",
            description="Clothing tops",
        )
        self.product = Product.objects.create(
            subcategory=subcategory,
            name="Kurta",
            description="Cotton kurta",
        )

    def test_variant_can_be_created_without_manual_sku(self):
        serializer = ProductVariantSerializer(data={
            "product": self.product.id,
            "size": "M",
            "color": "Sky Blue",
            "price": "1299.00",
            "stock": 5,
            "is_active": True,
        })

        self.assertTrue(serializer.is_valid(), serializer.errors)
        variant = serializer.save()

        self.assertTrue(variant.sku)
        self.assertEqual(variant.sku, variant.generate_sku())
        self.assertEqual(ProductVariant.objects.count(), 1)
