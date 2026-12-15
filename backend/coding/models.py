from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.conf import settings
from django.core.exceptions import ValidationError

class CodingSession(models.Model):
    class Mode(models.TextChoices):
        OPEN = "open", "Aberta"
        CLOSED = "closed", "Fechada"
        LLM_ASSISTED = "llm_assisted", "Assistida por LLM"

    class Sourcekind(models.TextChoices):
        CSV = "csv", "CSV"
        ITEMS = "items", "Itens"
        ANSWERS = "answers", "Respostas"

    class Status(models.TextChoices):
        ACTIVE = "active", "Ativa"
        CLOSED = "closed", "Fechada"


    project = models.ForeignKey(
        "project.Project", on_delete=models.CASCADE, related_name="coding_sessions"
    )
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    guide = models.TextField(blank=True)
    mode = models.CharField(
        max_length=20, choices=Mode.choices, default=Mode.OPEN
    )
    source_labeling = models.ForeignKey(
        "labeling.Labeling", related_name="coding_sessions", on_delete=models.SET_NULL, null=True, blank=True
    )
    source_kind = models.CharField(
        max_length=20, choices=Sourcekind.choices, default=Sourcekind.ITEMS
    )
    source_field = models.CharField(max_length=255, blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.ACTIVE
    )
    #sugestão 
    start_time = models.DateTimeField(default=timezone.now)
    end_time = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
    settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)


    def clean(self):
        if self.end_time and self.end_time < self.start_time:
            raise ValidationError("End time cannot be earlier than start time.")

    def __str__(self):
        return f"CodingSession(project={self.project}, start_time={self.start_time}, end_time={self.end_time})"

class CodingMembership(models.Model):
    class Role(models.TextChoices):
         OWNER = "owner", "Proprietário"
         CODER = "coder", "Codificador"
         VIEWER = "viewer", "Visualizador"

    session = models.ForeignKey(
        CodingSession, on_delete=models.PROTECT, related_name="memberships"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete = models.PROTECT
    )
    role = models.CharField(
        max_length=20, choices=Role.choices, default=Role.CODER  
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"CodingMembership(session={self.session}, user={self.user}, role={self.role})"

class CodingItem(models.Model):
    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["session", "position"], name="uniq_position_per_session"),
        ]

    session = models.ForeignKey(
        CodingSession, on_delete=models.PROTECT, related_name="items"
    )
    text = models.TextField()
    position = models.PositiveIntegerField()
    source_item = models.ForeignKey(
        "item.Item", on_delete=models.SET_NULL, null=True, blank=True
    )
    source_answer = models.ForeignKey(
        "answer.Answer", on_delete=models.SET_NULL, null=True, blank=True
    )
    source_meta = models.JSONField(null=True, blank=True)
    def __str__(self):
        return f"CodingItem(session={self.session}, position={self.position})"

class CodingRound(models.Model):
    class Kind(models.TextChoices):
        HUMAN = "human", "Humana"
        LLM = "llm", "Assistida por LLM"
        CONSOLIDATION = "consolidation", "Consolidação"

    class Status(models.TextChoices):
        OPEN = "open", "Aberta"
        CLOSED = "closed", "Fechada"

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["session", "number"], name="uniq_round_number_per_session"),
        ]

    session = models.ForeignKey(
        CodingSession, on_delete=models.PROTECT, related_name="rounds"
    )
    number = models.PositiveIntegerField()
    kind = models.CharField(
        max_length=20, choices=Kind.choices, default=Kind.HUMAN
    )

    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.OPEN
    )
    notes = models.TextField(blank=True)

    opened_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True) 

    def clean(self):
        if self.closed_at and self.closed_at < self.opened_at:
            raise ValidationError("Closed time cannot be earlier than opened time.")

    def __str__(self):
        return f"CodingRound(session={self.session}, round_number={self.number})"

class Code(models.Model):
    class Source(models.TextChoices):
        HUMAN = "human", "Humana"
        LLM = "llm", "Assistida por LLM"

    session = models.ForeignKey(
        CodingSession, on_delete=models.PROTECT, related_name="codes"
    )
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    parent = models.ForeignKey(
        "self", on_delete=models.SET_NULL, null=True, blank=True, related_name="children"
    )
    merged_into = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="merged_codes"
    )
    source = models.CharField(
        max_length=20, choices=Source.choices, default=Source.HUMAN
    )
    created_in_round = models.ForeignKey(
        CodingRound, on_delete=models.PROTECT, null=True, blank=True
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Code(session={self.session}, name={self.name})"

class Coding(models.Model):
    class Source(models.TextChoices):
        HUMAN = "human", "Humana"
        LLM = "llm", "Assistida por LLM"

    class Status(models.TextChoices):
        ACCEPTED = "accepted", "Aceita"
        SUGGESTED = "suggested", "Sugerida"
        REJECTED = "rejected", "Rejeitada"
        
    class Meta:
        constraints = [
            models.CheckConstraint(Q(start_offset__isnull=True) | Q(start_offset__isnull=False), 
            name="coding_offsets_both_null_or_not_null"),
        ]
    session = models.ForeignKey(
        CodingSession, on_delete=models.PROTECT
    )
    round = models.ForeignKey(
        CodingRound, on_delete=models.PROTECT
    )
    item = models.ForeignKey(
        CodingItem, on_delete = models.PROTECT
    )
    code = models.ForeignKey(
        Code, on_delete=models.PROTECT, null=True, blank=True
    )
    coded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    source = models.CharField(
        max_length=20, choices=Source.choices, default=Source.HUMAN 
    )
    quote = models.TextField(blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.ACCEPTED
    )
    start_offset = models.PositiveIntegerField(null=True, blank=True)
    end_offset = models.PositiveIntegerField(null=True, blank=True)
    memo = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Coding(session={self.session}, round={self.round}, item={self.item}, code={self.code})"

class CodingProgress(models.Model):
    round = models.ForeignKey(
        CodingRound, on_delete=models.PROTECT
    )
    item = models.ForeignKey(
        CodingItem, on_delete=models.PROTECT
    )
    coder = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT
    )
    done_at = models.DateTimeField(auto_now_add=True)

    def __str__(self): 
        return f"CodingProgress(round={self.round}, item={self.item}, coder={self.coder})"