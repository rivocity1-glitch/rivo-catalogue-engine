from dataclasses import asdict, dataclass

from rapidfuzz import fuzz

from app.services.normalization import normalize_barcode, normalize_product_name, normalize_text


@dataclass
class MatchCandidate:
    product_id: str
    name: str
    brand: str | None
    confidence: int
    match_type: str
    reasons: list[str]


def _candidate_score(query: dict, product: dict, aliases: list[str]) -> MatchCandidate | None:
    query_name = normalize_product_name(query.get("name"))
    product_name = normalize_product_name(product.get("name"))
    query_pack = normalize_product_name(query.get("weight") or query.get("name"))
    product_pack = normalize_product_name(product.get("weight") or product.get("name"))
    reasons: list[str] = []
    score = 0
    match_type = "fuzzy"

    q_barcode = normalize_barcode(query.get("barcode"))
    p_barcode = normalize_barcode(product.get("barcode"))
    if q_barcode and p_barcode and q_barcode == p_barcode:
        score, match_type = 100, "barcode"
        reasons.append("Exact barcode match")
    else:
        q_sku = normalize_text(query.get("sku"))
        p_sku = normalize_text(product.get("sku"))
        if q_sku and p_sku and q_sku == p_sku:
            score, match_type = 98, "sku"
            reasons.append("Exact SKU match")
        elif query_name.normalized and query_name.normalized == product_name.normalized:
            score, match_type = 96, "exact_name"
            reasons.append("Normalized product names match")
        else:
            alias_scores = [fuzz.ratio(query_name.normalized, normalize_text(alias)) for alias in aliases if alias]
            best_alias = max(alias_scores, default=0)
            name_score = fuzz.ratio(query_name.normalized, product_name.normalized) if query_name.normalized else 0
            token_score = fuzz.token_set_ratio(query_name.normalized, product_name.normalized) if query_name.normalized else 0
            score = round(max(name_score, token_score * 0.97, best_alias))
            if best_alias >= 99:
                match_type = "alias"
                reasons.append("Normalized alias match")
            else:
                reasons.append("Fuzzy product-name similarity")

        # Barcode and SKU are treated as strong identifiers. Name-based matches
        # must also agree on brand and pack size before they can be auto-linked.
        if match_type not in {"barcode", "sku"}:
            if query.get("brand") and product.get("brand"):
                if normalize_text(query["brand"]) == normalize_text(product["brand"]):
                    score = min(100, score + 4)
                    reasons.append("Brand matches")
                else:
                    score = max(0, score - 20)
                    match_type = "fuzzy"
                    reasons.append("Brand differs; manual review required")
            if query_pack.pack_value is not None and product_pack.pack_value is not None:
                if query_pack.pack_value == product_pack.pack_value and query_pack.pack_unit == product_pack.pack_unit:
                    score = min(100, score + 5)
                    reasons.append("Pack size matches")
                else:
                    score = max(0, score - 25)
                    match_type = "fuzzy"
                    reasons.append("Pack size differs; manual review required")

    if not product.get("id") or score < 45:
        return None
    return MatchCandidate(
        product_id=str(product["id"]),
        name=str(product.get("name") or ""),
        brand=product.get("brand"),
        confidence=max(0, min(100, int(score))),
        match_type=match_type,
        reasons=reasons,
    )


def match_decision(matches: list[dict]) -> str:
    best = matches[0] if matches else None
    if not best:
        return "no_confident_match"
    if best["match_type"] in {"barcode", "sku", "exact_name", "alias"} and best["confidence"] >= 90:
        return "auto_link_candidate"
    if best["confidence"] >= 65:
        return "admin_review"
    return "no_confident_match"


def rank_matches(query: dict, products: list[dict], aliases_by_product: dict[str, list[str]] | None = None, limit: int = 10) -> list[dict]:
    aliases_by_product = aliases_by_product or {}
    candidates = []
    for product in products:
        candidate = _candidate_score(query, product, aliases_by_product.get(str(product.get("id")), []))
        if candidate:
            candidates.append(candidate)
    candidates.sort(key=lambda item: item.confidence, reverse=True)
    return [asdict(item) for item in candidates[:limit]]
