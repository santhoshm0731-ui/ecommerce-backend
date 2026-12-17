import django_filters
from .models import Product
from django.db.models import Exists, OuterRef
from django.utils import timezone
from datetime import timedelta
from .models import ProductVariant

class ProductFilter(django_filters.FilterSet):
    category = django_filters.NumberFilter(
        field_name="subcategory__category_id"
    )
    subcategory = django_filters.NumberFilter(
        field_name="subcategory_id"
    )
    subcategory_name = django_filters.CharFilter(
        field_name="subcategory__name",
        lookup_expr="iexact"
    )
    min_price = django_filters.NumberFilter(method="variant_filter")
    max_price = django_filters.NumberFilter(method="variant_filter")
    size = django_filters.CharFilter(method="variant_filter")
    color = django_filters.CharFilter(method="variant_filter")
    in_stock = django_filters.BooleanFilter(method="variant_filter")

    new_arrivals = django_filters.BooleanFilter(
        method="filter_new_arrivals"
    )

    def variant_filter(self, queryset, name, value):
        return queryset

    def filter_queryset(self, queryset):
        queryset = super().filter_queryset(queryset)
        data = self.form.cleaned_data

        variants = ProductVariant.objects.filter(
            product_id=OuterRef("pk"),
            is_active=True
        )

        if data.get("min_price") is not None:
            variants = variants.filter(price__gte=data["min_price"])

        if data.get("max_price") is not None:
            variants = variants.filter(price__lte=data["max_price"])

        if data.get("size"):
            variants = variants.filter(size__iexact=data["size"])

        if data.get("color"):
            variants = variants.filter(color__iexact=data["color"])

        if data.get("in_stock"):
            variants = variants.filter(stock__gt=0)

        has_variant_filter = (
                data.get("min_price") is not None
                or data.get("max_price") is not None
                or data.get("size")
                or data.get("color")
                or data.get("in_stock")
        )

        if has_variant_filter:
            queryset = queryset.filter(Exists(variants))

        return queryset

    def filter_new_arrivals(self, queryset, name, value):
        if value:
            return queryset.filter(
                created_at__gte=timezone.now() - timedelta(days=30)
            )

        return queryset

    class Meta:
        model = Product
        fields = ["category", "subcategory", "subcategory_name"]