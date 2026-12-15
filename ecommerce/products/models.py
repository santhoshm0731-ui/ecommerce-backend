from django.db import models
from django.utils import timezone


class Category(models.Model):
    name = models.CharField(max_length=100, blank=False)
    description = models.TextField(max_length=200)
    is_active = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name


class SubCategory(models.Model):
    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE,
        related_name="subcategories"
    )
    name = models.CharField(max_length=100, blank=False)
    description = models.TextField(max_length=200)
    is_active = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name


class Product(models.Model):
    subcategory = models.ForeignKey(
        SubCategory,
        on_delete=models.CASCADE,
        related_name="products"
    )
    name = models.CharField(max_length=100, blank=False)
    description = models.TextField(max_length=200)
    is_active = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name


class ProductImage(models.Model):
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="images"
    )
    image = models.ImageField(blank=False)
    alt_text = models.CharField(max_length=100)
    is_primary = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return self.alt_text


class ProductVariant(models.Model):
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="variants"
    )
    size = models.CharField(max_length=20, blank=False)
    color = models.CharField(max_length=20, blank=False)
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        blank=False
    )
    stock = models.PositiveIntegerField(blank=False)
    sku = models.CharField(max_length=50,
        unique=True,
        editable=False)
    is_active = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["product", "size", "color"],
                name="unique_product_variant"
            )
        ]

    def generate_sku(self):
        product_name = self.product.name.strip()[:3]
        product_id = self.product_id
        color = self.color.strip()[:2]
        size = self.size.strip()

        return f"{product_name}{product_id}{color}{size}".upper()

    def save(self, *args, **kwargs):
        if not self.sku:
            self.sku = self.generate_sku()

        super().save(*args, **kwargs)

    def __str__(self):
        return self.sku