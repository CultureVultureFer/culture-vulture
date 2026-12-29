import json
import time
from unittest import mock
from urllib.parse import parse_qs, urlparse

from django.db import IntegrityError
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from joserfc import jwt
from joserfc.jwk import RSAKey

from events.models import Comment, Event

from .models import Organization, Role, User
from .oidc import google

FRONTEND = "http://localhost:5173"

ISSUER = "https://accounts.google.com"
CLIENT_ID = "test-client-id"
_KEY = RSAKey.generate_key(2048, parameters={"kid": "test", "use": "sig", "alg": "RS256"})
FAKE_METADATA = {
    "issuer": ISSUER,
    "authorization_endpoint": f"{ISSUER}/o/oauth2/v2/auth",
    "token_endpoint": "https://oauth2.googleapis.com/token",
    "jwks_uri": "https://www.googleapis.com/oauth2/v3/certs",
    "jwks": {"keys": [_KEY.as_dict(private=False)]},
    "_loaded_at": time.time(),
}


def make_id_token(nonce, **claims):
    now = int(time.time())
    payload = {
        "iss": ISSUER, "aud": CLIENT_ID, "iat": now, "exp": now + 300, "nonce": nonce,
        "sub": "google-sub-1", "email": "marko@gmail.com", "email_verified": True,
        "name": "Marko Marić", "given_name": "Marko", "family_name": "Marić",
        **claims,
    }
    return jwt.encode({"alg": "RS256", "kid": "test"}, payload, _KEY)


class FakeGoogleMixin(TestCase):
    def setUp(self):
        super().setUp()
        self._saved = (google.client_id, dict(google.server_metadata))
        google.client_id = CLIENT_ID
        google.server_metadata.clear()
        google.server_metadata.update(FAKE_METADATA)

    def tearDown(self):
        google.client_id = self._saved[0]
        google.server_metadata.clear()
        google.server_metadata.update(self._saved[1])
        super().tearDown()

    def google_flow(self, client=None, state=None, login_url="/api/auth/google/login/", **claims):
        client = client or self.client
        resp = client.get(login_url)
        self.assertEqual(resp.status_code, 302)
        params = parse_qs(urlparse(resp["Location"]).query)

        id_token = make_id_token(params["nonce"][0], **claims)
        sent = {}

        def fake_token_endpoint(**kwargs):
            sent.update(kwargs)
            return {"access_token": "ya29.test", "token_type": "Bearer", "expires_at": int(time.time()) + 3600,
                    "scope": "openid email profile", "id_token": id_token}

        with mock.patch.object(google, "fetch_access_token", side_effect=fake_token_endpoint):
            resp = client.get("/api/auth/google/callback/", {"code": "c0de", "state": state or params["state"][0]})
        return resp, sent, params


@override_settings(FRONTEND_URL=FRONTEND)
class GoogleLoginTests(FakeGoogleMixin, TestCase):
    def test_first_google_login_registers_user(self):
        resp, _, _ = self.google_flow()

        self.assertEqual(resp["Location"], FRONTEND + "/hello")

        user = User.objects.get()
        self.assertEqual(user.email, "marko@gmail.com")
        self.assertEqual(user.username, "Marko Marić")
        self.assertEqual(user.role.name, Role.USER)
        self.assertFalse(user.has_usable_password())

        me = self.client.get("/api/auth/me/").json()
        self.assertEqual(
            me,
            {"id": str(user.pk), "username": "Marko Marić", "email": "marko@gmail.com", "role": "USER", "organization": None},
        )

    def test_second_google_login_reuses_user(self):
        self.google_flow()
        self.client.post("/api/auth/logout/")
        self.google_flow(email="marko.novi@gmail.com")
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(User.objects.get().email, "marko@gmail.com")

    def test_superuser_email_is_not_auto_linked(self):
        User.objects.create_superuser(username="Admin", email="marko@gmail.com", password="Admin-Pass-123")
        resp, _, _ = self.google_flow()
        self.assertEqual(resp["Location"], FRONTEND + "/login?auth_error=email_exists")

    def test_unverified_email_rejected(self):
        resp, _, _ = self.google_flow(email_verified=False)
        self.assertEqual(resp["Location"], FRONTEND + "/login?auth_error=email_not_verified")
        self.assertFalse(User.objects.exists())

    def test_tampered_state_rejected(self):
        resp, _, _ = self.google_flow(state="podmetnuto")
        self.assertEqual(resp["Location"], FRONTEND + "/login?auth_error=oidc_error")
        self.assertFalse(User.objects.exists())


