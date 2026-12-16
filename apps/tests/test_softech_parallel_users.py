from django.test import SimpleTestCase

from apps.softech_parallel.users import NoSoftechUser, softech_user_code
from apps.users.models import ERPUser, StaffProfile


class SoftechUserCodeTests(SimpleTestCase):
    def test_returns_stripped_code(self):
        profile = StaffProfile(softech_user_id=' 57 ')
        self.assertEqual(softech_user_code(profile), '57')

    def test_blank_code_refused(self):
        for blank in ('', '   '):
            with self.subTest(blank=blank):
                profile = StaffProfile(softech_user_id=blank)
                with self.assertRaises(NoSoftechUser) as ctx:
                    softech_user_code(profile)
                self.assertIn('كود مستخدم سوفتك', str(ctx.exception))

    def test_inactive_erp_user_refused(self):
        profile = StaffProfile(
            softech_user_id='57',
            erp_user=ERPUser(username='inactive', is_active=False),
        )
        with self.assertRaises(NoSoftechUser):
            softech_user_code(profile)

    def test_no_erp_user_link_but_code_ok(self):
        profile = StaffProfile(softech_user_id='57', erp_user=None)
        self.assertEqual(softech_user_code(profile), '57')
