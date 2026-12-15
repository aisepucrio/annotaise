from .models import CodingSession, CodingMembership, CodingItem, CodingRound, Code, Coding, CodingProgress
from .serializers import CodingSessionSerializer, CodingMembershipSerializer, CodingItemSerializer, CodingRoundSerializer, CodeSerializer, CodingSerializer, CodingProgressSerializer
from user.permissions import IsAdminAccount

from rest_framework import viewsets, Response

from annotaise.pagination import StandardCursorPagination, paginated_response

#esqueleto do views 

class CodingSessionViewSet(viewsets.ModelViewSet):
    http_method_names = ["get", "patch", "delete"]
    serializer_class = CodingSessionSerializer
    permission_classes = [IsAdminAccount]

    def get_queryset(self):
        qs = CodingSession.objects.visible_to(self.request.user)
        return qs.in_project(self.request.query_params.get("project"))

    def get_permissions(self):

        perm = [IsAdminAccount()] #caso alguma parmissão esteja em permissions.py e for pertinente colocá-la aqui, há condição
        return perm


    def perform_create(self, serializer):
        serializer.instance = create_session(user=self.request.user, **serializer.validated_data)

    @action(methods=["get"], detail=True, url_path="members")
    def members(self, request, pk=None): ...

    @action(methods=["delete"], detail=True, url_path=r"members/(?P<user_id>\d+)")
    def remove_member(self, request, pk=None, user_id=None):
        remove_member(session=self.get_object(), user_id=int(user_id))
        return Response(status=204)

    @action(methods=["post"], detail=True, url_path="items/import",
            parser_classes=[MultiPartParser])
    
    #def import_items(self, request, pk=None): 

    @action(methods=["get"], detail=True, url_path="items", pagination_class=StandardCursorPagination)
    def items(self, request, pk=None):
        session = self.get_object()
        return paginated_response(self, CodingItem.objects.of_session(session), CodingItemSerializer)

class CodingMembershipViewSet(viewsets.ModelViewSet):
    http_method_names = ["get", "post"]

    def get_queryset(self):
        qs = CodingMembership.objects.visible_to(self.request.user)
        return qs.in_session(self.request.query_params.get("session"))


class CodingItemViewSet(viewsets.ModelViewSet):
    http_method_names = ["get"]

    def get_queryset(self):
        qs = CodingItem.objects.visible_to(self.request.user)
        return qs.in_session(self.request.query_params.get("session"))


class CodingRoundViewSet(viewsets.ModelViewSet):
    http_method_names = ["get", "post", "patch", "delete"]

    def get_queryset(self):
        qs = CodingRound.objects.visible_to(self.request.user)
        return qs.in_session(self.request.query_params.get("session"))


    @action(methods=["get"], detail=True, url_path="progress", pagination_class=StandardCursorPagination)
    def progress(self, request, pk=None):
        round = self.get_object()
        return paginated_response(self, CodingProgress.objects.of_round(round), CodingProgressSerializer)

class CodeViewSet(viewsets.ModelViewSet):
        http_method_names = ["post"]

        def get_queryset(self):
            qs = Code.objects.visible_to(self.request.user)
            return qs.in_session(self.request.query_params.get("session"))


class CodingViewSet(viewsets.ModelViewSet):
    http_method_names = ["get", "post", "patch", "delete"]

    def get_queryset(self):
        qs = Coding.objects.visible_to(self.request.user)
        return qs.in_session(self.request.query_params.get("session"))


class CodingProgressViewSet(viewsets.ModelViewSet):
    http_method_names = ["get", "post"]

    def get_queryset(self):
        qs = CodingProgress.objects.visible_to(self.request.user)
        return qs.in_round(self.request.query_params.get("round"))

