from django.urls import path

from api import views

urlpatterns = [
    path("health", views.HealthView.as_view()),
    path("geocode", views.GeocodeView.as_view()),
    path("plans", views.PlanView.as_view()),
    path("plans/<str:snapshot_id>/heatmap", views.HeatmapView.as_view()),
]
