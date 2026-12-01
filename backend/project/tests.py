from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient
from django.utils import timezone

from .models import Project, ProjectMembership
from .serializers import ProjectSerializer, ProjectMembershipSerializer
from labeling.models import Labeling, LabelingElement, LabelingMembership, LabelingSection
from item.models import Item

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

class ProjectSerializerTest(BaseSerializerTest):
    def test_serialization_success(self):
        serializer = ProjectSerializer(self.project)
        self.assertEqual(serializer.data['name'], "Test Project")
        self.assertEqual(serializer.data['description'], "Test Description")
        self.assertEqual(serializer.data['created_by'], self.user.id)

    def test_deserialization_success(self):
        payload = {
            "id": 999,  # attempt to override the read-only id
            "name": "New Project",
            "description": "New Description",
        }
        serializer = ProjectSerializer(data=payload)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        obj = serializer.save(created_by=self.user)
        self.assertNotEqual(obj.id, 999)
        self.assertEqual(obj.created_by_id, self.user.id)

    def test_deserialization_failure(self):
        bad_payload = {
            # name is required
            "description": "Test"
        }
        serializer = ProjectSerializer(data=bad_payload)
        self.assertFalse(serializer.is_valid())
        self.assertIn("name", serializer.errors)


class ProjectMembershipSerializerTest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(username="owner", password="pass123", email="owner@example.com")
        self.member = User.objects.create_user(username="member", password="pass123", email="member@example.com")
        self.project = Project.objects.create(
            name="Membership Project",
            description="Test Desc",
            created_by=self.owner,
        )
        self.membership = ProjectMembership.objects.create(
            project=self.project,
            user=self.owner,
            role=ProjectMembership.RoleChoices.OWNER,
        )

    def test_serialization_returns_expected_fields(self):
        serializer = ProjectMembershipSerializer(self.membership)
        self.assertEqual(serializer.data["project"], self.project.id)
        self.assertEqual(serializer.data["user"], self.owner.id)
        self.assertEqual(serializer.data["role"], ProjectMembership.RoleChoices.OWNER)
        self.assertIn("joined_at", serializer.data)

    def test_deserialization_creates_membership(self):
        payload = {
            "project": self.project.id,
            "user": self.member.id,
            "role": ProjectMembership.RoleChoices.CONTRIBUTOR,
            "joined_at": "2000-01-01T00:00:00Z",  # ignored, read-only
        }
        serializer = ProjectMembershipSerializer(data=payload)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        membership = serializer.save()
        self.assertEqual(membership.user, self.member)
        self.assertEqual(membership.role, ProjectMembership.RoleChoices.CONTRIBUTOR)
        self.assertNotEqual(
            membership.joined_at.isoformat(), "2000-01-01T00:00:00+00:00"
        )


