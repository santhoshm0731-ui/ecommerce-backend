from django.contrib import admin
from .models import Category, Product, ProductVariant, ProductImage,SubCategory


class ProductVariantInline(admin.TabularInline):
    model = ProductVariant
    extra = 1


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 1
    fields = ("image", "alt_text", "is_primary")

class SubCategoryInline(admin.TabularInline):
    model = SubCategory
    extra = 1


@admin.register(ProductImage)
class ProductImageAdmin(admin.ModelAdmin):
    list_display = ("id", "product", "alt_text", "is_primary", "created_at")
    list_filter = ("is_primary", "created_at")
    search_fields = ("alt_text", "product__name")


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("id", "name")
    search_fields = ("name",)

@admin.register(SubCategory)
class SubCategoryAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "category", "is_active", "created_at")
    list_filter = ("is_active", "category")
    search_fields = ("name", "category__name")


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("name",)
    inlines = [ProductVariantInline, ProductImageInline]


@admin.register(ProductVariant)
class ProductVariantAdmin(admin.ModelAdmin):
    list_display = ("id", "product", "sku", "size", "color", "price", "stock", "is_active")
    list_filter = ("is_active", "size", "color")
    search_fields = ("sku", "product__name")
