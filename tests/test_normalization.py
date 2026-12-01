from app.services.normalization import normalize_product_name, normalize_text


def test_normalizes_spacing_and_units():
    assert normalize_text("Tata Salt 1 kg") == normalize_text("Tata Salt 1kg")


def test_pack_size_is_extracted():
    result = normalize_product_name("Amul Gold Milk 500 ml")
    assert result.pack_value == 500
    assert result.pack_unit == "ml"


def test_common_name_variants_are_normalized():
    assert normalize_text("Aashirvaad Atta") == normalize_text("Ashirvad Atta")
