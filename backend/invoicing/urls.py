from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register('invoices', views.InvoiceViewSet)

urlpatterns = [
    path('reports/gst-purchases/', views.gst_purchases_view),
    path('reports/gstr1/', views.gstr1_view),
    path('reports/gstr3b/', views.gstr3b_view),
    path('', include(router.urls)),
]
