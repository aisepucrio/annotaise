from django.db import transaction
from rest_framework.exceptions import ValidationError

from ..models import ProjectMembership


@transaction.atomic
def remove_member(*, membership):
    ensure_owner_remains(membership=membership)
    membership.delete()


def ensure_owner_remains(*, membership, new_role=None):
    owner = ProjectMembership.RoleChoices.OWNER
    if membership.role != owner or new_role == owner:
        return

    other_owners = ProjectMembership.objects.filter(
        project_id=membership.project_id, role=owner
    ).exclude(id=membership.id)
    if not other_owners.exists():
        raise ValidationError(
            detail={
                "detail": "Este é o único proprietário do projeto. Promova outro membro a proprietário antes.",
                "code": "LAST_PROJECT_OWNER",
            }
        )
