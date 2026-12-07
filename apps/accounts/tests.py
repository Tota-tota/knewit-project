from django.test import TestCase
from django.urls import reverse
from apps.accounts.models import User


class RoleLoginTests(TestCase):
    def setUp(self):
        for role in ["teacher", "student", "manager", "parent"]:
            User.objects.create_user(username=role, password="Test-pass-123", role=role)

    def login(self, username):
        return self.client.post(reverse("login"), {"username": username, "password": "Test-pass-123"})

    def test_redirect_by_role(self):
        for role in ["teacher", "student", "manager"]:
            response = self.login(role)
            self.assertRedirects(response, reverse(f"{role}_dashboard"))
            self.client.logout()

    def test_role_without_cabinet_stays_on_login(self):
        response = self.login("parent")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Кабинет для этой роли пока не готов")

    def test_wrong_role_is_forbidden(self):
        self.login("student")
        self.assertEqual(self.client.get(reverse("manager_dashboard")).status_code, 403)
        self.assertEqual(self.client.get(reverse("teacher_dashboard")).status_code, 403)

    def test_anonymous_is_sent_to_login(self):
        response = self.client.get(reverse("student_dashboard"))
        self.assertRedirects(response, reverse("login") + "?next=" + reverse("student_dashboard"))

    def test_password_is_hashed(self):
        user = User.objects.get(username="student")
        self.assertNotEqual(user.password, "Test-pass-123")
        self.assertTrue(user.password.startswith("pbkdf2_sha256$"))
