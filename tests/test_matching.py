from app.services.matching import match_decision, rank_matches


def test_exact_barcode_has_highest_confidence():
    products = [{"id": "p1", "name": "Tata Salt 1 kg", "barcode": "8901234567890"}]
    matches = rank_matches({"name": "Salt", "barcode": "8901234567890"}, products)
    assert matches[0]["product_id"] == "p1"
    assert matches[0]["confidence"] == 100
    assert matches[0]["match_type"] == "barcode"


def test_alias_match_is_detected_without_exposing_image_url():
    products = [{"id": "p1", "name": "Tata Salt 1 kg", "image_url": "https://private.example/image.webp"}]
    matches = rank_matches({"name": "salt tata 1kg"}, products, {"p1": ["salt tata 1kg"]})
    assert matches
    assert matches[0]["product_id"] == "p1"
    assert "image_url" not in matches[0]


def test_pack_size_mismatch_reduces_match_score():
    products = [{"id": "p1", "name": "Tata Salt 1 kg"}]
    matches = rank_matches({"name": "Tata Salt 500 g"}, products)
    assert matches
    assert matches[0]["confidence"] < 90


def test_fuzzy_high_score_still_requires_review():
    assert match_decision([{"confidence": 99, "match_type": "fuzzy"}]) == "admin_review"


def test_exact_alias_can_be_auto_link_candidate():
    assert match_decision([{"confidence": 100, "match_type": "alias"}]) == "auto_link_candidate"


def test_brand_mismatch_prevents_automatic_link():
    products = [{"id": "p1", "name": "Salt 1 kg", "brand": "Tata"}]
    matches = rank_matches({"name": "Salt 1 kg", "brand": "Aashirvaad"}, products)
    assert matches
    assert matches[0]["match_type"] == "fuzzy"
    assert match_decision(matches) == "admin_review"
