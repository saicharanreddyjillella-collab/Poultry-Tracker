from django.urls import path, include
from rest_framework.routers import DefaultRouter
from . import views

router = DefaultRouter()
router.register('farms', views.FarmViewSet)
router.register('sheds', views.ShedViewSet)
router.register('shed-transfers', views.ShedTransferViewSet)
router.register('flocks', views.FlockViewSet)
router.register('daily-entries', views.DailyEntryViewSet)
router.register('egg-grades', views.EggGradeViewSet)
router.register('overhead-rules', views.OverheadRuleViewSet)

urlpatterns = [
    path('', include(router.urls)),
    path('flocks/<int:flock_id>/costs/', views.flock_costs),
    path('flocks/<int:flock_id>/summary/', views.flock_summary),
    path('dashboard/', views.dashboard),
    path('flocks/<int:flock_id>/production/', views.flock_production),
    path('flocks/<int:flock_id>/report/', views.flock_report_view),
    path('flocks/<int:flock_id>/report/entries/', views.flock_report_entries),
    path('report/farm/', views.farm_report_view),
    path('report/farm/entries/', views.farm_report_entries),
    path('flocks/<int:flock_id>/close/', views.close_flock_view),
    path('flocks/<int:flock_id>/reopen/', views.reopen_flock_view),
    path('overhead/heads/', views.overhead_heads),
    path('overhead/preview/', views.overhead_preview),
    path('overhead/run/', views.overhead_run),
    path('overhead/runs/', views.overhead_runs),
    path('bird-sales/', views.bird_sales),
    path('feed-stock/', views.feed_stock),
    path('purchases/', views.purchases),
    path('feed-batches/', views.feed_batches),
    path('feed-to-flock/', views.feed_to_flock),
    path('applications/', views.applications),
    path('egg-sales/', views.egg_sales),
    path('collections/', views.collections),
    path('payments/', views.payments),
    path('expenses/', views.expenses),
    path('opening/party/', views.opening_party),
    path('opening/cash/', views.opening_cash),
    path('reverse/<str:kind>/<int:pk>/', views.reverse_entry),
]
