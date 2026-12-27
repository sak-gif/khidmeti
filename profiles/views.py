from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from catalog.models import City, Profession
from .services import resolve_city, search_providers, toggle_favorite


def search_providers_view(request):
    params = {
        "user": request.user,
        "city": request.GET.get("city") or "",
        "profession": request.GET.get("profession") or "",
        "q": request.GET.get("q") or "",
        "moughataa": request.GET.get("moughataa") or "",
        "neighborhood": request.GET.get("neighborhood") or "",
        "min_rating": request.GET.get("min_rating") or "",
        "max_price": request.GET.get("max_price") or "",
        "availability": request.GET.get("availability") or "",
        "verified": request.GET.get("verified") or "",
        "sort": request.GET.get("sort") or "proximity",
    }
    context = search_providers(**params)
    context["selected"] = params
    context["professions"] = Profession.objects.filter(is_active=True).order_by("order", "name")
    context["cities"] = City.objects.filter(is_active=True).order_by("name")
    return render(request, "profiles/search.html", context)


@login_required
@require_POST
def toggle_favorite_view(request, provider_id):
    toggle_favorite(user=request.user, provider_id=provider_id)
    next_url = request.POST.get("next") or reverse("profiles:search")
    return redirect(next_url)
