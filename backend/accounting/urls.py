from django.urls import path, include
from rest_framework.routers import DefaultRouter
from . import views

router = DefaultRouter()
router.register('businesses', views.BusinessViewSet)
router.register('groups', views.AccountGroupViewSet)
router.register('accounts', views.AccountViewSet)
router.register('parties', views.PartyViewSet)
router.register('vouchers', views.VoucherViewSet)
router.register('cost-centres', views.CostCentreViewSet)
router.register('report-lines', views.ReportLineViewSet)
router.register('report-line-assignments', views.ReportLineAssignmentViewSet)

urlpatterns = [
    path('', include(router.urls)),
    path('reports/party/<int:party_id>/', views.party_statement),
    path('reports/account/<int:account_id>/', views.account_statement),
    path('reports/trial-balance/', views.trial_balance_view),
    path('reports/pnl/', views.profit_and_loss_view),
    path('reports/cash-book/', views.cash_book_view),
    path('reports/balance-sheet/', views.balance_sheet_view),
    path('reports/outstanding/', views.outstanding_view),
    path('reports/ageing/', views.ageing_view),
    path('reports/cost-centres/', views.cost_centre_view),
    path('book-lock/', views.book_lock),
]
