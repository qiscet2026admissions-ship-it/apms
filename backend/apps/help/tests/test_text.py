from apps.help.text import render_body


def test_body_escapes_html_and_links_only_web_addresses():
    html = render_body("See <script>alert(1)</script>\n\nGuide: https://example.com/help.\n\n/projects/1")
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert 'href="https://example.com/help"' in html
    assert "/projects/1" in html
    assert 'href="/projects/1"' not in html
