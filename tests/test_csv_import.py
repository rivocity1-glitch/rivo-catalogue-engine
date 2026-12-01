import pytest

from app.services.csv_import import parse_product_csv


def test_parses_common_wholesaler_headers():
    raw = b"Product Name,Brand,Barcode,Pack Size,Image Filename\nTata Salt 1 kg,Tata,8901234567890,1 kg,tata-salt.webp\n"
    rows = parse_product_csv(raw)
    assert rows[0]["name"] == "Tata Salt 1 kg"
    assert rows[0]["brand"] == "Tata"
    assert rows[0]["barcode"] == "8901234567890"
    assert rows[0]["image_filename"] == "tata-salt.webp"


def test_supports_semicolon_delimited_csv():
    raw = "product_name;brand;weight\nAmul Milk;Amul;500 ml\n".encode()
    rows = parse_product_csv(raw)
    assert rows[0]["name"] == "Amul Milk"


def test_requires_product_name_header():
    with pytest.raises(ValueError):
        parse_product_csv(b"brand,barcode\nTata,123\n")


def test_rejects_csv_above_row_limit():
    raw = b"name\n" + b"Product\n" * 3
    with pytest.raises(ValueError):
        parse_product_csv(raw, max_rows=2)
