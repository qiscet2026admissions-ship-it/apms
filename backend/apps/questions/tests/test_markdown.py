from apps.questions.markdown import render


def test_markdown_escapes_html_renders_code_and_external_links_only():
    html = render(
        "See <script>alert(1)</script>\n\n"
        "```\nprint('<b>')\n```\n\n"
        "[docs](https://example.com/a)\n\n"
        "Also https://example.com/b.\n\n"
        "/projects/1 and [batch](/projects/1) and [bad](javascript:alert(1))"
    )
    assert "<script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert '<pre class="q-code"><code>' in html and "print(" in html and "&lt;b&gt;" in html and "<b>" not in html
    assert 'href="https://example.com/a"' in html
    assert 'rel="noopener noreferrer"' in html
    assert 'href="https://example.com/b"' in html
    assert html.count('href="https://example.com/b"') == 1
    assert "/projects/1" in html
    assert 'href="/projects/1"' not in html
    assert 'href="javascript:alert(1)"' not in html
    assert "<img" not in render("![shot](https://example.com/a.png)")
