from app.services.normalization import normalize_product_name, normalize_text


def test_normalizes_spacing_and_units():
    assert normalize_text("Tata Salt 1 kg") == normalize_text("Tata Salt 1kg")


def test_pack_size_is_extracted():
    result = normalize_product_name("Amul Gold Milk 500 ml")
    assert result.pack_value == 500
    assert result.pack_unit == "ml"


def test_equivalent_mass_units_are_canonicalized():
    kg = normalize_product_name("Rice 1 kg")
    grams = normalize_product_name("Rice 1000 g")
    assert kg.pack_value == grams.pack_value == 1000
    assert kg.pack_unit == grams.pack_unit == "g"


def test_common_name_variants_are_normalized():
    assert normalize_text("Aashirvaad Atta") == normalize_text("Ashirvad Atta")


def test_long_form_pack_units_normalize_to_abbreviations():
    assert normalize_text("Rice 1 kilogram") == normalize_text("Rice 1kg")
    assert normalize_text("Sugar 500 grams") == normalize_text("Sugar 500g")
    assert normalize_text("Water 1 litre") == normalize_text("Water 1l")


def test_equivalent_pack_names_normalize_identically():
    assert normalize_text("Rice 1 kg") == normalize_text("Rice 1000 g")
    assert normalize_text("Water 1 litre") == normalize_text("Water 1000 ml")


def test_preserves_marathi_product_names_and_pack_units():
    marathi_kilo = normalize_product_name("मीठ १ किलो")
    marathi_grams = normalize_product_name("मीठ १००० ग्रॅम")
    assert marathi_kilo.normalized == marathi_grams.normalized
    assert marathi_kilo.pack_value == marathi_grams.pack_value == 1000
    assert marathi_kilo.pack_unit == marathi_grams.pack_unit == "g"


def test_multipack_size_is_converted_to_total_quantity():
    six_small = normalize_product_name("Juice 6 x 100 ml")
    one_large = normalize_product_name("Juice 600 ml")
    assert six_small.pack_value == one_large.pack_value == 600
    assert six_small.pack_unit == one_large.pack_unit == "ml"


def test_multipack_name_normalizes_to_equivalent_single_pack():
    assert normalize_text("Juice 6 x 100 ml") == normalize_text("Juice 600 ml")


def test_does_not_mutate_unrelated_brand_or_product_words():
    assert normalize_text("Shampoo") == "shampoo"
    assert normalize_text("Vim Dishwash") == "vim dishwash"


def test_devanagari_pack_units_and_digits_are_normalized():
    assert normalize_text("मीठ १ किलो") == normalize_text("मीठ १००० ग्रॅम")
    assert normalize_text("तांदूळ १ लिटर") == normalize_text("तांदूळ १००० मिलीलीटर")
