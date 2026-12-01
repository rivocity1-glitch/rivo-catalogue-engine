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
UNIT_TO_BASE = {"kg": ("g", 1000), "g": ("g", 1), "l": ("ml", 1000), "ml": ("ml", 1), "pcs": ("pcs", 1), "pack": ("pack", 1)}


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
    value = re.sub(r"(\d+(?:\.\d+)?)\s*(kilograms?|kgs?|kilo)\b", r"\1kg", value)
    value = re.sub(r"(\d+(?:\.\d+)?)\s*(grams?|gms?|gm)\b", r"\1g", value)
    value = re.sub(r"(\d+(?:\.\d+)?)\s*(millilit(?:re|er)s?)\b", r"\1ml", value)
    value = re.sub(r"(\d+(?:\.\d+)?)\s*(lit(?:re|er)s?|ltr)\b", r"\1l", value)
    value = re.sub(r"(\d+(?:\.\d+)?)\s*(pieces?|pcs?)\b", r"\1pcs", value)
    value = re.sub(r"(\d+(?:\.\d+)?)\s*kg\b", lambda m: f"{float(m.group(1)) * 1000:g}g", value)
    value = re.sub(r"(\d+(?:\.\d+)?)\s*l\b", lambda m: f"{float(m.group(1)) * 1000:g}ml", value)
    value = re.sub(r"(\d+(?:\.\d+)?)\s*(g|ml|pcs|pack)\b", r"\1\2", value)
    value = re.sub(r"[^a-z0-9.]+", " ", value)
    tokens = [UNIT_ALIASES.get(token, token) for token in value.split()]
    joined = " ".join(tokens).replace("aa", "a").replace("sh", "s").replace("v", "w")
    return re.sub(r"\s+", " ", joined).strip()


def normalize_product_name(value: str | None) -> NormalizedProductName:
    normalized = normalize_text(value)
    tokens = tuple(normalized.split())
    pack_value = None
    pack_unit = None
    source = (value or "").casefold().replace(",", "")
    match = re.search(
        r"(\d+(?:\.\d+)?)\s*(kilograms?|kgs?|kilo|grams?|gms?|gm|g|ml|millilit(?:re|er)s?|lit(?:re|er)s?|ltr|l|pcs?|pieces?|packs?)",
        source,
    )
    if match:
        raw_value = float(match.group(1))
        raw_unit = UNIT_ALIASES.get(match.group(2), match.group(2))
        base = UNIT_TO_BASE.get(raw_unit)
        if base:
            pack_unit, multiplier = base
            pack_value = raw_value * multiplier
        else:
            pack_value, pack_unit = raw_value, raw_unit
    return NormalizedProductName(value or "", normalized, tokens, pack_value, pack_unit)


def normalize_barcode(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")
