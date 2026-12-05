import re
from xml.sax.saxutils import escape as xml_escape, quoteattr

from django.utils.html import escape
from django.utils.safestring import mark_safe

LINK_PATTERN = re.compile(
    r'https?://[^\s<>"\']+'
    r'|www\.[^\s<>"\']+'
    r'|(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+',
    re.IGNORECASE,
)
TRAILING_PUNCTUATION = '.,;:!?)'


def _href(link):
    """Build the href of a detected link; only http(s) and mailto can occur."""
    if link.lower().startswith('http'):
        return link
    if link.lower().startswith('www.'):
        return 'https://' + link
    return 'mailto:' + link


def split_links(text):
    """Split text into (text, href) segments; href is None for plain text."""
    text = '' if text is None else str(text)
    segments = []
    position = 0
    for match in LINK_PATTERN.finditer(text):
        link = match.group().rstrip(TRAILING_PUNCTUATION)
        if not link:
            continue
        end = match.start() + len(link)
        if match.start() > position:
            segments.append((text[position:match.start()], None))
        segments.append((link, _href(link)))
        position = end
    if position < len(text):
        segments.append((text[position:], None))
    return segments


def _html_segment(segment, href):
    if href is None:
        return escape(segment)
    target = '' if href.startswith('mailto:') else ' target="_blank" rel="noopener noreferrer"'
    return f'<a href="{escape(href)}"{target}>{escape(segment)}</a>'


def linkify_html(text):
    """Return the text as safe HTML with detected links as anchors."""
    return mark_safe(''.join(_html_segment(segment, href) for segment, href in split_links(text)))


def _reportlab_segment(segment, href):
    if href is None:
        return xml_escape(segment)
    return f'<link href={quoteattr(href)} color="blue"><u>{xml_escape(segment)}</u></link>'


def linkify_reportlab(text):
    """Return the text as ReportLab paragraph markup with detected links."""
    markup = ''.join(_reportlab_segment(segment, href) for segment, href in split_links(text))
    return markup.replace('\n', '<br/>')
