def test_root_redirects_to_the_web_app(client):
    response = client.get("/", follow_redirects=False)
    assert response.status_code in (302, 307)
    assert response.headers["location"] == "/app/"


def test_web_app_files_are_served(client):
    page = client.get("/app/")
    assert page.status_code == 200
    assert "SplitSmart" in page.text

    assert client.get("/app/app.js").status_code == 200
    assert client.get("/app/style.css").status_code == 200


def test_web_app_has_a_content_security_policy(client):
    response = client.get("/app/")
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert response.headers["x-content-type-options"] == "nosniff"


def test_api_docs_are_not_restricted_by_the_policy(client):
    # Swagger loads its scripts from a CDN, so the policy must not apply to /docs
    assert "content-security-policy" not in client.get("/docs").headers


def test_page_does_not_use_inline_scripts_or_styles(client):
    """The policy blocks inline code, so the page must not rely on it."""
    page = client.get("/app/").text
    assert "<script>" not in page
    assert "style=" not in page


def test_theme_script_and_font_are_served(client):
    assert client.get("/app/theme.js").status_code == 200
    font = client.get("/app/fonts/plus-jakarta-sans-latin-wght-normal.woff2")
    assert font.status_code == 200
    assert len(font.content) > 10_000  # a real font file, not an empty placeholder


def test_theme_script_runs_before_the_styles_are_applied(client):
    """Loading it first avoids a flash of the wrong (light or dark) theme."""
    page = client.get("/app/").text
    assert page.index("theme.js") < page.index("style.css")
