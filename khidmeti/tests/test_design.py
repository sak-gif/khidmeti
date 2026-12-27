from django.template.loader import render_to_string
import pytest
from django.test import Client, RequestFactory
from django.urls import reverse
from django.utils import translation

from catalog.services import (
    get_home_copy,
    get_home_professions,
    get_how_it_works_text,
    get_top_providers,
)
from khidmeti.design_tokens import get_design_icons, get_design_tokens


@pytest.mark.django_db
def test_home_page_arabic_layout_and_order(client):
    response = client.get(reverse("home"))
    assert response.status_code == 200
    assert "home.html" in [template.name for template in response.templates]
    html = response.content.decode()

    assert 'dir="rtl"' in html
    assert "bootstrap.rtl.min.css" in html
    assert "khidmeti.css" in html
    assert "أي خدمة تحتاج اليوم؟" in html
    assert "نواكشوط، تفرغ زينة" in html
    assert "btn-main" in html
    assert "btn-lang" in html
    assert "bottom-bar" in html
    assert "lang-switch" in html

    professions = response.context["professions"]
    assert [p["label"] for p in professions] == [
        "سباكة",
        "كهرباء",
        "دهان",
        "نجارة",
        "تكييف",
        "ميكانيك",
        "خياطة",
        "تنظيف",
        "برمجة",
    ]
    assert all(p["icon"] for p in professions)
    assert html.count('class="profession-tile"') == 9
    assert "all-professions-link" in html
    assert 'name="q"' in html
    search_section = html[html.index('id="search"'):html.index('id="post-request"')]
    assert 'name="q"' in search_section
    assert "انشر طلبك" in html
    assert "انشر طلبك، ثم قارن العروض، ثم اختر مقدم الخدمة وقيّمه بعد انتهاء العمل." in html
    assert get_top_providers() == []

    positions = [
        html.index('id="professions"'),
        html.index('id="search"'),
        html.index('id="post-request"'),
        html.index('id="how-it-works"'),
        html.index('id="top-providers"'),
    ]
    assert positions == sorted(positions)


@pytest.mark.django_db
def test_style_guide_shows_tokens_and_components(client):
    response = client.get(reverse("style_guide"))
    assert response.status_code == 200
    assert "style_guide.html" in [template.name for template in response.templates]
    html = response.content.decode()
    for _, hex_value in get_design_tokens():
        assert hex_value in html
    assert "btn-main" in html
    assert "badge-verified" in html
    assert "alert-success" in html
    assert "empty-state" in html
    assert "profession-tile" in html
    assert len(get_design_icons()) == 20


@pytest.mark.django_db
def test_language_switch_to_french():
    client = Client()
    response = client.post(
        reverse("set_language"),
        {"language": "fr", "next": reverse("home")},
    )
    assert response.status_code == 302
    assert client.cookies["khidmeti_language"].value == "fr"

    french = client.get(reverse("home"))
    html = french.content.decode()
    assert 'dir="ltr"' in html
    assert "bootstrap.min.css" in html
    assert "bootstrap.rtl.min.css" not in html
    assert "Choisissez un métier" in html
    assert "Plomberie" in html
    assert "Programmation" in html
    assert "Publier votre demande" in html
    assert "Comment fonctionne Khidmeti ?" in html
    assert "Nouakchott, Tfrg Zina" in html
    assert 'name="language" value="ar"' in html

    style_guide = client.get(reverse("style_guide"))
    assert "Guide de style" in style_guide.content.decode()


@pytest.mark.django_db
def test_services_return_translated_labels():
    with translation.override("fr"):
        assert get_home_copy()["post_request"] == "Publier votre demande"
        assert get_home_professions()[0]["label"] == "Plomberie"
        assert "Publiez votre demande" in str(get_how_it_works_text())
    with translation.override("ar"):
        assert get_home_copy()["post_request"] == "انشر طلبك"
        assert get_home_professions()[0]["label"] == "سباكة"


def test_reusable_components_render():
    button = render_to_string(
        "components/buttons.html",
        {"button_label": "انشر طلبك", "button_variant": "main", "button_icon": "plus"},
    )
    assert 'class="btn btn-main"' in button
    assert '#icon-plus' in button

    badge = render_to_string(
        "components/badges.html",
        {"badge_text": "موثّق", "badge_type": "verified", "badge_icon": "shield"},
    )
    assert "badge-verified" in badge
    assert "موثّق" in badge

    alert = render_to_string(
        "components/alerts.html",
        {"alert_text": "تم الاستلام", "alert_type": "success"},
    )
    assert 'role="alert"' in alert
    assert "alert-success" in alert

    empty = render_to_string(
        "components/empty_state.html",
        {"empty_title": "لا توجد نتائج", "empty_text": "جرّب بحثاً آخر"},
    )
    assert "empty-state" in empty
    assert "لا توجد نتائج" in empty

    rf = RequestFactory()
    request = rf.get("/")
    form = render_to_string(
        "components/forms.html",
        {"form_method": "post", "form_placeholder": "بحث", "form_submit_label": "بحث"},
        request=request,
    )
    assert 'method="post"' in form
    assert "csrfmiddlewaretoken" in form

    card = render_to_string(
        "components/cards.html",
        {"card_title": "مزوّد", "card_text": "وصف", "card_icon": "user"},
    )
    assert "card-khidmeti" in card
    assert "#icon-user" in card
