from django.test import TestCase
from django.urls import reverse
from rest_framework import serializers as drf_serializers, status
from rest_framework.test import APIClient
from ..serializers import LabelingSerializer, LabelingSectionSerializer, LabelingElementSerializer, MultipleChoiceItemSerializer, QuestionRangeSerializer, LabelingMembershipSerializer
from ..models import Labeling, LabelingSection, LabelingElement, MultipleChoiceItem, QuestionRange, LabelingMembership, DependsOn
from project.models import Project, ProjectMembership
from item.models import Item
from answer.models import Answer
from ..services import metrics
from django.contrib.auth import get_user_model
from django.utils import timezone

User = get_user_model()

class BaseSerializerTest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="testuser", password="12345")
        self.project = Project.objects.create(
            name="Test Project",
            description="Test Description",
            created_by=self.user
        )
        self.labeling = Labeling.objects.create(
            project=self.project,
            title="Test Labeling",
            created_by=self.user,
            start_date=timezone.now().date(),
            final_date=timezone.now().date(),
        )
        self.section = LabelingSection.objects.create(
            labeling=self.labeling,
            title="Test Section",
            order=1
        )
        self.element = LabelingElement.objects.create(
            labeling_section=self.section,
            text="Test Question",
            question_type="text",
            order=1
        )

class LabelingSectionSerializerTest(BaseSerializerTest):
    def test_serialization_success(self):
        serializer = LabelingSectionSerializer(self.section)
        self.assertEqual(serializer.data['title'], "Test Section")
        self.assertEqual(serializer.data['order'], 1)
        self.assertEqual(len(serializer.data["elements"]), 1)
        self.assertEqual(serializer.data["elements"][0]["text"], "Test Question")

class LabelingElementSerializerTest(BaseSerializerTest):
    def setUp(self):
        super().setUp()
        self.choice = MultipleChoiceItem.objects.create(
            labeling_element=self.element,
            text="Choice A",
            value=True,
            order=1
        )
        self.range = QuestionRange.objects.create(
            labeling_element=self.element,
            start=0,
            end=10,
        )

    def test_serialization_success(self):
        serializer = LabelingElementSerializer(self.element)
        self.assertEqual(serializer.data['text'], "Test Question")
        self.assertEqual(serializer.data['question_type'], "text")
        self.assertEqual(serializer.data['multiple_choice_items'][0]['text'], "Choice A")
        self.assertEqual(serializer.data['question_range']['start'], 0)

class MultipleChoiceItemSerializerTest(BaseSerializerTest):
    def setUp(self):
        super().setUp()
        self.choice = MultipleChoiceItem.objects.create(
            labeling_element=self.element,
            text="Test Choice",
            value=True,
            order=1
        )

    def test_serialization_success(self):
        serializer = MultipleChoiceItemSerializer(self.choice)
        self.assertEqual(serializer.data['text'], "Test Choice")
        self.assertEqual(serializer.data['value'], True)
        self.assertEqual(serializer.data['order'], 1)

class QuestionRangeSerializerTest(BaseSerializerTest):
    def setUp(self):
        super().setUp()
        # second element, to confirm the range belongs to the expected element
        self.element2 = LabelingElement.objects.create(
            labeling_section=self.section,
            text="Another Question",
            question_type="number",
            order=2
        )
        self.range = QuestionRange.objects.create(
            labeling_element=self.element,
            start=0,
            end=10,
        )
 
    def test_serialization_success(self):
        serializer = QuestionRangeSerializer(self.range)
        self.assertEqual(serializer.data['start'], 0)
        self.assertEqual(serializer.data['end'], 10)

