from app.share_page import OG_DESC, OG_TITLE, inject_share_meta


def test_inject_share_meta_adds_hindi_og():
    shell = (
        "<!DOCTYPE html><html lang=\"hi\"><head>"
        "<meta name=\"description\" content=\"Voice-first Business OS for Indian Businesses\" />"
        "<title>बरकत</title></head><body></body></html>"
    )
    out = inject_share_meta(shell)
    assert OG_TITLE in out
    assert OG_DESC in out
    assert 'property="og:locale" content="hi_IN"' in out
    assert "/in" in out
