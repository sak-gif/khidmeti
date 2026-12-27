from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import User
from catalog.services import seed_catalog
from catalog.models import City, Moughataa, Profession
from profiles.models import ProviderProfile


class Command(BaseCommand):
    help = "Seed categories, cities, moughataas and demo users."

    @transaction.atomic
    def handle(self, *args, **options):
        seed_catalog()

        client, created = User.objects.get_or_create(
            phone="+22230000001",
            defaults={"name": "زبون تجريبي", "language": "ar", "mode": User.Mode.CLIENT},
        )
        if created or not client.has_usable_password():
            client.set_password("demo12345")
            client.save(update_fields=["password"])

        provider_user, created = User.objects.get_or_create(
            phone="+22230000002",
            defaults={
                "name": "مزوّد تجريبي",
                "language": "ar",
                "mode": User.Mode.PROVIDER,
            },
        )
        if created or not provider_user.has_usable_password():
            provider_user.set_password("demo12345")
            provider_user.save(update_fields=["password"])

        both_user, created = User.objects.get_or_create(
            phone="+22230000003",
            defaults={
                "name": "مستخدم تجريبي",
                "language": "ar",
                "mode": User.Mode.BOTH,
            },
        )
        if created or not both_user.has_usable_password():
            both_user.set_password("demo12345")
            both_user.save(update_fields=["password"])

        city = City.objects.get(slug="nouakchott")
        moughataa = Moughataa.objects.get(city=city, slug="tevragh-zeina")
        profile, _ = ProviderProfile.objects.get_or_create(
            user=provider_user,
            defaults={
                "bio": "مزوّد خدمات تجريبي في نواكشوط.",
                "experience_years": 5,
                "city": city,
                "moughataa": moughataa,
                "service_area": "نواكشوط",
                "starting_price": 500,
                "availability": ProviderProfile.Availability.AVAILABLE,
                "verification_status": ProviderProfile.VerificationStatus.VERIFIED,
            },
        )
        profile.professions.set(Profession.objects.filter(slug__in=["plumbing", "electricity"]))

        self.stdout.write(self.style.SUCCESS("Seed data created."))
