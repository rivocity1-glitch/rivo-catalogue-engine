import re
import unicodedata
from dataclasses import dataclass


UNIT_ALIASES = {
    "kilograms": "kg", "kilogram": "kg", "kgs": "kg", "kilo": "kg",
    "grams": "g", "gram": "g", "gm": "g", "gms": "g",
    "litres": "l", "liters": "l", "litre": "l", "liter": "l", "ltr": "l",
    "millilitres": "ml", "milliliters": "ml", "millilitre": "ml", "milliliter": "ml",
    "pieces": "pcs", "piece": "pcs", "pc": "pcs", "packs": "pack",
}

@dataclass(frozen=True)
class NormalizedProductName:
    original: str
    normalized: str
    tokens: tuple[str, ...]
    pack_value: float | None
    pack_unit: str | None


def normalize_text(value: str | None) -> str:
    if not value:
        return ""
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    value = value.casefold().replace("&", " and ")
    value = re.sub(r"(?<=\d)\s+(?=(kg|g|gm|ml|l|ltr|pcs|pack)\b)", "", value)
    value = re.sub(r"[^a-z0-9.]+", " ", value)
    tokens = [UNIT_ALIASES.get(token, token) for token in value.split()]
    # Common transliteration variants seen in Indian retail catalogues.
    joined = " ".join(tokens).replace("aa", "a").replace("sh", "s").replace("v", "w")
    return re.sub(r"\s+", " ", joined).strip()


def normalize_product_name(value: str | None) -> NormalizedProductName:
    normalized = normalize_text(value)
    tokens = tuple(normalized.split())
    pack_value = None
    pack_unit = None
    source = (value or "").casefold().replace(",", "")
    match = re.search(r"(\d+(?:\.\d+)?)\s*(kg|kgs|kilograms?|g|gm|gms|grams?|ml|millilit(?:re|er)s?|l|ltr|lit(?:re|er)s?|pcs?|pieces?|pack)", source)
    if match:
        pack_value = float(match.group(1))
        raw_unit = match.group(2)
        pack_unit = UNIT_ALIASES.get(raw_unit, raw_unit)
    return NormalizedProductName(
        original=value or "",
        normalized=normalized,
        tokens=tokens,
        pack_value=pack_value,
        pack_unit=pack_unit,
    )


def normalize_barcode(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")
