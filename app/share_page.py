"""Public share page (/in) — LinkedIn/WhatsApp unfurl + India-first OG."""

from __future__ import annotations

CANONICAL = "https://app-barkat-prod-93ef.azurewebsites.net/in"
OG_IMAGE = "https://app-barkat-prod-93ef.azurewebsites.net/login-bg.jpg"
OG_TITLE = "बरकत — दुकान का हिसाब, बोलकर"
OG_DESC = (
    "भारतीय दुकान के लिए आसान ऐप। बोलिए, बिल बन जाएगा। "
    "GST, स्टॉक, खाता — फोन पर, आपकी भाषा में।"
)


def inject_share_meta(html: str) -> str:
    """Rewrite the SPA shell so crawlers see Hindi-first title/description."""
    replacements = (
        ("<title>बरकत</title>", f"<title>{OG_TITLE}</title>"),
        (
            '<meta name="description" content="Voice-first Business OS for Indian Businesses" />',
            (
                f'<meta name="description" content="{OG_DESC}" />\n'
                f'    <link rel="canonical" href="{CANONICAL}" />\n'
                f'    <meta property="og:type" content="website" />\n'
                f'    <meta property="og:locale" content="hi_IN" />\n'
                f'    <meta property="og:locale:alternate" content="en_IN" />\n'
                f'    <meta property="og:site_name" content="Barkat" />\n'
                f'    <meta property="og:title" content="{OG_TITLE}" />\n'
                f'    <meta property="og:description" content="{OG_DESC}" />\n'
                f'    <meta property="og:url" content="{CANONICAL}" />\n'
                f'    <meta property="og:image" content="{OG_IMAGE}" />\n'
                f'    <meta name="twitter:card" content="summary_large_image" />\n'
                f'    <meta name="twitter:title" content="{OG_TITLE}" />\n'
                f'    <meta name="twitter:description" content="{OG_DESC}" />'
            ),
        ),
    )
    out = html
    for old, new in replacements:
        out = out.replace(old, new, 1)
    return out
