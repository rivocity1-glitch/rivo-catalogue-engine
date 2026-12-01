import re  # noqa: I001
import unicodedata
from dataclasses import dataclass


UNIT_ALIASES = {
    "kilograms": "kg", "kilogram": "kg", "kgs": "kg", "kilo": "kg",
    "grams": "g", "gram": "g", "gm": "g", "gms": "g",
    "litres": "l", "liters": "l", "litre": "l", "liter": "l", "ltr": "l",
    "millilitres": "ml", "milliliters": "ml", "millilitre": "ml", "milliliter": "ml",
    "pieces": "pcs", "piece": "pcs", "pc": "pcs", "packs": "pack",
}
LOCAL_UNIT_ALIASES = {
    "किलोग्राम": "kg", "किलोग्रॅम": "kg", "किलो": "kg",
    "ग्राम": "g", "ग्रॅम": "g",
    "मिलीलीटर": "ml", "मिलिलीटर": "ml",
    "लीटर": "l", "लिटर": "l",
    "पीस": "pcs", "नग": "pcs",
}
UNIT_TO_BASE = {
    "kg": ("g", 1000),
    "g": ("g", 1),
    "l": ("ml", 1000),
    "ml": ("ml", 1),
    "pcs": ("pcs", 1),
    "pack": ("pack", 1),
}
DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
SPELLING_ALIASES = {
    "ashirvaad": "aashirvaad",
    "ashirvad": "aashirvaad",
    "aashirwad": "aashirvaad",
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
    value = unicodedata.normalize("NFKC", value).casefold().translate(DEVANAGARI_DIGITS)
    value = value.replace("&", " and ").replace("×", "x")

    for local_unit, english_unit in sorted(LOCAL_UNIT_ALIASES.items(), key=lambda item: len(item[0]), reverse=True):
        value = re.sub(rf"(\d+(?:\.\d+)?)\s*{re.escape(local_unit)}(?=$|[\s.,;])", rf"\1{english_unit}", value)

    value = re.sub(r"(\d+(?:\.\d+)?)\s*(kilograms?|kgs?|kilo)\b", r"\1kg", value)
    value = re.sub(r"(\d+(?:\.\d+)?)\s*(grams?|gms?|gm)\b", r"\1g", value)
    value = re.sub(r"(\d+(?:\.\d+)?)\s*(millilit(?:re|er)s?)\b", r"\1ml", value)
    value = re.sub(r"(\d+(?:\.\d+)?)\s*(lit(?:re|er)s?|ltr)\b", r"\1l", value)
    value = re.sub(r"(\d+(?:\.\d+)?)\s*(pieces?|pcs?)\b", r"\1pcs", value)

    value = re.sub(r"(\d+(?:\.\d+)?)\s*kg\b", lambda m: f"{float(m.group(1)) * 1000:g}g", value)
    value = re.sub(r"(\d+(?:\.\d+)?)\s*l\b", lambda m: f"{float(m.group(1)) * 1000:g}ml", value)
    value = re.sub(r"(\d+(?:\.\d+)?)\s*(g|ml|pcs|pack)\b", r"\1\2", value)
    value = re.sub(
        r"(\d+(?:\.\d+)?)\s*x\s*(\d+(?:\.\d+)?)(g|ml)\b",
        lambda match: f"{float(match.group(1)) * float(match.group(2)):g}{match.group(3)}",
        value,
    )

    cleaned = []
    for character in value:
        category = unicodedata.category(character)
        if character.isalnum() or character.isspace() or category.startswith("M") or character == ".":
            cleaned.append(character)
        else:
            cleaned.append(" ")
    tokens = [UNIT_ALIASES.get(token, token) for token in "".join(cleaned).split()]
    joined = " ".join(SPELLING_ALIASES.get(token, token) for token in tokens)
    return re.sub(r"\s+", " ", joined).strip()


def normalize_product_name(value: str | None) -> NormalizedProductName:
    normalized = normalize_text(value)
    tokens = tuple(normalized.split())
    pack_value = None
    pack_unit = None
    multi_match = re.search(r"(\d+(?:\.\d+)?)\s*x\s*(\d+(?:\.\d+)?)(g|ml)\b", normalized)
    if multi_match:
        quantity = float(multi_match.group(1))
        unit_value = float(multi_match.group(2))
        pack_unit = multi_match.group(3)
        pack_value = quantity * unit_value
    else:
        match = re.search(r"(\d+(?:\.\d+)?)\s*(g|ml|pcs?|pack)\b", normalized)
        if match:
            raw_value = float(match.group(1))
            raw_unit = match.group(2)
            base = UNIT_TO_BASE.get(raw_unit)
            if base:
                pack_unit, multiplier = base
                pack_value = raw_value * multiplier
            else:
                pack_value, pack_unit = raw_value, raw_unit
    return NormalizedProductName(value or "", normalized, tokens, pack_value, pack_unit)


def normalize_barcode(value: str | None) -> str:
    return re.sub(r"\D", "", (value or "").translate(DEVANAGARI_DIGITS))
