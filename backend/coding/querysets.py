from .models import CodingSession, CodingMembership, CodingItem, CodingRound, Code, Coding, CodingProgress

class CodingSessionQuerySet(models.QuerySet):
    def with_membership(self, user):
        return self.annotate(
            membership=models.Exists(
                CodingMembership.objects.filter(session=models.OuterRef('pk'), user=user)
            )
        )