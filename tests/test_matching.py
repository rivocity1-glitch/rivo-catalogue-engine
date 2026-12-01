from app.services.matching import rank_matches


def test_exact_barcode_has_highest_confidence():
    products = [{"id": "p1", "name": "Tata Salt 1 kg", "barcode": "8901234567890"}]
    matches = rank_matches({"name": "Salt", "barcode": "8901234567890"}, products)
    assert matches[0]["product_id"] == "p1"
    assert matches[0]["confidence"] == 100
    assert matches[0]["match_type"] == "barcode"


def test_alias_match_is_detected():
    products = [{"id": "p1", "name": "Tata Salt 1 kg"}]
    matches = rank_matches({"name": "salt tata 1kg"}, products, {"p1": ["salt tata 1kg"]})
    assert matches
    assert matches[0]["product_id"] == "p1"