class LabelingMembershipSerializerTest(BaseSerializerTest):
    def setUp(self):
        super().setUp()
        self.membership = LabelingMembership.objects.create(
            user=self.user,
            labeling=self.labeling,
            role="annotator",
            items_done=0
        )

    def test_serialization_success(self):
        serializer = LabelingMembershipSerializer(self.membership)
        self.assertEqual(serializer.data['user'], self.user.id)
        self.assertEqual(serializer.data['labeling'], self.labeling.id)
        self.assertEqual(serializer.data['role'], "annotator")
        self.assertEqual(serializer.data['items_done'], 0)

    def test_deserialization_success(self):
        User = get_user_model()
        other_user = User.objects.create_user(username="otheruser",email="testest@g.com", password="pwd123")
        payload = {
            "id": 999,
            "user": other_user.id,  # a distinct user, so we don't violate the relation's uniqueness
            "labeling": self.labeling.id,
            "role": "owner",
            "items_done": 5
        }
        serializer = LabelingMembershipSerializer(data=payload)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        obj = serializer.save()
        self.assertNotEqual(obj.id, 999)

    def test_deserialization_failure(self):
        bad_payload = {
            # user and labeling are required
            "role": "invalid_role"  # invalid choice
        }
        serializer = LabelingMembershipSerializer(data=bad_payload)
        self.assertFalse(serializer.is_valid())
        self.assertIn("user", serializer.errors)
        self.assertIn("labeling", serializer.errors)
        self.assertIn("role", serializer.errors)

    def test_update_prevents_labeling_change(self):
        other_labeling = Labeling.objects.create(
            project=self.project,
            title="Other Labeling",
            created_by=self.user,
            start_date=timezone.now().date(),
            final_date=timezone.now().date(),
        )
        serializer = LabelingMembershipSerializer(
            instance=self.membership,
            data={"labeling": other_labeling.id},
            partial=True,
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        with self.assertRaises(drf_serializers.ValidationError):
            serializer.save()


class LabelingViewSetTest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner_admin = User.objects.create_user(
            username="label_owner_admin", password="pass123", email="owner@example.com"
        )
        self.owner_admin.account_type = "admin"; self.owner_admin.save()

        self.contributor_admin = User.objects.create_user(
            username="label_contrib_admin", password="pass123", email="contrib-admin@example.com"
        )
        self.contributor_admin.account_type = "admin"; self.contributor_admin.save()

        self.viewer_admin = User.objects.create_user(
            username="label_viewer_admin", password="pass123", email="viewer-admin@example.com"
        )
        self.viewer_admin.account_type = "admin"; self.viewer_admin.save()

        self.outsider_admin = User.objects.create_user(
            username="label_outsider_admin", password="pass123", email="outsider-admin@example.com"
        )
        self.outsider_admin.account_type = "admin"; self.outsider_admin.save()

        self.owner_standard = User.objects.create_user(
            username="label_owner_standard", password="pass123", email="owner-standard@example.com"
        )
        self.contributor_standard = User.objects.create_user(
            username="label_contrib_standard", password="pass123", email="contrib-standard@example.com"
        )

        self.project = Project.objects.create(
            name="Main Project",
            description="Primary",
            created_by=self.owner_admin,
        )
        ProjectMembership.objects.create(
            project=self.project,
            user=self.owner_admin,
            role=ProjectMembership.RoleChoices.OWNER,
        )
        ProjectMembership.objects.create(
            project=self.project,
            user=self.contributor_admin,
            role=ProjectMembership.RoleChoices.CONTRIBUTOR,
        )
        ProjectMembership.objects.create(
            project=self.project,
            user=self.viewer_admin,
            role=ProjectMembership.RoleChoices.VIEWER,
        )
        ProjectMembership.objects.create(
            project=self.project,
            user=self.owner_standard,
            role=ProjectMembership.RoleChoices.OWNER,
        )
        ProjectMembership.objects.create(
            project=self.project,
            user=self.contributor_standard,
            role=ProjectMembership.RoleChoices.CONTRIBUTOR,
        )

        self.final_date = timezone.now().date()
        self.labeling = Labeling.objects.create(
            project=self.project,
            title="Owned Labeling",
            created_by=self.owner_admin,
            start_date=self.final_date,
            final_date=self.final_date,
        )
        LabelingMembership.objects.create(
            labeling=self.labeling,
            user=self.owner_admin,
            role=LabelingMembership.Role.OWNER,
        )
        LabelingMembership.objects.create(
            labeling=self.labeling,
            user=self.contributor_admin,
            role=LabelingMembership.Role.ADMIN,
        )
        LabelingMembership.objects.create(
            labeling=self.labeling,
            user=self.viewer_admin,
            role=LabelingMembership.Role.VIEWER,
        )
        LabelingMembership.objects.create(
            labeling=self.labeling,
            user=self.contributor_standard,
            role=LabelingMembership.Role.ANNOTATOR,
        )

        self.client = APIClient()
        self.list_url = reverse("labelings-list")
        self.detail_url = reverse("labelings-detail", args=[self.labeling.id])

    def test_admin_owner_can_create_labeling(self):
        self.client.force_authenticate(self.owner_admin)
        payload = {"title": "API Labeling", "project": self.project.id, "final_date": self.final_date}
        response = self.client.post(self.list_url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["project"], self.project.id)

    def test_admin_contributor_can_create_labeling(self):
        '''se futuramente o colaborador nao puder mais editar tem que mudar isso aqui'''
        self.client.force_authenticate(self.contributor_admin)
        payload = {"title": "Contributor Labeling", "project": self.project.id, "final_date": self.final_date}
        response = self.client.post(self.list_url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_admin_viewer_cannot_create_labeling(self):
        self.client.force_authenticate(self.viewer_admin)
        payload = {"title": "Viewer Attempt", "project": self.project.id, "final_date": self.final_date}
        response = self.client.post(self.list_url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Labeling.objects.filter(title="Viewer Attempt").exists())

    def test_admin_without_membership_cannot_create_labeling(self):
        self.client.force_authenticate(self.outsider_admin)
        payload = {"title": "Outsider Attempt", "project": self.project.id, "final_date": self.final_date}
        response = self.client.post(self.list_url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Labeling.objects.filter(title="Outsider Attempt").exists())

    def test_non_admin_owner_cannot_create_labeling(self):
        self.client.force_authenticate(self.owner_standard)
        payload = {"title": "Standard Owner Attempt", "project": self.project.id, "final_date": self.final_date}
        response = self.client.post(self.list_url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Labeling.objects.filter(title="Standard Owner Attempt").exists())

    def test_admin_owner_can_update_labeling(self):
        self.client.force_authenticate(self.owner_admin)
        response = self.client.patch(self.detail_url, {"title": "Updated Title"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.labeling.refresh_from_db()
        self.assertEqual(self.labeling.title, "Updated Title")

    def test_admin_contributor_can_update_labeling(self):
        self.client.force_authenticate(self.contributor_admin)
        response = self.client.patch(self.detail_url, {"title": "Contributor Updated"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.labeling.refresh_from_db()
        self.assertEqual(self.labeling.title, "Contributor Updated")

    def test_project_contributor_without_labeling_role_cannot_update_labeling(self):
        """Edit permission comes from the labeling_membership, not the project."""
        LabelingMembership.objects.filter(
            labeling=self.labeling, user=self.contributor_admin
        ).update(role=LabelingMembership.Role.ANNOTATOR)

        self.client.force_authenticate(self.contributor_admin)
        response = self.client.patch(self.detail_url, {"title": "Should Fail"}, format="json")

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.labeling.refresh_from_db()
        self.assertEqual(self.labeling.title, "Owned Labeling")

    def test_admin_viewer_cannot_update_labeling(self):
        self.client.force_authenticate(self.viewer_admin)
        response = self.client.patch(self.detail_url, {"title": "Viewer Updated"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.labeling.refresh_from_db()
        self.assertEqual(self.labeling.title, "Owned Labeling")

    def test_non_admin_contributor_cannot_update_labeling(self):
        self.client.force_authenticate(self.contributor_standard)
        response = self.client.patch(self.detail_url, {"title": "Standard Contributor Update"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.labeling.refresh_from_db()
        self.assertEqual(self.labeling.title, "Owned Labeling")

    def test_admin_owner_can_delete_labeling(self):
        self.client.force_authenticate(self.owner_admin)
        response = self.client.delete(self.detail_url)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Labeling.objects.filter(id=self.labeling.id).exists())

    def test_labeling_admin_cannot_delete_labeling(self):
        """Deletion is owner-only; an admin can only edit."""
        self.client.force_authenticate(self.contributor_admin)
        response = self.client.delete(self.detail_url)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(Labeling.objects.filter(id=self.labeling.id).exists())

    def test_admin_without_membership_cannot_delete_labeling(self):
        self.client.force_authenticate(self.outsider_admin)
        response = self.client.delete(self.detail_url)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)# 404, not 403: it's excluded from the queryset entirely
        self.assertTrue(Labeling.objects.filter(id=self.labeling.id).exists())


class LabelingMembershipViewSetTest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(username="lm_owner", password="pass123", email="owner@example.com")
        self.annotator = User.objects.create_user(
            username="lm_annotator", password="pass123", email="annotator@example.com"
        )
        self.project_member = User.objects.create_user(
            username="lm_project_member", password="pass123", email="project-member@example.com"
        )
        self.outsider = User.objects.create_user(
            username="lm_outsider", password="pass123", email="outside@example.com"
        )
        self.staff = User.objects.create_user(
            username="lm_staff", password="pass123", email="staff@example.com", is_staff=True, account_type="admin"
        )
        self.owner.account_type = "admin"; self.owner.save()

        self.project = Project.objects.create(
            name="LM Project",
            description="LM Desc",
            created_by=self.owner,
        )

        ProjectMembership.objects.create(
            project=self.project,
            user=self.owner,
            role=ProjectMembership.RoleChoices.OWNER,
        )
        ProjectMembership.objects.create(
            project=self.project,
            user=self.annotator,
            role=ProjectMembership.RoleChoices.CONTRIBUTOR,
        )
        ProjectMembership.objects.create(
            project=self.project,
            user=self.project_member,
            role=ProjectMembership.RoleChoices.VIEWER,
        )

        self.labeling_one = Labeling.objects.create(
            project=self.project,
            title="Labeling One",
            created_by=self.owner,
            start_date=timezone.now().date(),
            final_date=timezone.now().date(),
        )
        self.labeling_two = Labeling.objects.create(
            project=self.project,
            title="Labeling Two",
            created_by=self.owner,
            start_date=timezone.now().date(),
            final_date=timezone.now().date(),
        )

        LabelingMembership.objects.create(
            labeling=self.labeling_one,
            user=self.owner,
            role="owner",
        )
        LabelingMembership.objects.create(
            labeling=self.labeling_one,
            user=self.annotator,
            role="annotator",
        )
        LabelingMembership.objects.create(
            labeling=self.labeling_two,
            user=self.owner,
            role="owner",
        )
        LabelingMembership.objects.create(
            labeling=self.labeling_two,
            user=self.project_member,
            role="viewer",
        )

        self.client = APIClient()
        self.memberships_url = reverse("labeling-memberships-list")

    def test_owner_lists_all_memberships_for_owned_labelings(self):
        self.client.force_authenticate(self.owner)
        response = self.client.get(self.memberships_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        expected_count = LabelingMembership.objects.filter(
            labeling__in=[self.labeling_one, self.labeling_two]
        ).count()
        self.assertEqual(len(response.data), expected_count)

    def test_non_owner_gets_empty_queryset(self):
        self.client.force_authenticate(self.annotator)
        response = self.client.get(self.memberships_url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_owner_sees_all_memberships(self):
        self.client.force_authenticate(self.owner)
        response = self.client.get(self.memberships_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), LabelingMembership.objects.count())

    def test_owner_can_create_membership_for_project_user(self):
        new_user = User.objects.create_user(
            username="lm_new_user", password="pass123", email="new@example.com"
        )
        ProjectMembership.objects.create(
            project=self.project,
            user=new_user,
            role=ProjectMembership.RoleChoices.VIEWER,
        )

        self.client.force_authenticate(self.owner)
        payload = {
            "labeling": self.labeling_one.id,
            "user": new_user.id,
            "role": "annotator",
        }
        response = self.client.post(self.memberships_url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(
            LabelingMembership.objects.filter(
                labeling=self.labeling_one, user=new_user
            ).exists()
        )


    def test_non_owner_cannot_create_membership(self):
        self.client.force_authenticate(self.annotator)
        payload = {
            "labeling": self.labeling_one.id,
            "user": self.project_member.id,
            "role": "viewer",
        }
        response = self.client.post(self.memberships_url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(
            LabelingMembership.objects.filter(
                labeling=self.labeling_one, user=self.project_member
            ).exists()
        )

    # --- last-owner protection ---

    def _detail_url(self, membership):
        return reverse("labeling-memberships-detail", args=[membership.id])

    def test_last_owner_cannot_be_demoted(self):
        membership = LabelingMembership.objects.get(labeling=self.labeling_one, user=self.owner)
        self.client.force_authenticate(self.owner)
        response = self.client.patch(
            self._detail_url(membership), {"role": "annotator"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        membership.refresh_from_db()
        self.assertEqual(membership.role, "owner")

    def test_last_owner_cannot_be_removed(self):
        membership = LabelingMembership.objects.get(labeling=self.labeling_one, user=self.owner)
        self.client.force_authenticate(self.owner)
        response = self.client.delete(self._detail_url(membership))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(LabelingMembership.objects.filter(pk=membership.pk).exists())

    def test_owner_can_be_demoted_when_another_owner_exists(self):
        LabelingMembership.objects.filter(
            labeling=self.labeling_one, user=self.annotator
        ).update(role="owner")
        membership = LabelingMembership.objects.get(labeling=self.labeling_one, user=self.owner)

        self.client.force_authenticate(self.owner)
        response = self.client.patch(
            self._detail_url(membership), {"role": "admin"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        membership.refresh_from_db()
        self.assertEqual(membership.role, "admin")

    def test_non_owner_membership_is_removable(self):
        membership = LabelingMembership.objects.get(labeling=self.labeling_one, user=self.annotator)
        self.client.force_authenticate(self.owner)
        response = self.client.delete(self._detail_url(membership))
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(LabelingMembership.objects.filter(pk=membership.pk).exists())

    def test_owner_of_one_labeling_does_not_block_another(self):
        """is_last_owner counts owners of the same labeling, not system-wide."""
        membership = LabelingMembership.objects.get(labeling=self.labeling_two, user=self.project_member)
        self.assertFalse(membership.is_last_owner())


class AnnotateRoleGateTest(TestCase):
    """A 'viewer' joins the labeling as a reader: doesn't answer, doesn't get items."""

    def setUp(self):
        self.owner = User.objects.create_user(
            username="ar_owner", password="pass123", email="ar-owner@example.com"
        )
        self.viewer = User.objects.create_user(
            username="ar_viewer", password="pass123", email="ar-viewer@example.com"
        )
        self.annotator = User.objects.create_user(
            username="ar_annotator", password="pass123", email="ar-annotator@example.com"
        )
        self.project = Project.objects.create(
            name="AR Project", description="d", created_by=self.owner
        )
        self.labeling = Labeling.objects.create(
            project=self.project,
            title="AR Labeling",
            created_by=self.owner,
            start_date=timezone.now().date(),
            final_date=timezone.now().date(),
        )
        for user, role in [
            (self.owner, "owner"),
            (self.viewer, "viewer"),
            (self.annotator, "annotator"),
        ]:
            LabelingMembership.objects.create(labeling=self.labeling, user=user, role=role)

    def test_viewer_cannot_annotate(self):
        from ..permissions import can_annotate_labeling

        self.assertFalse(can_annotate_labeling(self.viewer, self.labeling.id))

    def test_owner_admin_and_annotator_can_annotate(self):
        from ..permissions import can_annotate_labeling

        self.assertTrue(can_annotate_labeling(self.owner, self.labeling.id))
        self.assertTrue(can_annotate_labeling(self.annotator, self.labeling.id))

    def test_non_member_cannot_annotate(self):
        from ..permissions import can_annotate_labeling

        outsider = User.objects.create_user(
            username="ar_outsider", password="pass123", email="ar-out@example.com"
        )
        self.assertFalse(can_annotate_labeling(outsider, self.labeling.id))

    def _dashboard_titles(self, user):
        client = APIClient()
        client.force_authenticate(user)
        response = client.get(reverse("labelings-dashboard"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return [row["labeling_name"] for row in response.data["results"]]

    def test_viewer_labeling_absent_from_annotator_dashboard(self):
        # Pending item: without it the labeling wouldn't appear on anyone's
        # dashboard, and the test would pass without proving anything about the role.
        Item.objects.create(labeling=self.labeling, payload={"text": "x"}, row_index=0)

        self.assertIn("AR Labeling", self._dashboard_titles(self.annotator))
        self.assertNotIn("AR Labeling", self._dashboard_titles(self.viewer))


class LabelingStructureViewTest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner_admin = User.objects.create_user(
            username="structure_owner_admin", password="pass123", email="owner@example.com"
        )
        self.owner_admin.account_type = "admin"; self.owner_admin.save()
        self.contributor_admin = User.objects.create_user(
            username="structure_contrib_admin", password="pass123", email="contrib@example.com"
        )
        self.contributor_admin.account_type = "admin"; self.contributor_admin.save()
        self.viewer_admin = User.objects.create_user(
            username="structure_viewer_admin", password="pass123", email="viewer@example.com"
        )
        self.viewer_admin.account_type = "admin"; self.viewer_admin.save()
        self.owner_standard = User.objects.create_user(
            username="structure_owner_standard", password="pass123", email="owner-standard@example.com"
        )
        self.outsider_admin = User.objects.create_user(
            username="structure_outsider_admin", password="pass123", email="outsider@example.com"
        )
        self.outsider_admin.account_type = "admin"; self.outsider_admin.save()

        self.project = Project.objects.create(
            name="Structure Project",
            description="For structure tests",
            created_by=self.owner_admin,
        )
        ProjectMembership.objects.create(
            project=self.project,
            user=self.owner_admin,
            role=ProjectMembership.RoleChoices.OWNER,
        )
        ProjectMembership.objects.create(
            project=self.project,
            user=self.contributor_admin,
            role=ProjectMembership.RoleChoices.CONTRIBUTOR,
        )
        ProjectMembership.objects.create(
            project=self.project,
            user=self.viewer_admin,
            role=ProjectMembership.RoleChoices.VIEWER,
        )
        ProjectMembership.objects.create(
            project=self.project,
            user=self.owner_standard,
            role=ProjectMembership.RoleChoices.OWNER,
        )
        self.labeling = Labeling.objects.create(
            project=self.project,
            title="Structured Labeling",
            created_by=self.owner_admin,
            start_date=timezone.now().date(),
            final_date=timezone.now().date(),
        )
        LabelingMembership.objects.create(
            labeling=self.labeling,
            user=self.owner_admin,
            role=LabelingMembership.Role.OWNER,
        )
        LabelingMembership.objects.create(
            labeling=self.labeling,
            user=self.contributor_admin,
            role=LabelingMembership.Role.ADMIN,
        )
        LabelingMembership.objects.create(
            labeling=self.labeling,
            user=self.viewer_admin,
            role=LabelingMembership.Role.VIEWER,
        )

        self.client = APIClient()
        self.structure_url = reverse("labeling-structure", args=[self.labeling.id])

        self.valid_payload = {
            "sections": [
                {
                    "title": "Informações gerais",
                    "order": 1,
                    "elements": [
                        {
                            "order": 1,
                            "text": "Qual é o seu nome?",
                            "required": True,
                            "question_type": "text",
                            "column_name": "nome",
                            "multiple_choice_items": [],
                            "question_range": None,
                        },
                        {
                            "order": 2,
                            "text": "Qual sua idade?",
                            "required": True,
                            "question_type": "number",
                            "column_name": "idade",
                            "multiple_choice_items": [],
                            "question_range": {
                                "start": 0,
                                "end": 120,
                            },
                        },
                    ],
                },
                {
                    "title": "Preferências",
                    "order": 2,
                    "elements": [
                        {
                            "order": 1,
                            "text": "Qual seu esporte favorito?",
                            "required": False,
                            "question_type": "multiple_choice",
                            "column_name": "esporte",
                            "multiple_choice_items": [
                                {
                                    "text": "Futebol",
                                    "value": True,
                                    "order": 1,
                                },
                                {
                                    "text": "Basquete",
                                    "value": False,
                                    "order": 2,
                                },
                                {
                                    "text": "Natação",
                                    "value": False,
                                    "order": 3,
                                },
                            ],
                            "question_range": None,
                        },
                        {
                            "order": 2,
                            "text": "Quantas horas dorme por noite?",
                            "required": False,
                            "question_type": "number",
                            "column_name": "sono",
                            "multiple_choice_items": [],
                            "question_range": {
                                "start": 0,
                                "end": 24,
                            },
                        },
                    ],
                },
            ]
        }

    def _persist_structure(self, payload):
        for section_data in payload["sections"]:
            section = LabelingSection.objects.create(
                labeling=self.labeling,
                title=section_data["title"],
                order=section_data["order"],
            )
            for element_data in section_data.get("elements", []):
                element = LabelingElement.objects.create(
                    labeling_section=section,
                    order=element_data["order"],
                    text=element_data["text"],
                    required=element_data.get("required", False),
                    question_type=element_data["question_type"],
                    column_name=element_data.get("column_name", ""),
                )
                for item_data in element_data.get("multiple_choice_items", []):
                    MultipleChoiceItem.objects.create(
                        labeling_element=element,
                        text=item_data["text"],
                        value=item_data["value"],
                        order=item_data["order"],
                    )

                question_range_data = element_data.get("question_range")
                if question_range_data is not None:
                    QuestionRange.objects.create(
                        labeling_element=element,
                        start=question_range_data["start"],
                        end=question_range_data["end"],
                        start_label=question_range_data.get("start_label", ""),
                        end_label=question_range_data.get("end_label", ""),
                    )

    def _simplify_structure(self, sections):
        simplified = []
        for section in sections:
            elements = []
            for element in section.get("elements", []):
                question_range = element.get("question_range")
                elements.append(
                    {
                        "order": element["order"],
                        "text": element["text"],
                        "required": element.get("required", False),
                        "question_type": element["question_type"],
                        "column_name": element.get("column_name", ""),
                        "multiple_choice_items": [
                            {
                                "text": item["text"],
                                "value": item["value"],
                                "order": item["order"],
                            }
                            for item in element.get("multiple_choice_items", [])
                        ],
                        "question_range": None
                        if question_range is None
                        else {
                            "start": question_range["start"],
                            "end": question_range["end"],
                            "start_label": question_range.get("start_label", ""),
                            "end_label": question_range.get("end_label", ""),
                        },
                    }
                )

            simplified.append(
                {
                    "title": section["title"],
                    "order": section["order"],
                    "elements": elements,
                }
            )
        return simplified

    def test_get_returns_labeling_structure(self):
        self._persist_structure(self.valid_payload)

        self.client.force_authenticate(self.owner_admin)
        response = self.client.get(self.structure_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        expected_structure = self._simplify_structure(self.valid_payload["sections"])
        self.assertEqual(self._simplify_structure(response.data), expected_structure)

    def test_put_replaces_structure_with_payload(self):
        self.client.force_authenticate(self.contributor_admin)
        old_section = LabelingSection.objects.create(
            labeling=self.labeling, title="Old Section", order=10
        )
        LabelingElement.objects.create(
            labeling_section=old_section,
            order=1,
            text="Legacy question",
            required=False,
            question_type=LabelingElement.QuestionType.TEXT,
            column_name="legacy",
        )

        response = self.client.put(
            self.structure_url, self.valid_payload, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(
            LabelingSection.objects.filter(id=old_section.id).exists(),
            "Existing sections should be replaced before saving the new structure.",
        )
        self.assertEqual(
            LabelingSection.objects.filter(labeling=self.labeling).count(), 2
        )
        self.assertEqual(
            LabelingElement.objects.filter(labeling_section__labeling=self.labeling).count(),
            4,
        )
        self.assertEqual(
            MultipleChoiceItem.objects.filter(
                labeling_element__labeling_section__labeling=self.labeling
            ).count(),
            3,
        )
        self.assertEqual(
            QuestionRange.objects.filter(
                labeling_element__labeling_section__labeling=self.labeling
            ).count(),
            2,
        )

        expected_structure = self._simplify_structure(self.valid_payload["sections"])
        self.assertEqual(self._simplify_structure(response.data), expected_structure)

        persisted_structure = self.client.get(self.structure_url).data
        self.assertEqual(
            self._simplify_structure(persisted_structure), expected_structure
        )

    def test_put_denies_admin_without_edit_membership(self):
        self.client.force_authenticate(self.viewer_admin)

        response = self.client.put(self.structure_url, self.valid_payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(LabelingSection.objects.filter(labeling=self.labeling).count(), 0)

    def test_put_saves_ranking_question_columns_in_order(self):
        # A ranking points at CSV columns through multiple_choice_items, and their order is the
        # position the annotator sees before dragging, so it must survive the round-trip.
        self.client.force_authenticate(self.owner_admin)
        payload = {
            "sections": [
                {
                    "title": "Avaliação",
                    "order": 1,
                    "elements": [
                        {
                            "order": 1,
                            "text": "Ordene da resposta mais completa para a menos completa",
                            "required": True,
                            "question_type": "ranking",
                            "multiple_choice_items": [
                                {"text": "resposta_gpt", "order": 1},
                                {"text": "resposta_claude", "order": 2},
                                {"text": "resposta_gemini", "order": 3},
                            ],
                            "question_range": None,
                        }
                    ],
                }
            ]
        }

        response = self.client.put(self.structure_url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        element = LabelingElement.objects.get(labeling_section__labeling=self.labeling)
        self.assertEqual(element.question_type, LabelingElement.QuestionType.RANKING)
        self.assertEqual(
            list(element.multiple_choice_items.order_by("order").values_list("text", flat=True)),
            ["resposta_gpt", "resposta_claude", "resposta_gemini"],
        )


class LabelingAgreementSummaryViewTest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.request_user = User.objects.create_user(
            username="agreement_requester",
            email="agreement-requester@example.com",
            password="pass123",
        )
        self.annotator_a = User.objects.create_user(
            username="agreement_a",
            email="agreement-a@example.com",
            password="pass123",
        )
        self.annotator_b = User.objects.create_user(
            username="agreement_b",
            email="agreement-b@example.com",
            password="pass123",
        )
        self.annotator_c = User.objects.create_user(
            username="agreement_c",
            email="agreement-c@example.com",
            password="pass123",
        )
        self.annotator_d = User.objects.create_user(
            username="agreement_d",
            email="agreement-d@example.com",
            password="pass123",
        )
        self.annotator_e = User.objects.create_user(
            username="agreement_e",
            email="agreement-e@example.com",
            password="pass123",
        )
        self.outsider = User.objects.create_user(
            username="agreement_outsider",
            email="agreement-outsider@example.com",
            password="pass123",
        )

        self.project = Project.objects.create(
            name="Agreement Project",
            description="Agreement tests",
            created_by=self.request_user,
        )
        ProjectMembership.objects.create(
            project=self.project,
            user=self.request_user,
            role=ProjectMembership.RoleChoices.OWNER,
        )

        self.labeling = Labeling.objects.create(
            project=self.project,
            title="Agreement Labeling",
            created_by=self.request_user,
            start_date=timezone.now().date(),
            final_date=timezone.now().date(),
            users_per_item=5,
        )
        LabelingMembership.objects.create(
            labeling=self.labeling,
            user=self.request_user,
            role=LabelingMembership.Role.OWNER,
        )
        for annotator in [
            self.annotator_a,
            self.annotator_b,
            self.annotator_c,
            self.annotator_d,
            self.annotator_e,
        ]:
            LabelingMembership.objects.create(
                labeling=self.labeling,
                user=annotator,
                role=LabelingMembership.Role.ANNOTATOR,
            )

        main_section = LabelingSection.objects.create(
            labeling=self.labeling,
            title="Smells",
            order=1,
        )
        self.question = LabelingElement.objects.create(
            labeling_section=main_section,
            order=1,
            text="Which smells apply?",
            question_type=LabelingElement.QuestionType.MULTIPLE_CHOICE,
            allow_multiple=True,
        )
        MultipleChoiceItem.objects.create(
            labeling_element=self.question,
            text="God Class",
            value=False,
            order=1,
        )
        MultipleChoiceItem.objects.create(
            labeling_element=self.question,
            text="Long Parameter List",
            value=False,
            order=2,
        )
        MultipleChoiceItem.objects.create(
            labeling_element=self.question,
            text="Data Class",
            value=False,
            order=3,
        )

        self.item = Item.objects.create(
            labeling=self.labeling,
            payload={},
            row_index=0,
            status="pending",
        )

        qid = str(self.question.id)

        # A's older answer (should be ignored by the item+user deduplication)
        Answer.objects.create(
            item=self.item,
            labeling=self.labeling,
            answered_by=self.annotator_a,
            answer_payload={qid: ["Data Class"]},
        )

        # answers that count (most recent per user on the item)
        Answer.objects.create(
            item=self.item,
            labeling=self.labeling,
            answered_by=self.annotator_a,
            answer_payload={qid: ["Data Class", "Long Parameter List"]},
        )
        Answer.objects.create(
            item=self.item,
            labeling=self.labeling,
            answered_by=self.annotator_b,
            answer_payload={qid: ["Data Class", "God Class"]},
        )
        Answer.objects.create(
            item=self.item,
            labeling=self.labeling,
            answered_by=self.annotator_c,
            answer_payload={qid: ["Data Class"]},
        )
        Answer.objects.create(
            item=self.item,
            labeling=self.labeling,
            answered_by=self.annotator_d,
            answer_payload={qid: ["Long Parameter List"]},
        )
        Answer.objects.create(
            item=self.item,
            labeling=self.labeling,
            answered_by=self.annotator_e,
            answer_payload={qid: ["Data Class", "God Class"]},
        )

        self.client = APIClient()
        self.url = f"/labelings/{self.labeling.id}/agreement-summary/"

    def test_returns_agreement_summary_for_multiple_choice_questions(self):
        self.client.force_authenticate(self.request_user)
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["min_agreement"], 2)
        self.assertEqual(response.data["max_min_agreement"], 5)
        self.assertEqual(len(response.data["questions"]), 1)

        summary = response.data["questions"][0]
        self.assertEqual(summary["question_id"], self.question.id)
        self.assertEqual(summary["possible_agreements"], 1)

        by_key = {option["key"]: option["agreement_count"] for option in summary["options"]}
        self.assertEqual(by_key.get("God Class"), 1)
        self.assertEqual(by_key.get("Long Parameter List"), 1)
        self.assertEqual(by_key.get("Data Class"), 1)

    def test_returns_summary_for_custom_min_agreement(self):
        self.client.force_authenticate(self.request_user)
        response = self.client.get(self.url, {"min_agreement": 3})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["min_agreement"], 3)
        self.assertEqual(response.data["max_min_agreement"], 5)

        summary = response.data["questions"][0]
        by_key = {option["key"]: option["agreement_count"] for option in summary["options"]}
        self.assertEqual(by_key.get("Data Class"), 1)
        self.assertEqual(by_key.get("God Class"), 0)
        self.assertEqual(by_key.get("Long Parameter List"), 0)

    def test_rejects_invalid_min_agreement(self):
        self.client.force_authenticate(self.request_user)
        response = self.client.get(self.url, {"min_agreement": 1})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["code"], "INVALID_MIN_AGREEMENT")

    def test_rejects_min_agreement_above_max(self):
        self.client.force_authenticate(self.request_user)
        response = self.client.get(self.url, {"min_agreement": 6})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["code"], "INVALID_MIN_AGREEMENT")

    def test_denies_access_for_outsider(self):
        self.client.force_authenticate(self.outsider)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


class TransferProjectPermsMigrationTest(TestCase):
    """0038 backfill: project edit roles turn into labeling memberships."""

    def _run(self):
        import importlib
        from django.apps import apps as django_apps

        module = importlib.import_module(
            "labeling.migrations.0038_transfer_project_perms_to_labeling"
        )
        module.forwards(django_apps, None)

    def test_backfills_creates_upgrades_and_preserves(self):
        User = get_user_model()
        owner = User.objects.create_user(username="mig_owner", password="p", email="mig-owner@x.com")
        contributor = User.objects.create_user(username="mig_contrib", password="p", email="mig-contrib@x.com")
        viewer_member = User.objects.create_user(username="mig_viewer", password="p", email="mig-viewer@x.com")
        annotator = User.objects.create_user(username="mig_annot", password="p", email="mig-annot@x.com")
        project_viewer = User.objects.create_user(username="mig_pviewer", password="p", email="mig-pviewer@x.com")
        already_owner = User.objects.create_user(username="mig_already", password="p", email="mig-already@x.com")

        project = Project.objects.create(name="Mig Project", created_by=owner)
        for user, role in [
            (owner, ProjectMembership.RoleChoices.OWNER),
            (contributor, ProjectMembership.RoleChoices.CONTRIBUTOR),
            (viewer_member, ProjectMembership.RoleChoices.CONTRIBUTOR),
            (annotator, ProjectMembership.RoleChoices.CONTRIBUTOR),
            (project_viewer, ProjectMembership.RoleChoices.VIEWER),
            (already_owner, ProjectMembership.RoleChoices.CONTRIBUTOR),
        ]:
            ProjectMembership.objects.create(project=project, user=user, role=role)

        today = timezone.now().date()
        labeling = Labeling.objects.create(
            project=project, title="Mig Labeling", created_by=owner,
            start_date=today, final_date=today,
        )
        LabelingMembership.objects.create(
            labeling=labeling, user=viewer_member, role=LabelingMembership.Role.VIEWER
        )
        LabelingMembership.objects.create(
            labeling=labeling, user=annotator, role=LabelingMembership.Role.ANNOTATOR
        )
        LabelingMembership.objects.create(
            labeling=labeling, user=already_owner, role=LabelingMembership.Role.OWNER
        )

        self._run()

        roles = dict(
            LabelingMembership.objects.filter(labeling=labeling).values_list("user_id", "role")
        )
        self.assertEqual(roles[owner.id], "owner")          # created
        self.assertEqual(roles[contributor.id], "admin")    # created
        self.assertEqual(roles[viewer_member.id], "admin")  # viewer promoted
        self.assertEqual(roles[annotator.id], "admin")      # annotator promoted
        self.assertEqual(roles[already_owner.id], "owner")  # owner is never demoted
        self.assertNotIn(project_viewer.id, roles)          # project viewer doesn't get in

    def test_is_idempotent(self):
        User = get_user_model()
        owner = User.objects.create_user(username="mig2_owner", password="p", email="mig2@x.com")
        project = Project.objects.create(name="Mig Project 2", created_by=owner)
        ProjectMembership.objects.create(
            project=project, user=owner, role=ProjectMembership.RoleChoices.OWNER
        )
        today = timezone.now().date()
        labeling = Labeling.objects.create(
            project=project, title="Mig Labeling 2", created_by=owner,
            start_date=today, final_date=today,
        )

        self._run()
        self._run()

        self.assertEqual(LabelingMembership.objects.filter(labeling=labeling).count(), 1)


class EditDashboardFolderFilterTest(TestCase):
    """Folders in /labelings_manage: `project` opens one, `ungrouped` returns the rest."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="folder_admin", password="pass123", email="folder@example.com", is_staff=True
        )
        self.my_project = Project.objects.create(name="Mine", created_by=self.user)
        ProjectMembership.objects.create(project=self.my_project, user=self.user, role="owner")
        # A project the user isn't a member of: it doesn't become a folder on
        # screen, even if they administer a labeling inside it (permission
        # lives on the labeling).
        self.other_project = Project.objects.create(name="Theirs", created_by=self.user)

        self.in_folder = self._labeling("In folder", self.my_project)
        self.no_project = self._labeling("No project", None)
        self.foreign_project = self._labeling("Foreign project", self.other_project)

    def _labeling(self, title, project):
        labeling = Labeling.objects.create(
            project=project,
            title=title,
            created_by=self.user,
            start_date=timezone.now().date(),
            final_date=timezone.now().date(),
        )
        LabelingMembership.objects.create(labeling=labeling, user=self.user, role="owner")
        return labeling

    def _titles(self, **params):
        client = APIClient()
        client.force_authenticate(self.user)
        response = client.get(reverse("labelings-editdashboard"), params)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return {row["labeling_name"] for row in response.data["results"]}

    def test_without_filters_returns_everything_editable(self):
        self.assertEqual(
            self._titles(), {"In folder", "No project", "Foreign project"}
        )

    def test_ungrouped_returns_only_labelings_without_a_visible_folder(self):
        self.assertEqual(self._titles(ungrouped="true"), {"No project", "Foreign project"})

    def test_project_filter_returns_only_that_folder(self):
        self.assertEqual(self._titles(project=self.my_project.id), {"In folder"})

    def test_ungrouped_row_reports_null_project_name(self):
        client = APIClient()
        client.force_authenticate(self.user)
        response = client.get(reverse("labelings-editdashboard"), {"project": ""})
        rows = {row["labeling_name"]: row["project_name"] for row in response.data["results"]}
        self.assertIsNone(rows["No project"])


class ReliabilityMetricsTest(TestCase):
    """Reference values from published worked examples, not from our own output."""

    # Krippendorff's canonical 3-coder / 15-unit example: alpha = .691 / .811 / .807
    GRID = (
        "*  *  *  *  *  3  4  1  2  1  1  3  3  *  3",
        "1  *  2  1  3  3  4  3  *  *  *  *  *  *  *",
        "*  *  2  1  3  4  4  *  2  1  1  3  3  *  4",
    )

    # Fleiss (1971): 10 subjects rated by 14 raters into 5 categories, kappa = .210
    FLEISS_COUNTS = (
        (0, 0, 0, 0, 14), (0, 2, 6, 4, 2), (0, 0, 3, 5, 6), (0, 3, 9, 2, 0),
        (2, 2, 8, 1, 1), (7, 7, 0, 0, 0), (3, 2, 6, 3, 0), (2, 5, 3, 2, 2),
        (6, 5, 2, 1, 0), (0, 2, 2, 3, 7),
    )

    def krippendorff_units(self, numeric=False):
        rows = [row.split() for row in self.GRID]
        units = {}
        for unit in range(len(rows[0])):
            values = [row[unit] for row in rows if row[unit] != "*"]
            if values:
                units[unit] = [float(v) for v in values] if numeric else values
        return units

    def test_krippendorff_alpha_matches_published_values(self):
        self.assertAlmostEqual(
            metrics.krippendorff_alpha(self.krippendorff_units(), metrics.Distance.NOMINAL), 0.691, places=3
        )
        self.assertAlmostEqual(
            metrics.krippendorff_alpha(self.krippendorff_units(True), metrics.Distance.INTERVAL), 0.811, places=3
        )
        self.assertAlmostEqual(
            metrics.krippendorff_alpha(self.krippendorff_units(True), metrics.Distance.ORDINAL), 0.807, places=3
        )

    def test_fleiss_kappa_matches_published_value(self):
        units = {
            subject: [category for category, count in enumerate(row) for _ in range(count)]
            for subject, row in enumerate(self.FLEISS_COUNTS)
        }
        self.assertAlmostEqual(metrics.fleiss_kappa(units), 0.210, places=3)

    def test_fleiss_kappa_rejects_ragged_data(self):
        with self.assertRaises(ValueError):
            metrics.fleiss_kappa({1: ["a", "a"], 2: ["a", "b", "b"]})

    def test_perfect_agreement_is_one(self):
        units = {item: ["a", "a", "a"] for item in range(20)}
        self.assertEqual(metrics.krippendorff_alpha(units), 1.0)
        self.assertEqual(metrics.percent_agreement(units), 1.0)
        self.assertEqual(metrics.fleiss_kappa(units), 1.0)

    def test_kappa_paradox_high_observed_agreement_low_alpha(self):
        units = {item: ["yes", "yes"] for item in range(95)}
        units.update({95 + item: ["yes", "no"] for item in range(5)})
        self.assertAlmostEqual(metrics.percent_agreement(units), 0.95, places=3)
        self.assertLess(metrics.krippendorff_alpha(units), 0.1)

    def test_items_with_a_single_response_are_ignored(self):
        self.assertIsNone(metrics.krippendorff_alpha({1: ["a"], 2: ["b"]}))
        self.assertIsNone(metrics.percent_agreement({1: ["a"]}))

    def test_bootstrap_ci_brackets_the_estimate(self):
        units = self.krippendorff_units()
        low, high = metrics.bootstrap_ci(
            lambda u: metrics.krippendorff_alpha(u, metrics.Distance.NOMINAL), units, samples=200
        )
        self.assertLessEqual(low, metrics.krippendorff_alpha(units, metrics.Distance.NOMINAL))
        self.assertGreaterEqual(high, metrics.krippendorff_alpha(units, metrics.Distance.NOMINAL))


class LabelingReliabilityViewTest(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="reliability_owner", email="reliability-owner@example.com", password="pass123"
        )
        self.annotator_a = User.objects.create_user(
            username="reliability_a", email="reliability-a@example.com", password="pass123"
        )
        self.annotator_b = User.objects.create_user(
            username="reliability_b", email="reliability-b@example.com", password="pass123"
        )
        self.bot = User.objects.create_user(
            username="llm_tiebreak_bot", email="llm_tiebreak_bot@annotaise.local", password="pass123"
        )

        self.project = Project.objects.create(
            name="Reliability Project", description="", created_by=self.owner
        )
        ProjectMembership.objects.create(
            project=self.project, user=self.owner, role=ProjectMembership.RoleChoices.OWNER
        )
        self.labeling = Labeling.objects.create(
            project=self.project,
            title="Reliability Labeling",
            created_by=self.owner,
            start_date=timezone.now().date(),
            final_date=timezone.now().date(),
            users_per_item=2,
        )
        LabelingMembership.objects.create(
            labeling=self.labeling, user=self.owner, role=LabelingMembership.Role.OWNER
        )

        section = LabelingSection.objects.create(
            labeling=self.labeling, title="Main", order=1
        )
        self.question = LabelingElement.objects.create(
            labeling_section=section,
            order=1,
            text="Is it toxic?",
            question_type=LabelingElement.QuestionType.MULTIPLE_CHOICE,
        )
        for order, text in enumerate(["yes", "no"], start=1):
            MultipleChoiceItem.objects.create(
                labeling_element=self.question, text=text, value=False, order=order
            )
        # free text has no scale: it must not show up in the report at all
        LabelingElement.objects.create(
            labeling_section=section,
            order=2,
            text="Why?",
            question_type=LabelingElement.QuestionType.TEXT,
        )

        qid = str(self.question.id)
        # three items both annotators saw, agreeing on two of them
        for index, (first, second) in enumerate([("yes", "yes"), ("no", "no"), ("yes", "no")]):
            item = Item.objects.create(
                labeling=self.labeling, payload={}, row_index=index, status="pending"
            )
            Answer.objects.create(
                item=item, labeling=self.labeling, answered_by=self.annotator_a,
                answer_payload={qid: first},
            )
            Answer.objects.create(
                item=item, labeling=self.labeling, answered_by=self.annotator_b,
                answer_payload={qid: second},
            )

        # one item only A reached: no agreement information, must be excluded
        self.lonely_item = Item.objects.create(
            labeling=self.labeling, payload={}, row_index=3, status="pending"
        )
        Answer.objects.create(
            item=self.lonely_item, labeling=self.labeling, answered_by=self.annotator_a,
            answer_payload={qid: "yes"},
        )
        # the tiebreak bot answers like a user but is not a human annotator
        Answer.objects.create(
            item=self.lonely_item, labeling=self.labeling, answered_by=self.bot,
            answer_payload={qid: "yes"},
        )

        self.client = APIClient()
        self.url = f"/labelings/{self.labeling.id}/reliability/"

    def test_reports_the_three_coefficients_for_gradable_questions_only(self):
        self.client.force_authenticate(self.owner)
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["questions"]), 1)

        question = response.data["questions"][0]
        self.assertEqual(question["question_id"], self.question.id)
        self.assertEqual(question["scale"], metrics.Distance.NOMINAL)
        self.assertEqual(question["annotators"], 2)
        self.assertEqual(question["items_considered"], 3)
        self.assertEqual(question["excluded_items"], 1)
        self.assertFalse(question["has_unknown_options"])

        self.assertAlmostEqual(question["percent_agreement"]["value"], 2 / 3, places=6)
        self.assertIsNotNone(question["krippendorff_alpha"]["value"])
        self.assertEqual(question["fleiss_kappa"]["items_used"], 3)
        self.assertEqual(question["fleiss_kappa"]["ratings_per_item"], 2)
        for key in ("krippendorff_alpha", "percent_agreement", "fleiss_kappa"):
            self.assertIsNotNone(question[key]["ci_low"])
            self.assertIsNotNone(question[key]["ci_high"])

    def test_reports_numeric_alpha_with_confidence_intervals(self):
        self.client.force_authenticate(self.owner)
        ratings = [(1, 2), (3, 3), (5, 4), (9, 9)]
        for question_type, scale, expected in (
            (LabelingElement.QuestionType.NUMBER, metrics.Distance.INTERVAL, 5 / 6),
            (LabelingElement.QuestionType.RANGE, metrics.Distance.ORDINAL, 46 / 51),
        ):
            with self.subTest(scale=scale):
                self.question.question_type = question_type
                self.question.save(update_fields=["question_type"])
                for answer in Answer.objects.filter(labeling=self.labeling).select_related("item"):
                    rater = 0 if answer.answered_by_id == self.annotator_a.id else 1
                    answer.answer_payload = {str(self.question.id): ratings[answer.item.row_index][rater]}
                    answer.save(update_fields=["answer_payload"])

                response = self.client.get(self.url)
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                question = response.data["questions"][0]
                self.assertEqual(question["scale"], scale)
                self.assertEqual(question["items_considered"], 3)
                self.assertEqual(question["excluded_items"], 1)
                self.assertIsNone(question["fleiss_kappa"])
                estimate = question["krippendorff_alpha"]
                self.assertAlmostEqual(estimate["value"], expected, places=12)
                self.assertIsNotNone(estimate["ci_low"])
                self.assertIsNotNone(estimate["ci_high"])
                self.assertLessEqual(estimate["ci_low"], estimate["ci_high"])

    def test_llm_tiebreak_bot_does_not_count_as_an_annotator(self):
        self.client.force_authenticate(self.owner)
        question = self.client.get(self.url).data["questions"][0]

        # without the exclusion the bot would make the lonely item comparable
        self.assertEqual(question["items_considered"], 3)
        self.assertEqual(question["annotators"], 2)

    def test_labeling_without_overlap_reports_empty_estimates(self):
        Answer.objects.filter(labeling=self.labeling).exclude(
            answered_by=self.annotator_a
        ).delete()

        self.client.force_authenticate(self.owner)
        question = self.client.get(self.url).data["questions"][0]

        self.assertEqual(question["items_considered"], 0)
        self.assertIsNone(question["krippendorff_alpha"]["value"])
        self.assertIsNone(question["percent_agreement"]["value"])
        self.assertIsNone(question["fleiss_kappa"])


class DependsOnViewSetTest(TestCase):
    """The dependency graph must stay acyclic and admin/owner-only."""

    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(
            username="dep_owner", password="pass123", email="dep-owner@example.com",
            account_type="admin",
        )
        self.annotator = User.objects.create_user(
            username="dep_annotator", password="pass123", email="dep-annotator@example.com",
            account_type="admin",
        )
        self.outsider = User.objects.create_user(
            username="dep_outsider", password="pass123", email="dep-outsider@example.com",
            account_type="admin",
        )
        self.project = Project.objects.create(
            name="Dep Project", description="", created_by=self.owner
        )
        self.a, self.b, self.c = [
            Labeling.objects.create(
                project=self.project,
                title=title,
                created_by=self.owner,
                start_date=timezone.now().date(),
                final_date=timezone.now().date(),
            )
            for title in ("A", "B", "C")
        ]
        for labeling in (self.a, self.b, self.c):
            LabelingMembership.objects.create(labeling=labeling, user=self.owner, role="owner")
            LabelingMembership.objects.create(
                labeling=labeling, user=self.annotator, role="annotator"
            )

        self.client = APIClient()
        self.url = reverse("labeling-dependencies-list")

    def detail_url(self, relation):
        return reverse("labeling-dependencies-detail", args=[relation.id])

    def test_owner_creates_dependency(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(self.url, {"labeling": self.a.id, "depends_on": self.b.id})
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(DependsOn.objects.filter(labeling=self.a, depends_on=self.b).exists())

    def test_rejects_self_dependency(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(self.url, {"labeling": self.a.id, "depends_on": self.a.id})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_rejects_indirect_cycle(self):
        """A -> B -> C already exists; C -> A would close the loop."""
        DependsOn.objects.create(labeling=self.a, depends_on=self.b)
        DependsOn.objects.create(labeling=self.b, depends_on=self.c)

        self.client.force_authenticate(self.owner)
        response = self.client.post(self.url, {"labeling": self.c.id, "depends_on": self.a.id})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(DependsOn.objects.filter(labeling=self.c, depends_on=self.a).exists())

    def test_rejects_duplicate(self):
        DependsOn.objects.create(labeling=self.a, depends_on=self.b)
        self.client.force_authenticate(self.owner)
        response = self.client.post(self.url, {"labeling": self.a.id, "depends_on": self.b.id})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_annotator_cannot_create_or_delete(self):
        relation = DependsOn.objects.create(labeling=self.a, depends_on=self.b)
        self.client.force_authenticate(self.annotator)

        self.assertEqual(
            self.client.post(
                self.url, {"labeling": self.a.id, "depends_on": self.c.id}
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        # 404, not 403: get_queryset already hides rows the user can't edit,
        # so the endpoint doesn't leak that the relation exists.
        self.assertEqual(
            self.client.delete(self.detail_url(relation)).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_outsider_cannot_create_on_someone_elses_labeling(self):
        """The labeling comes from the payload now: the permission has to read it there."""
        self.client.force_authenticate(self.outsider)
        response = self.client.post(self.url, {"labeling": self.a.id, "depends_on": self.b.id})
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(DependsOn.objects.exists())

    def test_list_is_scoped_to_editable_labelings_and_filters_by_labeling(self):
        relation = DependsOn.objects.create(labeling=self.a, depends_on=self.b)
        other = DependsOn.objects.create(labeling=self.c, depends_on=self.b)

        self.client.force_authenticate(self.owner)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            sorted(row["id"] for row in response.data), sorted([relation.id, other.id])
        )

        filtered = self.client.get(self.url, {"labeling": self.a.id})
        self.assertEqual([row["id"] for row in filtered.data], [relation.id])

        self.client.force_authenticate(self.annotator)
        self.assertEqual(self.client.get(self.url).data, [])

    def test_moving_a_dependency_is_not_routed(self):
        """Repointing an edge is delete + create, so PATCH never reaches the viewset."""
        relation = DependsOn.objects.create(labeling=self.a, depends_on=self.b)
        self.client.force_authenticate(self.owner)
        response = self.client.patch(self.detail_url(relation), {"depends_on": self.c.id})
        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        relation.refresh_from_db()
        self.assertEqual(relation.depends_on, self.b)

    def test_owner_deletes(self):
        relation = DependsOn.objects.create(labeling=self.a, depends_on=self.b)
        self.client.force_authenticate(self.owner)
        self.assertEqual(
            self.client.delete(self.detail_url(relation)).status_code,
            status.HTTP_204_NO_CONTENT,
        )
        self.assertFalse(DependsOn.objects.filter(pk=relation.pk).exists())