class SessionTests(TestCase):
    def test_me_anonymous(self):
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 403)

    def test_logout(self):
        user = User.objects.create_user(username="ana", email="ana@example.com", password=None)
        self.client.force_login(user)
        self.assertEqual(self.client.post("/api/auth/logout/").status_code, 204)
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 403)


class EditProfileTests(TestCase):
    """F-007: a user can edit their own profile."""

    URL = "/api/auth/me/"

    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user(username="Ana Anić", email="ana@gmail.com")
        self.other = User.objects.create_user(username="Marko Marić", email="marko@gmail.com")
        self.client.force_login(self.user)

    def patch(self, body, client=None, **kwargs):
        return (client or self.client).patch(self.URL, body, content_type="application/json", **kwargs)

    def test_user_changes_username(self):
        resp = self.patch({"username": "  Ana Horvat  "})

        self.assertEqual(resp.status_code, 200)
        expected = {
            "id": str(self.user.pk),
            "username": "Ana Horvat",
            "email": "ana@gmail.com",
            "role": "USER",
            "organization": None,
        }
        self.assertEqual(resp.json(), expected)
        self.assertEqual(self.client.get(self.URL).json(), expected)
        self.other.refresh_from_db()
        self.assertEqual(self.other.username, "Marko Marić")

    def test_only_username_can_be_changed(self):
        organization = Organization.objects.create(name="Klub Močvara")
        resp = self.patch(
            {
                "id": str(self.other.pk),
                "email": "nova@gmail.com",
                "role": "ADMIN",
                "organization": organization.name,
                "is_staff": True,
                "is_superuser": True,
            }
        )

        self.assertEqual(resp.status_code, 200)
        before = (self.user.pk, "Ana Anić", "ana@gmail.com", Role.USER, None, False, False)
        user = User.objects.get(pk=self.user.pk)
        after = (user.pk, user.username, user.email, user.role.name, user.organization, user.is_staff, user.is_superuser)
        self.assertEqual(after, before)

    def test_invalid_username(self):
        for name in ["", "   ", None, "<script>", "x" * 151, "Marko Marić", "MARKO marić"]:
            with self.subTest(name=name):
                resp = self.patch({"username": name})
                self.assertEqual(resp.status_code, 400)
                self.assertEqual(list(resp.json()), ["username"])
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "Ana Anić")

    def test_taken_username_message(self):
        for name in ["Marko Marić", "marko marić"]:
            self.assertEqual(self.patch({"username": name}).json(), {"username": ["This name is already taken."]})

    def test_username_taken_during_save(self):
        with mock.patch.object(User, "save", side_effect=IntegrityError):
            resp = self.patch({"username": "Ana Horvat"})
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json(), {"username": ["This name is already taken."]})

    def test_own_username_can_be_kept_or_recased(self):
        self.assertEqual(self.patch({"username": "Ana Anić"}).status_code, 200)
        self.assertEqual(self.patch({"username": "ana anić"}).json()["username"], "ana anić")

    def test_anonymous_cannot_edit(self):
        self.client.logout()
        self.assertEqual(self.patch({"username": "Haker"}).status_code, 403)

    def test_csrf_token_is_required(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(self.patch({"username": "Ana Horvat"}, client=client).status_code, 403)
        self.assertEqual(client.delete(self.URL).status_code, 403)

        client.get("/api/auth/csrf/")
        headers = {"X-CSRFToken": client.cookies["csrftoken"].value}
        self.assertEqual(self.patch({"username": "Ana Horvat"}, client=client, headers=headers).status_code, 200)


@override_settings(FRONTEND_URL=FRONTEND)
class DeleteProfileTests(FakeGoogleMixin, TestCase):
    """F-007: after deleting the profile the user cannot log in with that account."""

    URL = "/api/auth/me/"

    def test_deleted_user_is_logged_out_and_cannot_log_in_again(self):
        self.google_flow()
        self.assertEqual(self.client.delete(self.URL).status_code, 204)
        self.assertEqual(self.client.get(self.URL).status_code, 403)

        resp, _, _ = self.google_flow()
        self.assertEqual(resp["Location"], FRONTEND + "/login?auth_error=account_disabled")
        self.assertEqual(self.client.get(self.URL).status_code, 403)
        self.assertFalse(User.objects.get().is_active)

    def test_sessions_in_other_browsers_stop_working(self):
        self.google_flow()
        other_browser = Client()
        self.google_flow(client=other_browser)
        self.assertEqual(other_browser.get(self.URL).status_code, 200)

        self.client.delete(self.URL)
        self.assertEqual(other_browser.get(self.URL).status_code, 403)

    def test_edited_username_survives_next_login(self):
        self.google_flow()
        self.client.patch(self.URL, {"username": "Novi Marko"}, content_type="application/json")
        self.client.post("/api/auth/logout/")
        self.google_flow()
        self.assertEqual(self.client.get(self.URL).json()["username"], "Novi Marko")

    def test_organizer_with_events_and_comments_can_be_deleted(self):
        organization = Organization.objects.create(name="Klub Močvara")
        organizer = User.objects.create_user(
            username="Marko", email="marko@gmail.com", role=Role.get(Role.ORGANIZER), organization=organization
        )
        event = Event.objects.create(event_name="Koncert", organizer=organizer)
        Comment.objects.create(event=event, user=organizer, time=timezone.now(), rating=5)
        self.client.force_login(organizer)

        self.assertEqual(self.client.delete(self.URL).status_code, 204)
        # Published content and the shared organization stay.
        self.assertTrue(Event.objects.filter(pk=event.pk).exists())
        self.assertTrue(Comment.objects.filter(event=event).exists())
        self.assertTrue(Organization.objects.filter(pk=organization.pk).exists())

    def test_only_own_profile_is_deleted(self):
        other = User.objects.create_user(username="Ana", email="ana@gmail.com")
        self.google_flow()
        self.client.delete(self.URL)
        other.refresh_from_db()
        self.assertTrue(other.is_active)

    def test_admin_cannot_delete_account(self):
        admin = User.objects.create_superuser(username="Admin", email="admin@example.com", password="Admin-Pass-123")
        self.client.force_login(admin)
        resp = self.client.delete(self.URL)
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json(), {"detail": "Admin accounts cannot be deleted here."})
        admin.refresh_from_db()
        self.assertTrue(admin.is_active)

    def test_anonymous_cannot_delete(self):
        self.assertEqual(self.client.delete(self.URL).status_code, 403)


