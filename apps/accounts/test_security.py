from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from axes.models import AccessAttempt
from django.utils import timezone
from datetime import timedelta

User = get_user_model()


class LoginSecurityTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username='security_test',
            password='TestPassword123!',
            role='student'
        )

    def test_successful_login(self):
        response = self.client.post('/login/', {
            'username': 'security_test',
            'password': 'TestPassword123!'
        })

        self.assertRedirects(response, '/student/')

    def test_brute_force_lockout(self):
        for _ in range(5):
            self.client.post('/login/', {
                'username': 'security_test',
                'password': 'wrong_password'
            })

        response = self.client.post('/login/', {
            'username': 'security_test',
            'password': 'TestPassword123!'
        })

        self.assertNotIn(
            '_auth_user_id',
            self.client.session
        )
        self.assertNotEqual(response.status_code, 302)

    def test_other_ip_not_blocked(self):
        for _ in range(5):
            self.client.post('/login/', {
                'username': 'security_test',
                'password': 'wrong_password'
            }, REMOTE_ADDR='192.168.1.10')

        other_client = Client()

        response = other_client.post('/login/', {
            'username': 'security_test',
            'password': 'TestPassword123!'
        }, REMOTE_ADDR='192.168.1.11')

        self.assertRedirects(response, '/student/')


    def test_login_without_csrf(self):
        client = Client(enforce_csrf_checks=True)

        response = client.post('/login/', {
            'username': 'security_test',
            'password': 'TestPassword123!'
        })

        self.assertEqual(response.status_code, 403)

    def test_login_with_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.get('/login/')

        token = client.cookies['csrftoken'].value

        response = client.post('/login/', {
            'username': 'security_test',
            'password': 'TestPassword123!',
            'csrfmiddlewaretoken': token
        })

        self.assertRedirects(response, '/student/')

    def test_logout_without_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)

        response = client.post('/logout/')

        self.assertEqual(response.status_code, 403)
        self.assertIn('_auth_user_id', client.session)

    def test_session_security(self):
        response = self.client.post('/login/', {
            'username': 'security_test',
            'password': 'TestPassword123!'
        })

        cookie = response.cookies['sessionid']

        self.assertTrue(cookie['httponly'])
        self.assertEqual(cookie['samesite'], 'Lax')
        self.assertEqual(
            self.client.session.get_expiry_age(), 14400
        )

    def test_session_expires_on_browser_close(self):
        self.client.force_login(self.user)

        self.assertTrue(
            self.client.session.get_expire_at_browser_close()
        )

    def test_logout_invalidates_session(self):
        self.client.force_login(self.user)
        self.client.post('/logout/')

        self.assertNotIn(
            '_auth_user_id',
            self.client.session
        )

        response = self.client.get('/student/')
        self.assertEqual(response.status_code,302)

    def test_success_resets_failures(self):
        for _ in range(4):
            self.client.post('/login/', {
                'username': 'security_test',
                'password': 'wrong_password'
            })

        response = self.client.post('/login/', {
            'username': 'security_test',
            'password': 'TestPassword123!'
        })

        self.assertRedirects(response, '/student/')

        self.assertFalse(
            AccessAttempt.objects.filter(
                username='security_test',
                failures_since_start__gt=0
            ).exists()
        )

    def test_lockout_expires(self):
        for _ in range(5):
            self.client.post('/login/', {
                'username': 'security_test',
                'password': 'wrong_password'
            })

        AccessAttempt.objects.filter(
            username='security_test'
        ).update(
            attempt_time=timezone.now() - timedelta(minutes=16)
        )

        response = self.client.post('/login/', {
            'username': 'security_test',
            'password': 'TestPassword123!'
        })

        self.assertRedirects(response, '/student/')