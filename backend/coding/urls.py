from .views import CodingViewSet, CodeViewSet, CreateReadCodingStructureView
from rest_framework.routers import DefaultRouter        
from djang.urls import path

urlpatterns = [path('codings/<int:coding_id>/structure',CreateReadCodingStructureView.as_view(),name='coding-structure')]

router = DefaultRouter()

router.register(r"codings", CodingViewSet, basename="codings")
router.register(r"codes", CodeViewSet, basename="codes")