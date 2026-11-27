from django.db import transaction

from ..models import Project, ProjectMembership


@transaction.atomic
def create_project(*, created_by, **fields):
    project = Project.objects.create(created_by=created_by, **fields)
    ProjectMembership.objects.get_or_create(
        project=project,
        user=created_by,
        defaults={"role": ProjectMembership.RoleChoices.OWNER},
    )
    return project
