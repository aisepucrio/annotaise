from rest_framework import viewsets
from .models import Project, ProjectMembership
from .serializers import ProjectSerializer, ProjectMembershipSerializer, ProjectDashboardSerializer
from rest_framework.response import Response
from rest_framework import status
from rest_framework.decorators import action
from user.permissions import IsAdminAccount
from .permissions import IsProjectOwnerPermission
from .services.create_project import create_project
from .services.ensure_owner_remains import ensure_owner_remains
from .services.remove_member import remove_member
from annotaise.pagination import StandardCursorPagination, paginated_response

LLM_TIEBREAK_USERNAME = "llm_tiebreak_bot"
LLM_TIEBREAK_EMAIL = "llm_tiebreak_bot@annotaise.local"

class ProjectViewSet(viewsets.ModelViewSet):
    serializer_class = ProjectSerializer
    http_method_names = ['get', 'post', 'patch', 'delete']

    def get_permissions(self):
        if self.action in ["update", "partial_update", "destroy"]:
            self.permission_classes = [IsAdminAccount, IsProjectOwnerPermission]
        else:
            self.permission_classes = [IsAdminAccount]
        return super().get_permissions()

    def get_serializer_class(self):
        if self.action == "dashboard":
            return ProjectDashboardSerializer
        return ProjectSerializer

    @action(detail=False, methods=["get"], url_path="dashboard", pagination_class=StandardCursorPagination)
    def dashboard(self, request):
        projects = (
            self.get_queryset()
            .with_dashboard_stats()
            .search(request.query_params.get("search"))
        )

        def build_rows(page):
            return [{
                "id": project.id,
                "name": project.name,
                "labeling_users": project.labeling_users,
                "finished_labelings": project.finished_labelings,
                "pending_labelings": project.pending_labelings,
                "late_labelings": project.late_labelings,
            } for project in page]

        return paginated_response(self, projects, build_rows=build_rows)

    def get_queryset(self):
        return Project.objects.for_member(self.request.user).prefetch_related('memberships__user')

    def perform_create(self, serializer):
        serializer.instance = create_project(created_by=self.request.user, **serializer.validated_data)


class ProjectMembershipViewSet(viewsets.ModelViewSet):
    serializer_class = ProjectMembershipSerializer
    queryset = (
        ProjectMembership.objects
        .select_related('project', 'user')
        .exclude(user__username=LLM_TIEBREAK_USERNAME)
        .exclude(user__email__iexact=LLM_TIEBREAK_EMAIL)
    )
    http_method_names = ['get', 'post','put', 'patch', 'delete']
    permission_classes = [IsAdminAccount,IsProjectOwnerPermission]
    pagination_class = StandardCursorPagination

    def get_permissions(self):
        if self.action in ["update", "partial_update", "destroy", "create"]:
            self.permission_classes = [IsAdminAccount, IsProjectOwnerPermission]
        else:
            self.permission_classes = [IsAdminAccount]
        return super().get_permissions()

    def perform_update(self, serializer):
        ensure_owner_remains(membership=serializer.instance, new_role=serializer.validated_data.get("role", serializer.instance.role))
        serializer.save()

    def destroy(self, request, *args, **kwargs):
        remove_member(membership=self.get_object())
        return Response(status=status.HTTP_204_NO_CONTENT)

    def get_queryset(self):
        user = getattr(self.request, "user", None)
        if not user or not getattr(user, "is_authenticated", False):
            return self.queryset.none()

        qs = self.queryset if user.is_staff else self.queryset.owned_by(user)
        return qs.for_project(self.request.query_params.get("project"))
