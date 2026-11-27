from django.db import transaction

from ..models import ProjectMembership


@transaction.atomic
def remove_member(*, membership):
    if membership.role == ProjectMembership.RoleChoices.OWNER and _owner_count(membership.project) <= 1:
        membership.project.delete()
        return
    membership.delete()


def _owner_count(project):
    return ProjectMembership.objects.filter(
        project=project, role=ProjectMembership.RoleChoices.OWNER
    ).count()
