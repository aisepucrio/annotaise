from ..models import CodingSession, CodingMembership, CodingItem, CodingRound, Code, Coding, CodingProgress  
from ..serializers import CodingSessionSerializer, CodingMembershipSerializer, CodingItemSerializer, CodingRoundSerializer, CodeSerializer, CodingSerializer, CodingProgressSerializer

from django.db import transaction

#relacionado com os items do models e o que será importado após a rodada

@transaction.atomic
def import_items(*, session, rows):
    session = CodingSession.objects.select_for_update().get(pk=session.pk)
    start = CodingItem.objects.next_position(session) 

    items = [
        CodingItem(session=session, position=start + i, text=text) 
        for i, text in enumerate(rows)
    ] #lista de items que foram criados e disponíveis para a importação do usuário
    CodingItem.objects.bulk_create(items)
    return {"created": len(items), "skipped": 0}  