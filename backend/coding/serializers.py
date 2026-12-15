from .models import CodingSession, CodingMembership, CodingItem, CodingRound, Code, Coding, CodingProgress

from rest_framework import serializers

#TODO resto da lógica

class CodingSessionSerializer(serializers.ModelSerializer):

    class Meta:
        model = CodingSession
        fields = ["id", "project", "title", "description","guide", "mode", "source_labeling", "source_kind", "source_field", "status", "start_time", "end_time", "created_by", "created_at"]
        read_only_fields = ["created_by", "status"]
    
    
class CodingMembershipSerializer(serializers.ModelSerializer):
    class Meta:
        model = CodingMembership
        fields = ["id", "session", "user", "role", "created_at"]
        read_only_fields = ["id", "session", "created_at"]

class CodingItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = CodingItem
        fields = ["session", "text", "position", "source_item", "source_answer", "source_meta"]
        read_only_fields = ["session", "position"]

class CodingRoundSerializer(serializers.ModelSerializer):
    class Meta:
        model = CodingRound
        fields = ["id", "session", "number", "kind", "status", "notes", "opened_at", "closed_at", "created_at"]
        read_only_fields = ["id", "session", "number", "opened_at", "closed_at", "created_at"]

class CodeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Code
        fields = ["id", "session", "name", "description", "parent", "merged_into", "source", "created_in_round", "created_by", "created_at"]
        read_only_fields = ["id", "session", "created_at"]

    def validate_name(self, value):
        value = value.strip()
        if not value:      
            raise serializers.ValidationError("O nome não pode estar vazio ou conter apenas espaços em branco.")
        return value
    
class CodingSerializer(serializers.ModelSerializer):
    class Meta:
        model = Coding
        fields = ["id", "session", "round", "item", "code", "coded_by", "source", "quote", "status", "start_offset", "end_offset", "memo", "reviewed_by", "created_at"]
        read_only_fields = ["id", "session", "source", "status", "reviewed_by", "created_at"]

class CodingProgressSerializer(serializers.ModelSerializer):
    class Meta:
        model = CodingProgress
        fields = ["id", "round", "item", "coder", "done_at"]
        read_only_fields = ["id", "done_at"]