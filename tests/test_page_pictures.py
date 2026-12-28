"""Phones get the first pictures of a post from this site, see django-cast's cast.page_pictures."""

from django.urls import resolve, reverse


def test_first_pictures_of_a_post_come_from_this_site():
    for kind in ("picture", "poster"):
        address = reverse(f"cast_pictures:{kind}", args=[1, "signature", "a.webp"])
        assert address.startswith("/page-pictures/")
        assert resolve(address).view_name == f"cast_pictures:{kind}"
