from django.conf import settings
from django.db import models


class Advocate(models.Model):

    # Existing directory entries remain unlinked until an administrator or
    # advocate account explicitly associates them with a verified user.
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='advocate_listing',
    )

    SENIORITY_CHOICES = [
        ('Junior', 'Junior Advocate'),
        ('Senior', 'Senior Advocate'),
    ]

    PRACTICE_CHOICES = [
        ('Criminal Law', 'Criminal Law'),
        ('Family Law', 'Family Law'),
        ('Property Disputes', 'Property Disputes'),
        ('Civil Law', 'Civil Law'),
        ('Corporate Law', 'Corporate Law'),
        ('Women Rights', 'Women Rights'),
    ]

    name = models.CharField(max_length=100)

    district = models.CharField(max_length=100)

    city = models.CharField(max_length=100)

    practice_area = models.CharField(
        max_length=100,
        choices=PRACTICE_CHOICES
    )

    experience = models.PositiveIntegerField()

    seniority = models.CharField(
        max_length=20,
        choices=SENIORITY_CHOICES
    )

    phone = models.CharField(max_length=16)

    email = models.EmailField()

    description = models.TextField()

    def __str__(self):
        return self.name
