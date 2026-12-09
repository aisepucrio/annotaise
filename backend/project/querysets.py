from django.db.models import Count, Q, QuerySet


class ProjectQuerySet(QuerySet):

    def for_member(self, user):
        return self.filter(memberships__user=user).distinct()

    def with_dashboard_stats(self):
        return self.annotate(
            labeling_users=Count("labelings__memberships__user", distinct=True),
            finished_labelings=Count(
                "labelings__items",
                filter=Q(labelings__items__status="finished"),
                distinct=True,
            ),
            pending_labelings=Count(
                "labelings__items",
                filter=Q(labelings__items__status="pending"),
                distinct=True,
            ),
            late_labelings=Count(
                "labelings__items",
                filter=Q(labelings__items__status="late"),
                distinct=True,
            ),
        )

    def search(self, term):
        if not term:
            return self
        return self.filter(Q(name__icontains=term) | Q(description__icontains=term))


class ProjectMembershipQuerySet(QuerySet):

    def owned_by(self, user):
        from .models import ProjectMembership

        return self.filter(
            project__memberships__user=user,
            project__memberships__role=ProjectMembership.RoleChoices.OWNER,
        ).distinct()

    def for_project(self, project_id):
        if not project_id or not str(project_id).isdigit():
            return self
        return self.filter(project_id=project_id)
