from django.db import transaction

from .ensure_owner_remains import ensure_owner_remains


@transaction.atomic
def remove_member(*, membership):
    ensure_owner_remains(membership=membership)
    membership.delete()
