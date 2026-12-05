"""
Tests for the auto-linkify of URLs in query results (GitHub issue #139).
"""

import os
import sys

import pytest
from django.template import Context, Template

tests_dir = os.path.dirname(__file__)
project_root = os.path.abspath(os.path.join(tests_dir, '..', '..'))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from myapp.utils.linkify import linkify_html, linkify_reportlab, split_links

BLANK_ATTRIBUTES = 'target="_blank" rel="noopener noreferrer"'


class TestSplitLinks:

    @pytest.mark.parametrize('text, expected', [
        ('Anna', [('Anna', None)]),
        ('', []),
        ('http://a.de/x?y=1', [('http://a.de/x?y=1', 'http://a.de/x?y=1')]),
        ('HTTPS://a.de', [('HTTPS://a.de', 'HTTPS://a.de')]),
        ('www.a.de/x', [('www.a.de/x', 'https://www.a.de/x')]),
        ('anna.b+c@schule.example.de', [('anna.b+c@schule.example.de', 'mailto:anna.b+c@schule.example.de')]),
        ('siehe https://a.de.', [('siehe ', None), ('https://a.de', 'https://a.de'), ('.', None)]),
        ('(www.a.de)!', [('(', None), ('www.a.de', 'https://www.a.de'), (')!', None)]),
        ('https://a.de und a@b.de', [
            ('https://a.de', 'https://a.de'), (' und ', None), ('a@b.de', 'mailto:a@b.de'),
        ]),
    ])
    def test_segments(self, text, expected):
        assert split_links(text) == expected

    def test_none_and_numbers_become_text(self):
        assert split_links(None) == []
        assert split_links(42) == [('42', None)]

    def test_javascript_scheme_is_never_linked(self):
        assert split_links('javascript:alert(1)') == [('javascript:alert(1)', None)]


class TestLinkifyHtml:

    def test_plain_text_is_escaped(self):
        assert linkify_html('<script>alert(1)</script>') == '&lt;script&gt;alert(1)&lt;/script&gt;'

    def test_none_gives_empty_string(self):
        assert linkify_html(None) == ''

    def test_link_has_target_and_rel(self):
        html = linkify_html('Mehr: https://a.de/x')
        assert html == f'Mehr: <a href="https://a.de/x" {BLANK_ATTRIBUTES}>https://a.de/x</a>'

    def test_www_link_uses_https(self):
        assert '<a href="https://www.a.de"' in linkify_html('www.a.de')

    def test_mailto_has_no_target(self):
        html = linkify_html('a@b.de')
        assert html == '<a href="mailto:a@b.de">a@b.de</a>'
        assert 'target' not in html

    def test_quotes_around_url_are_escaped(self):
        html = linkify_html('"https://a.de"')
        assert html == f'&quot;<a href="https://a.de" {BLANK_ATTRIBUTES}>https://a.de</a>&quot;'

    def test_html_inside_url_cannot_break_out(self):
        html = linkify_html('https://a.de/?q=a&b=<script>')
        assert '<script>' not in html
        assert 'href="https://a.de/?q=a&amp;b="' in html

    def test_javascript_is_not_linked(self):
        assert '<a' not in linkify_html('javascript:alert(1)')


class TestTemplateFilter:

    def test_filter_returns_link(self):
        template = Template('{% load extrafilters %}{{ cell|linkify }}')
        html = template.render(Context({'cell': 'https://a.de <b>'}))
        assert html == f'<a href="https://a.de" {BLANK_ATTRIBUTES}>https://a.de</a> &lt;b&gt;'


class TestLinkifyReportlab:

    def test_plain_text_is_escaped_and_newlines_become_breaks(self):
        assert linkify_reportlab('a < b & c\nd') == 'a &lt; b &amp; c<br/>d'

    def test_none_gives_empty_string(self):
        assert linkify_reportlab(None) == ''

    def test_link_markup(self):
        assert linkify_reportlab('www.a.de') == '<link href="https://www.a.de" color="blue"><u>www.a.de</u></link>'

    def test_ampersand_in_url_is_escaped(self):
        markup = linkify_reportlab('https://a.de/?a=1&b=2')
        assert 'href="https://a.de/?a=1&amp;b=2"' in markup
        assert '<u>https://a.de/?a=1&amp;b=2</u>' in markup

    def test_email_link(self):
        assert 'href="mailto:a@b.de"' in linkify_reportlab('a@b.de')
