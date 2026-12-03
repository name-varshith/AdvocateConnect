from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from accounts.models import UserProfile
from .models import Advocate


class AdvocateDirectoryAndDashboardTests(TestCase):
    def setUp(self):
        self.client_user = get_user_model().objects.create_user(
            username='directory-client', password='safe-password',
            email='directory@example.com',
        )
        UserProfile.objects.create(
            user=self.client_user, role='client', phone='+919876543210',
            phone_verified=True,
        )
        self.advocate_user = get_user_model().objects.create_user(
            username='directory-advocate', password='safe-password',
            email='advocate@example.com', first_name='Asha', last_name='Rao',
        )
        UserProfile.objects.create(
            user=self.advocate_user, role='advocate', phone='+919876543211',
            phone_verified=True,
        )
        self.advocate = Advocate.objects.create(
            user=self.advocate_user, name='Asha Rao', district='Prakasam',
            city='Ongole', practice_area='Family Law', experience=8,
            seniority='Senior', phone='+919876543211',
            email='advocate@example.com', description='Family law counsel.',
        )

    def test_client_dashboard_filters_and_opens_public_profile(self):
        self.client.force_login(self.client_user)
        response = self.client.get(reverse('client_dashboard'), {
            'district': 'Prakasam', 'practice_area': 'Family Law',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Asha Rao')
        self.assertContains(response, 'not verified by this platform')

        response = self.client.get(reverse('advocate_detail', args=[self.advocate.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'not independently verified')

    def test_advocate_can_edit_only_their_linked_public_profile(self):
        self.client.force_login(self.advocate_user)
        response = self.client.post(reverse('advocate_dashboard'), {
            'name': 'Asha Rao', 'district': 'Prakasam', 'city': 'Ongole',
            'practice_area': 'Family Law', 'experience': '9',
            'seniority': 'Senior', 'phone': '+919876543211',
            'email': 'advocate@example.com', 'description': 'Updated profile.',
        })
        self.assertRedirects(response, reverse('advocate_dashboard'))
        self.advocate.refresh_from_db()
        self.assertEqual(self.advocate.experience, 9)
        self.assertEqual(self.advocate.user_id, self.advocate_user.pk)

    def test_advocate_can_create_a_public_profile(self):
        new_user = get_user_model().objects.create_user(
            username='new-advocate', password='safe-password',
            email='new.advocate@example.com', first_name='New',
        )
        UserProfile.objects.create(
            user=new_user, role='advocate', phone='+919876543212',
            phone_verified=True,
        )
        self.client.force_login(new_user)
        response = self.client.post(reverse('advocate_dashboard'), {
            'name': 'New Advocate', 'district': 'Guntur', 'city': 'Guntur',
            'practice_area': 'Civil Law', 'experience': '3',
            'seniority': 'Junior', 'phone': '+919876543212',
            'email': 'new.advocate@example.com', 'description': 'New profile.',
        })
        self.assertRedirects(response, reverse('advocate_dashboard'))
        record = Advocate.objects.get(user=new_user)
        self.assertEqual(record.name, 'New Advocate')

    def test_homepage_search_uses_server_side_filters(self):
        response = self.client.get(reverse('home'), {'city': 'Ongole'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Asha Rao')
