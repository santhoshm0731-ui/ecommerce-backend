import django_filters
from .models import Product


class ProductFilter(django_filters.FilterSet):

    category = django_filters.NumberFilter(
        field_name="subcategory__category_id"
    )

    subcategory = django_filters.NumberFilter(
        field_name="subcategory_id"
    )

    class Meta:
        model = Product
        fields = ["category", "subcategory"]