"""Nothing in an episode of the pp theme is wider than a phone."""

from pathlib import Path

import pytest

STYLE = Path(__file__).parents[2] / "python_podcast/static/css/pp/style.css"
LINK = "https://code.example.invalid/" + "0123456789abcdef" * 8
IMAGE = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='1110' height='740'/%3E"

# Excerpts of cast/pp/post_body.html and of the comments, which nest one list per answer.
PARTS = {
    "show_notes": f'<article><section class="block-overview"><ul><li><a href="#">{LINK}</a></li></ul>'
    "</section></article>",
    "image": f'<article><section class="block-image"><a href="#"><picture><img src="{IMAGE}" width="1110" height="740"'
    ' alt="Test"></picture></a></section></article>',
    "video": '<article><section class="block-embed"><iframe width="560" height="315" title="Test"></iframe></section>'
    "</article>",
    "comments": '<div class="comments">'
    + '<ul class="comment-list-wrapper"><li class="comment-wrapper">' * 4
    + f'<div class="comment-item"><h3>Test</h3><div class="comment-text"><p>Ja, das hier: {LINK}</p></div></div>'
    + "</li></ul>" * 4
    + "</div>",
}


@pytest.mark.e2e
@pytest.mark.parametrize("part", PARTS)
def test_episode_fits_a_phone(page, part):
    page.set_viewport_size({"width": 390, "height": 844})
    page.set_content(f'<!DOCTYPE html><html lang="de"><body><main>{PARTS[part]}</main></body></html>')
    page.add_style_tag(content=STYLE.read_text())

    assert page.evaluate("document.documentElement.scrollWidth") == 390


@pytest.mark.e2e
def test_smaller_image_keeps_its_ratio(page):
    page.set_viewport_size({"width": 390, "height": 844})
    page.set_content(f'<!DOCTYPE html><html lang="de"><body><main>{PARTS["image"]}</main></body></html>')
    page.add_style_tag(content=STYLE.read_text())

    box = page.locator("img").bounding_box()
    assert box["width"] / box["height"] == pytest.approx(1110 / 740, abs=0.02)