class OrganizationRegisterTests(TestCase):
    URL = "/api/auth/organization/register/"

    def register(self, body):
        data = body if isinstance(body, str) else json.dumps(body)
        return self.client.post(self.URL, data=data, content_type="application/json")

    def test_valid_name_is_stored_in_session(self):
        resp = self.register({"name": "  Klub Močvara  "})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"redirect": "/api/auth/organization/register/"})
        self.assertEqual(self.client.session["auth_intent"], "organization")
        self.assertEqual(self.client.session["pending_organization_name"], "Klub Močvara")
        self.assertFalse(Organization.objects.exists())

    def test_existing_organization_name_accepted(self):
        Organization.objects.create(name="Klub Močvara")
        resp = self.register({"name": "KLUB MOČVARA"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.client.session["pending_organization_name"], "KLUB MOČVARA")

    def test_missing_or_empty_name_rejected(self):
        resp = self.register({})
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json(), {"name": ["This field is required."]})

        for body in ({"name": ""}, {"name": "   "}):
            resp = self.register(body)
            self.assertEqual(resp.status_code, 400)
            self.assertEqual(resp.json(), {"name": ["This field may not be blank."]})

    def test_invalid_characters_rejected(self):
        resp = self.register({"name": "<script>"})
        self.assertEqual(resp.status_code, 400)
        self.assertIn("name", resp.json())
        self.assertNotIn("pending_organization_name", self.client.session)

    def test_too_long_name_rejected(self):
        resp = self.register({"name": "x" * 151})
        self.assertEqual(resp.status_code, 400)
        self.assertIn("name", resp.json())

    def test_invalid_json_rejected(self):
        resp = self.register("not json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("detail", resp.json())

        resp = self.register('["Klub"]')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json(), {"non_field_errors": ["Invalid data. Expected a dictionary, but got list."]})

    def test_logged_in_user_rejected(self):
        user = User.objects.create_user(username="ana", email="ana@example.com")
        self.client.force_login(user)
        resp = self.register({"name": "Klub Močvara"})
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json(), {"detail": "You already have an account."})

    def test_other_methods_not_allowed(self):
        self.assertEqual(self.client.put(self.URL).status_code, 405)