class ProjectViewSetTest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner_admin = User.objects.create_user(username="proj_owner_admin", password="pass123", email="owner@example.com")
        self.owner_admin.account_type = "admin"; self.owner_admin.save()

        self.contributor_admin = User.objects.create_user(
            username="proj_contrib_admin", password="pass123", email="contrib@example.com"
        )
        self.contributor_admin.account_type = "admin"; self.contributor_admin.save()

        self.viewer_admin = User.objects.create_user(
            username="proj_viewer_admin", password="pass123", email="viewer@example.com"
        )
        self.viewer_admin.account_type = "admin"; self.viewer_admin.save()

        self.outsider_admin = User.objects.create_user(
            username="proj_outsider_admin", password="pass123", email="outsider@example.com"
        )
        self.outsider_admin.account_type = "admin"; self.outsider_admin.save()

        self.owner_standard = User.objects.create_user(
            username="proj_owner_standard", password="pass123", email="owner-standard@example.com"
        )
        self.contributor_standard = User.objects.create_user(
            username="proj_contrib_standard", password="pass123", email="contrib-standard@example.com"
        )

        self.project_owned = Project.objects.create(
            name="Owned",
            description="Owned desc",
            created_by=self.owner_admin,
        )
        ProjectMembership.objects.create(
            project=self.project_owned,
            user=self.owner_admin,
            role=ProjectMembership.RoleChoices.OWNER,
        )
        ProjectMembership.objects.create(
            project=self.project_owned,
            user=self.contributor_admin,
            role=ProjectMembership.RoleChoices.CONTRIBUTOR,
        )
        ProjectMembership.objects.create(
            project=self.project_owned,
            user=self.viewer_admin,
            role=ProjectMembership.RoleChoices.VIEWER,
        )
        ProjectMembership.objects.create(
            project=self.project_owned,
            user=self.owner_standard,
            role=ProjectMembership.RoleChoices.OWNER,
        )
        ProjectMembership.objects.create(
            project=self.project_owned,
            user=self.contributor_standard,
            role=ProjectMembership.RoleChoices.CONTRIBUTOR,
        )

        self.client = APIClient()
        self.projects_url = reverse("projects-list")
        self.project_detail_url = reverse("projects-detail", args=[self.project_owned.id])

    def test_admin_member_lists_projects(self):
        self.client.force_authenticate(self.owner_admin)
        response = self.client.get(self.projects_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["id"], self.project_owned.id)

    def test_admin_non_member_gets_empty_list(self):
        self.client.force_authenticate(self.outsider_admin)
        response = self.client.get(self.projects_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, [])

    def test_non_admin_member_cannot_list_projects(self):
        self.client.force_authenticate(self.owner_standard)
        response = self.client.get(self.projects_url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_can_create_project_and_becomes_owner(self):
        self.client.force_authenticate(self.contributor_admin)
        payload = {"name": "API Created", "description": "via test"}
        response = self.client.post(self.projects_url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        project = Project.objects.get(id=response.data["id"])
        self.assertEqual(project.created_by, self.contributor_admin)
        self.assertTrue(
            ProjectMembership.objects.filter(
                project=project, user=self.contributor_admin, role=ProjectMembership.RoleChoices.OWNER
            ).exists()
        )

    def test_non_admin_cannot_create_project(self):
        self.client.force_authenticate(self.owner_standard)
        payload = {"name": "Standard Attempt", "description": "should fail"}
        response = self.client.post(self.projects_url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Project.objects.filter(name="Standard Attempt").exists())

    def test_admin_owner_can_update_project(self):
        self.client.force_authenticate(self.owner_admin)
        response = self.client.patch(self.project_detail_url, {"name": "Updated"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.project_owned.refresh_from_db()
        self.assertEqual(self.project_owned.name, "Updated")

    def test_admin_contributor_cannot_update_project(self):
        self.client.force_authenticate(self.contributor_admin)
        response = self.client.patch(self.project_detail_url, {"name": "Blocked"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.project_owned.refresh_from_db()
        self.assertNotEqual(self.project_owned.name, "Blocked")

    def test_admin_viewer_cannot_update_project(self):
        self.client.force_authenticate(self.viewer_admin)
        response = self.client.patch(self.project_detail_url, {"name": "Viewer Blocked"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.project_owned.refresh_from_db()
        self.assertNotEqual(self.project_owned.name, "Viewer Blocked")

    def test_admin_non_member_cannot_update_project(self):
        self.client.force_authenticate(self.outsider_admin)
        response = self.client.patch(self.project_detail_url, {"name": "Outsider Blocked"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.project_owned.refresh_from_db()
        self.assertNotEqual(self.project_owned.name, "Outsider Blocked")

    def test_non_admin_owner_cannot_update_project(self):
        self.client.force_authenticate(self.owner_standard)
        response = self.client.patch(self.project_detail_url, {"name": "Standard Blocked"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.project_owned.refresh_from_db()
        self.assertNotEqual(self.project_owned.name, "Standard Blocked")

    def test_admin_owner_can_delete_project(self):
        self.client.force_authenticate(self.owner_admin)
        response = self.client.delete(self.project_detail_url)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Project.objects.filter(id=self.project_owned.id).exists())

    def test_admin_non_member_cannot_delete_project(self):
        self.client.force_authenticate(self.outsider_admin)
        response = self.client.delete(self.project_detail_url)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertTrue(Project.objects.filter(id=self.project_owned.id).exists())

    def test_admin_contributor_cannot_delete_project(self):
        self.client.force_authenticate(self.contributor_admin)
        response = self.client.delete(self.project_detail_url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(Project.objects.filter(id=self.project_owned.id).exists())

    def test_non_admin_owner_cannot_delete_project(self):
        self.client.force_authenticate(self.owner_standard)
        response = self.client.delete(self.project_detail_url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(Project.objects.filter(id=self.project_owned.id).exists())


class ProjectMembershipViewSetTest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner_admin = User.objects.create_user(username="membership_owner_admin", password="pass123", email="owner@example.com")
        self.owner_admin.account_type = "admin"; self.owner_admin.save()

        self.contributor_admin = User.objects.create_user(
            username="membership_contrib_admin", password="pass123", email="contrib@example.com"
        )
        self.contributor_admin.account_type = "admin"; self.contributor_admin.save()

        self.viewer_admin = User.objects.create_user(
            username="membership_viewer_admin", password="pass123", email="viewer@example.com"
        )
        self.viewer_admin.account_type = "admin"; self.viewer_admin.save()

        self.owner_standard = User.objects.create_user(
            username="membership_owner_standard", password="pass123", email="owner-standard@example.com"
        )
        self.outsider_admin = User.objects.create_user(
            username="membership_outsider_admin", password="pass123", email="outsider@example.com"
        )
        self.outsider_admin.account_type = "admin"; self.outsider_admin.save()

        self.project_one = Project.objects.create(
            name="Project One",
            description="First",
            created_by=self.owner_admin,
        )
        self.project_two = Project.objects.create(
            name="Project Two",
            description="Second",
            created_by=self.owner_admin,
        )

        self.owner_membership_one = ProjectMembership.objects.create(
            project=self.project_one,
            user=self.owner_admin,
            role=ProjectMembership.RoleChoices.OWNER,
        )
        self.owner_membership_two = ProjectMembership.objects.create(
            project=self.project_two,
            user=self.owner_admin,
            role=ProjectMembership.RoleChoices.OWNER,
        )
        self.contributor_membership = ProjectMembership.objects.create(
            project=self.project_one,
            user=self.contributor_admin,
            role=ProjectMembership.RoleChoices.CONTRIBUTOR,
        )
        self.viewer_membership = ProjectMembership.objects.create(
            project=self.project_one,
            user=self.viewer_admin,
            role=ProjectMembership.RoleChoices.VIEWER,
        )
        self.owner_standard_membership = ProjectMembership.objects.create(
            project=self.project_one,
            user=self.owner_standard,
            role=ProjectMembership.RoleChoices.OWNER,
        )
        self.outsider_admin_membership = ProjectMembership.objects.create(
            project=self.project_two,
            user=self.outsider_admin,
            role=ProjectMembership.RoleChoices.CONTRIBUTOR,
        )

        self.new_user = User.objects.create_user(
            username="membership_new", password="pass123", email="new@example.com"
        )

        self.client = APIClient()
        self.memberships_url = reverse("project-memberships-list")

    def test_admin_owner_lists_every_membership_in_owned_projects(self):
        self.client.force_authenticate(self.owner_admin)
        # This test is about permission scoping, not pagination: request a page
        # large enough to fit everything in one response, otherwise the test
        # ends up depending on the cursor's default page_size.
        response = self.client.get(self.memberships_url, {"page_size": 100})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        results = response.data["results"]
        project_ids = {item["project"] for item in results}
        self.assertEqual(project_ids, {self.project_one.id, self.project_two.id})
        expected_count = ProjectMembership.objects.filter(
            project__in=[self.project_one, self.project_two]
        ).count()
        self.assertEqual(len(results), expected_count)
        self.assertEqual(response.data["count"], expected_count)


    def test_admin_owner_can_create_membership(self):
        self.client.force_authenticate(self.owner_admin)
        payload = {
            "project": self.project_one.id,
            "user": self.new_user.id,
            "role": ProjectMembership.RoleChoices.VIEWER,
        }
        response = self.client.post(self.memberships_url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(
            ProjectMembership.objects.filter(
                project=self.project_one, user=self.new_user
            ).exists()
        )

    def test_admin_contributor_cannot_create_membership(self):
        self.client.force_authenticate(self.contributor_admin)
        payload = {
            "project": self.project_one.id,
            "user": self.new_user.id,
            "role": ProjectMembership.RoleChoices.VIEWER,
        }
        response = self.client.post(self.memberships_url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(
            ProjectMembership.objects.filter(
                project=self.project_one, user=self.new_user
            ).exists()
        )

    def test_admin_outsider_cannot_create_membership(self):
        self.client.force_authenticate(self.outsider_admin)
        payload = {
            "project": self.project_one.id,
            "user": self.new_user.id,
            "role": ProjectMembership.RoleChoices.VIEWER,
        }
        response = self.client.post(self.memberships_url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(
            ProjectMembership.objects.filter(
                project=self.project_one, user=self.new_user
            ).exists()
        )

    def test_non_admin_owner_cannot_create_membership(self):
        self.client.force_authenticate(self.owner_standard)
        payload = {
            "project": self.project_one.id,
            "user": self.new_user.id,
            "role": ProjectMembership.RoleChoices.VIEWER,
        }
        response = self.client.post(self.memberships_url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(
            ProjectMembership.objects.filter(
                project=self.project_one, user=self.new_user
            ).exists()
        )


class ProjectDashboardTest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_user(
            username="dash_admin", password="pass123", email="dash_admin@example.com", account_type="admin"
        )
        self.annotator = User.objects.create_user(username="dash_annotator", password="pass123", email="dash_annotator@example.com")
        self.bot = User.objects.create_user(
            username="llm_tiebreak_bot", password="pass123", email="llm_tiebreak_bot@annotaise.local"
        )

        self.project = Project.objects.create(name="Clareza de commits", description="mensagens", created_by=self.admin)
        self.other_project = Project.objects.create(name="Outro", description="nada a ver", created_by=self.admin)
        for project in (self.project, self.other_project):
            ProjectMembership.objects.create(project=project, user=self.admin, role=ProjectMembership.RoleChoices.OWNER)

        today = timezone.now().date()
        self.labeling = Labeling.objects.create(
            project=self.project, title="Rotulacao", created_by=self.admin, start_date=today, final_date=today
        )
        for user in (self.admin, self.annotator, self.bot):
            LabelingMembership.objects.create(labeling=self.labeling, user=user)
        for row_index, item_status in enumerate(["finished", "finished", "pending", "in_progress"]):
            Item.objects.create(labeling=self.labeling, payload={}, row_index=row_index, status=item_status)

        self.client = APIClient()
        self.client.force_authenticate(self.admin)
        self.dashboard_url = reverse("projects-dashboard")

    def _row(self, response, project):
        return next(row for row in response.data["results"] if row["id"] == project.id)

    def test_dashboard_counts_items_and_labeling_members_per_project(self):
        response = self.client.get(self.dashboard_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        row = self._row(response, self.project)
        self.assertEqual(row["name"], "Clareza de commits")
        self.assertEqual(row["labeling_users"], 3)
        self.assertEqual(row["finished_labelings"], 2)
        self.assertEqual(row["pending_labelings"], 1)
        self.assertEqual(row["late_labelings"], 0)

        empty_row = self._row(response, self.other_project)
        self.assertEqual(
            [empty_row["labeling_users"], empty_row["finished_labelings"], empty_row["pending_labelings"]],
            [0, 0, 0],
        )

    def test_dashboard_search_matches_name_or_description(self):
        by_name = self.client.get(self.dashboard_url, {"search": "commits"})
        by_description = self.client.get(self.dashboard_url, {"search": "nada a ver"})

        self.assertEqual([row["id"] for row in by_name.data["results"]], [self.project.id])
        self.assertEqual([row["id"] for row in by_description.data["results"]], [self.other_project.id])

    def test_dashboard_lists_only_projects_the_user_is_member_of(self):
        outsider = get_user_model().objects.create_user(
            username="dash_outsider", password="pass123", email="dash_outsider@example.com", account_type="admin"
        )
        self.client.force_authenticate(outsider)

        response = self.client.get(self.dashboard_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["results"], [])


class ProjectMembershipRulesTest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(
            username="rules_owner", password="pass123", email="rules_owner@example.com", account_type="admin"
        )
        self.second_owner = User.objects.create_user(
            username="rules_owner_2", password="pass123", email="rules_owner_2@example.com", account_type="admin"
        )
        self.bot = User.objects.create_user(
            username="llm_tiebreak_bot", password="pass123", email="llm_tiebreak_bot@annotaise.local"
        )
        self.project = Project.objects.create(name="Projeto", created_by=self.owner)
        self.owner_membership = ProjectMembership.objects.create(
            project=self.project, user=self.owner, role=ProjectMembership.RoleChoices.OWNER
        )
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def _detail_url(self, membership):
        return reverse("project-memberships-detail", args=[membership.id])

    def test_removing_the_last_owner_is_blocked(self):
        today = timezone.now().date()
        labeling = Labeling.objects.create(
            project=self.project, title="Continua no projeto", created_by=self.owner, start_date=today, final_date=today
        )

        response = self.client.delete(self._detail_url(self.owner_membership))

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["code"], "LAST_PROJECT_OWNER")
        self.assertTrue(Project.objects.filter(id=self.project.id).exists())
        self.assertTrue(ProjectMembership.objects.filter(id=self.owner_membership.id).exists())
        labeling.refresh_from_db()
        self.assertEqual(labeling.project, self.project)

    def test_demoting_the_last_owner_is_blocked(self):
        response = self.client.patch(
            self._detail_url(self.owner_membership),
            {"role": ProjectMembership.RoleChoices.VIEWER},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["code"], "LAST_PROJECT_OWNER")
        self.owner_membership.refresh_from_db()
        self.assertEqual(self.owner_membership.role, ProjectMembership.RoleChoices.OWNER)

    def test_demoting_an_owner_works_when_another_owner_remains(self):
        ProjectMembership.objects.create(
            project=self.project, user=self.second_owner, role=ProjectMembership.RoleChoices.OWNER
        )

        response = self.client.patch(
            self._detail_url(self.owner_membership),
            {"role": ProjectMembership.RoleChoices.VIEWER},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.owner_membership.refresh_from_db()
        self.assertEqual(self.owner_membership.role, ProjectMembership.RoleChoices.VIEWER)

    def test_removing_a_non_owner_member_works(self):
        viewer = ProjectMembership.objects.create(
            project=self.project, user=self.second_owner, role=ProjectMembership.RoleChoices.VIEWER
        )

        response = self.client.delete(self._detail_url(viewer))

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(ProjectMembership.objects.filter(id=viewer.id).exists())

    def test_removing_an_owner_keeps_the_project_when_another_owner_remains(self):
        ProjectMembership.objects.create(
            project=self.project, user=self.second_owner, role=ProjectMembership.RoleChoices.OWNER
        )

        response = self.client.delete(self._detail_url(self.owner_membership))

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertTrue(Project.objects.filter(id=self.project.id).exists())
        self.assertFalse(ProjectMembership.objects.filter(id=self.owner_membership.id).exists())

    def test_tiebreak_bot_cannot_be_added_as_member(self):
        response = self.client.post(
            reverse("project-memberships-list"),
            {"project": self.project.id, "user": self.bot.id, "role": ProjectMembership.RoleChoices.VIEWER},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(ProjectMembership.objects.filter(project=self.project, user=self.bot).exists())

    def test_tiebreak_bot_is_hidden_from_member_list(self):
        ProjectMembership.objects.create(project=self.project, user=self.bot, role=ProjectMembership.RoleChoices.VIEWER)

        response = self.client.get(reverse("project-memberships-list"), {"project": self.project.id})

        self.assertEqual([row["user"] for row in response.data["results"]], [self.owner.id])
