from django.shortcuts import render
from django.urls import reverse

from catalog.services import (
    get_home_copy,
    get_home_professions,
    get_how_it_works_steps,
    get_top_providers,
)

from .design_tokens import get_design_icons, get_design_tokens


def home(request):
    return render(
        request,
        "home.html",
        {
            "professions": get_home_professions(),
            "steps": get_how_it_works_steps(),
            "top_providers": get_top_providers(),
            "copy": get_home_copy(),
        },
    )


def style_guide(request):
    return render(
        request,
        "style_guide.html",
        {
            "tokens": get_design_tokens(),
            "icons": get_design_icons(),
            "sample_professions": get_home_professions()[:3],
            "home_url": reverse("home"),
        },
    )
