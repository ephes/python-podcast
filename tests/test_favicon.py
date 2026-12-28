from django.urls import reverse


def test_browsers_get_the_icon_they_ask_for_by_themselves(client):
    response = client.get(reverse("favicon"))
    assert response.status_code == 200
    assert response["Content-Type"] == "image/x-icon"
    assert b"".join(response.streaming_content).startswith(b"\x00\x00\x01\x00")
