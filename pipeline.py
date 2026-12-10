import datetime
import json
import re
import feedparser

FEEDS = [
    ("Belgique", "https://feeds.feedburner.com/rtbf/info"),
    ("Belgique", "https://www.lesoir.be/rss2/2/cmlink/1.44006"),
    ("Belgique", "https://www.lalibre.be/rss/infos.xml"),
    ("Espagne", "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/portada"),
    ("Espagne", "https://e00-elmundo.uecdn.es/elmundo/rss/portada.xml"),
    ("Espagne", "https://www.lavanguardia.com/rss/home.xml"),
    ("France", "https://www.lemonde.fr/rss/en_continu.xml"),
    ("France", "https://www.lefigaro.fr/rss/figaro_actualites.xml"),
    ("France", "https://feeds.francetvinfo.fr/fr/info/titres-et-editorial.xml"),
    ("Union européenne", "https://www.euronews.com/rss?format=mrss&level=theme&name=news"),
    ("Union européenne", "https://www.politico.eu/feed/"),
    ("Union européenne", "https://ec.europa.eu/commission/presscorner/api/files/live-rss_fr.xml"),
    ("États-Unis", "https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml"),
    ("États-Unis", "https://feeds.npr.org/1001/rss.xml"),
    ("États-Unis", "https://www.cbsnews.com/latest/rss/main"),
]

CATEGORY_KEYWORDS = {
    "Sports": [
        "sport", "football", "foot", "ligue", "coupe", "match", "joueur", "équipe",
        "entraîneur", "tennis", "cyclisme", "rugby", "basket", "nba", "nfl", "jo ",
        "olymp", "championnat", "gp", "grand prix", "but ", "victoire", "défaite"
    ],
    "Économie": [
        "économ", "bourse", "marché", "inflation", "emploi", "chômage", "entreprise",
        "budget", "taxe", "impôt", "euro", "dollar", "banque", "industrie", "énergie",
        "prix", "commerce", "export", "import", "pib", "croissance", "salaires"
    ],
    "Politique": [
        "politique", "gouvernement", "ministre", "président", "parlement", "loi",
        "élection", "vote", "sénat", "assemblée", "commission européenne", "député",
        "maire", "diplomatie", "traité", "coalition", "opposition", "réforme"
    ],
}

STOPWORDS = {
    "avec", "dans", "pour", "sur", "plus", "moins", "tout", "tous", "toute", "toutes",
    "après", "avant", "entre", "contre", "sans", "chez", "vers", "depuis", "selon",
    "être", "avoir", "faire", "dire", "aller", "voir", "peut", "doit", "sont", "était",
    "sera", "cette", "ces", "leur", "leurs", "notre", "nos", "votre", "vos", "qui",
    "que", "quoi", "dont", "où", "mais", "donc", "car", "ni", "ou", "et", "en", "au",
    "aux", "du", "des", "les", "une", "un", "le", "la", "de", "d'", "l'", "the", "and",
    "for", "with", "from", "that", "this", "will", "are", "was", "has", "have"
}


def clean_text(text: str) -> str:
    if not text:
        return ""
    no_html = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", no_html).strip()


def trim_cleanly(text: str, max_len: int = 260) -> str:
    text = clean_text(text)
    if len(text) <= max_len:
        return text
    cut = text[:max_len].rsplit(" ", 1)[0].strip()
    return (cut or text[:max_len]).rstrip(".,;:") + "…"


def detect_category(title: str, summary: str) -> str:
    haystack = f"{title} {summary}".lower()
    scores = {cat: 0 for cat in CATEGORY_KEYWORDS}
    for cat, words in CATEGORY_KEYWORDS.items():
        for w in words:
            if w in haystack:
                scores[cat] += 1
    best_cat = max(scores, key=scores.get)
    return best_cat if scores[best_cat] > 0 else "Faits divers"


def significant_tokens(title: str) -> set:
    words = re.findall(r"[a-zA-ZÀ-ÿ0-9]{4,}", title.lower())
    return {w for w in words if w not in STOPWORDS}


def collect_and_process(limit_per_feed: int = 8, max_items: int = 45):
    today_str = datetime.date.today().isoformat()
    grouped = []

    for zone, url in FEEDS:
        try:
            parsed = feedparser.parse(url, agent="Mozilla/5.0 (compatible; NewsAggregator/1.0)")
            source_name = clean_text(parsed.feed.get("title") or url)
            for entry in parsed.entries[:limit_per_feed]:
                title = clean_text(entry.get("title") or "")
                link = (entry.get("link") or "").strip()
                if not title or not link:
                    continue

                raw_summary = entry.get("summary") or entry.get("description") or title
                facts = trim_cleanly(raw_summary, max_len=260)
                category = detect_category(title, facts)
                tokens = significant_tokens(title)
                source_entry = {"name": source_name, "url": link}

                matched_item = None
                for item in grouped:
                    if item["zone"] != zone:
                        continue
                    overlap = len(tokens & item["_tokens"])
                    if overlap >= 2:
                        matched_item = item
                        break

                if matched_item:
                    existing_urls = {s["url"] for s in matched_item["sources"]}
                    if link not in existing_urls and len(matched_item["sources"]) < 6:
                        matched_item["sources"].append(source_entry)
                    matched_item["_tokens"] |= tokens
                else:
                    grouped.append({
                        "zone": zone,
                        "category": category,
                        "date": today_str,
                        "title": trim_cleanly(title, max_len=140),
                        "facts": facts,
                        "impact": "Information relayée via flux RSS (couverture collective / sectorielle à vérifier sur la source).",
                        "sources": [source_entry],
                        "_tokens": tokens,
                    })
                    if len(grouped) >= max_items:
                        break
        except Exception:
            continue
        if len(grouped) >= max_items:
            break

    clean_items = []
    for item in grouped:
        item.pop("_tokens", None)
        clean_items.append(item)
    return clean_items


def main():
    items = collect_and_process()
    now_str = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    output = {
        "updated_at": now_str,
        "items": items,
    }
    with open("news.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
