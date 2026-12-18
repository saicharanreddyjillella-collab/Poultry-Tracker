from django.urls import path, include
from rest_framework.routers import DefaultRouter
from . import asset_views, views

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
    path('fixed-assets/', asset_views.fixed_assets),
    path('fixed-assets/options/', asset_views.options),
    path('fixed-assets/<int:asset_id>/', asset_views.fixed_asset),
    path('fixed-assets/<int:asset_id>/sell-preview/', asset_views.sell_preview),
    path('fixed-assets/<int:asset_id>/sell/', asset_views.sell),
    path('fixed-assets/<int:asset_id>/undo-sale/', asset_views.undo_sale),
    path('depreciation/preview/', asset_views.depreciation_preview),
    path('depreciation/run/', asset_views.depreciation_run),
    path('depreciation/runs/', asset_views.depreciation_runs),
    path('depreciation/runs/<int:run_id>/undo/', asset_views.depreciation_undo),
    path('contra/', views.contra_view),
    path('cash-bank-ledgers/', views.cash_bank_ledgers),
    path('book-lock/', views.book_lock),
]
