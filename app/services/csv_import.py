import io
import csv  # noqa: I001


HEADER_ALIASES = {
    "name": {"name", "product", "product name", "product_name", "item", "item name", "description"},
    "brand": {"brand", "brand name", "brand_name", "manufacturer"},
    "barcode": {"barcode", "ean", "gtin", "upc", "ean code", "barcode number"},
    "sku": {"sku", "item code", "item_code", "product code", "product_code"},
    "weight": {"weight", "pack size", "pack_size", "size", "variant", "net quantity", "net weight"},
    "image_filename": {"image", "image file", "image_filename", "image file name", "image filename", "photo"},
}


def _clean_header(value: str) -> str:
    return " ".join(value.strip().casefold().replace("_", " ").replace("-", " ").split())


def parse_product_csv(raw: bytes, max_rows: int = 1000) -> list[dict]:
    if not raw:
        raise ValueError("CSV file is empty.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    if not reader.fieldnames:
        raise ValueError("CSV header row is missing.")

    header_map = {}
    for original in reader.fieldnames:
        clean = _clean_header(original or "")
        for field, aliases in HEADER_ALIASES.items():
            if clean in aliases:
                header_map[field] = original
                break
    if "name" not in header_map:
        raise ValueError("CSV needs a product-name column (for example: name, product_name, or item).")

    products = []
    for line_number, row in enumerate(reader, start=2):
        if len(products) >= max_rows:
            raise ValueError(f"CSV exceeds the {max_rows}-row import limit.")
        item = {
            field: (row.get(column) or "").strip() if column else ""
            for field, column in header_map.items()
        }
        if not any(item.values()):
            continue
        item["row_number"] = line_number
        products.append(item)
    return products