@override_settings(FRONTEND_URL=FRONTEND)
class OrganizerGoogleRegistrationTests(FakeGoogleMixin, TestCase):
    REGISTER_URL = "/api/auth/organization/register/"
    SECOND = {"sub": "google-sub-2", "email": "ivan@gmail.com", "name": "Ivan Ivić"}

    def register_name(self, name="Klub Močvara"):
        resp = self.client.post(self.REGISTER_URL, data=json.dumps({"name": name}), content_type="application/json")
        self.assertEqual(resp.status_code, 200)

    def organization_flow(self, **claims):
        return self.google_flow(login_url=self.REGISTER_URL, **claims)

    def assert_session_cleared(self):
        self.assertNotIn("auth_intent", self.client.session)
        self.assertNotIn("pending_organization_name", self.client.session)

    def test_new_name_creates_organization(self):
        self.register_name()
        resp, _, _ = self.organization_flow()

        self.assertEqual(resp["Location"], FRONTEND + "/hello")
        user = User.objects.get()
        self.assertEqual(user.email, "marko@gmail.com")
        self.assertEqual(user.username, "Marko Marić")
        self.assertEqual(user.role.name, Role.ORGANIZER)
        self.assertEqual(user.organization.name, "Klub Močvara")
        self.assertFalse(user.has_usable_password())
        self.assert_session_cleared()
        me = self.client.get("/api/auth/me/").json()
        self.assertEqual(me["role"], "ORGANIZER")
        self.assertEqual(me["organization"], "Klub Močvara")

    def test_existing_name_joins_organization(self):
        organization = Organization.objects.create(name="Klub Močvara")
        self.register_name("klub MOČVARA")
        resp, _, _ = self.organization_flow()

        self.assertEqual(resp["Location"], FRONTEND + "/hello")
        user = User.objects.get()
        self.assertEqual(user.role.name, Role.ORGANIZER)
        self.assertEqual(user.organization, organization)
        self.assertEqual(Organization.objects.count(), 1)
        organization.refresh_from_db()
        self.assertEqual(organization.name, "Klub Močvara")  # original spelling is kept

    def test_organization_can_have_many_organizers(self):
        self.register_name()
        self.organization_flow()
        self.client.post("/api/auth/logout/")

        self.register_name("Klub Močvara")
        self.organization_flow(**self.SECOND)

        organization = Organization.objects.get()
        self.assertEqual(
            set(organization.organizers.values_list("email", flat=True)),
            {"marko@gmail.com", "ivan@gmail.com"},
        )

    def test_organization_created_while_on_google_is_joined(self):
        self.register_name()
        organization = Organization.objects.create(name="KLUB MOČVARA")

        resp, _, _ = self.organization_flow()
        self.assertEqual(resp["Location"], FRONTEND + "/hello")
        self.assertEqual(User.objects.get().organization, organization)
        self.assertEqual(Organization.objects.count(), 1)

    def test_organizer_logs_in_with_normal_login(self):
        self.register_name()
        self.organization_flow()
        self.client.post("/api/auth/logout/")

        resp, _, _ = self.google_flow()
        self.assertEqual(resp["Location"], FRONTEND + "/hello")
        self.assertEqual(self.client.get("/api/auth/me/").json()["role"], "ORGANIZER")
        self.assertEqual(User.objects.count(), 1)

    def test_registration_google_step_without_name(self):
        resp = self.client.get(self.REGISTER_URL)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp["Location"], FRONTEND + "/login?auth_error=organization_not_registered")

    def test_existing_user_just_logs_in(self):
        self.google_flow()
        self.client.post("/api/auth/logout/")

        self.register_name()
        resp, _, _ = self.organization_flow()
        self.assertEqual(resp["Location"], FRONTEND + "/hello")
        user = User.objects.get()
        self.assertEqual(user.role.name, Role.USER)
        self.assertIsNone(user.organization)
        self.assertFalse(Organization.objects.exists())
        self.assertEqual(self.client.get("/api/auth/me/").json()["email"], "marko@gmail.com")
        self.assert_session_cleared()

    def test_existing_organizer_just_logs_in(self):
        self.register_name("Klub Močvara")
        self.organization_flow()
        self.client.post("/api/auth/logout/")

        self.register_name("Neki Drugi Klub")
        resp, _, _ = self.organization_flow()
        self.assertEqual(resp["Location"], FRONTEND + "/hello")
        self.assertEqual(User.objects.get().organization.name, "Klub Močvara")
        self.assertEqual(Organization.objects.count(), 1)

    def test_disabled_account_rejected(self):
        self.google_flow()
        self.client.post("/api/auth/logout/")
        User.objects.update(is_active=False)

        self.register_name()
        resp, _, _ = self.organization_flow()
        self.assertEqual(resp["Location"], FRONTEND + "/login?auth_error=account_disabled")
        self.assertFalse(Organization.objects.exists())

    def test_email_used_by_other_account_rejected(self):
        User.objects.create_superuser(username="Admin", email="marko@gmail.com", password="Admin-Pass-123")
        self.register_name()
        resp, _, _ = self.organization_flow()
        self.assertEqual(resp["Location"], FRONTEND + "/login?auth_error=email_exists")
        self.assertFalse(Organization.objects.exists())

    def test_unverified_email_rejected(self):
        self.register_name()
        resp, _, _ = self.organization_flow(email_verified=False)
        self.assertEqual(resp["Location"], FRONTEND + "/login?auth_error=email_not_verified")
        self.assertFalse(User.objects.exists())
        self.assertFalse(Organization.objects.exists())

    def test_normal_login_after_abandoned_registration(self):
        self.register_name()
        self.client.get(self.REGISTER_URL)  # user went to Google but never came back

        resp, _, _ = self.google_flow()
        self.assertEqual(resp["Location"], FRONTEND + "/hello")
        user = User.objects.get()
        self.assertEqual(user.role.name, Role.USER)
        self.assertIsNone(user.organization)
        self.assertFalse(Organization.objects.exists())
        self.assert_session_cleared()

    def test_registration_values_used_only_once(self):
        self.register_name()
        self.organization_flow(state="podmetnuto")  # failed attempt still clears the session
        self.assert_session_cleared()
        self.assertFalse(User.objects.exists())
