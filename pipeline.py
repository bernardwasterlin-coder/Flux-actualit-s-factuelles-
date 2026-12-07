import datetime
import json
import os
import re
import feedparser
import requests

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

ALLOWED_ZONES = ["Belgique", "Espagne", "France", "Union européenne", "États-Unis"]
ALLOWED_CATEGORIES = ["Faits divers", "Économie", "Politique", "Sports"]


def collect_candidates(limit_per_feed=8):
    candidates = []
    for zone, url in FEEDS:
        try:
            parsed = feedparser.parse(url)
            source_name = parsed.feed.get("title", url)
            for entry in parsed.entries[:limit_per_feed]:
                title = (entry.get("title") or "").strip()
                summary = re.sub(r"<[^>]+>", " ", entry.get("summary") or "").strip()
                summary = re.sub(r"\s+", " ", summary)
                link = (entry.get("link") or "").strip()
                if title and link:
                    candidates.append({
                        "zone": zone,
                        "source": source_name,
                        "title": title,
                        "summary": summary[:400],
                        "url": link,
                    })
        except Exception:
            continue
    return candidates


def call_gemini(candidates):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key or not candidates:
        return []

    prompt = f"""Tu es un extracteur de faits bruts en français.
Voici une liste de dépêches brutes issues de flux RSS :
{json.dumps(candidates[:60], ensure_ascii=False)}

Règles strictes :
1. Garde UNIQUEMENT des faits réels, établis, vérifiables, sans aucun avis, éditorial, adjectif subjectif ou interprétation.
2. Garde UNIQUEMENT les faits concernant au moins 1 000 personnes (ou dont l'impact est clairement collectif/national/européen/sectorial d'au moins 1 000 personnes) et corroborés par au moins 3 organes de presse distincts dans la même zone.
3. Zone autorisée uniquement parmi : {ALLOWED_ZONES}.
4. Rubrique autorisée uniquement parmi : {ALLOWED_CATEGORIES}.
5. Rédige en français neutre et factuel.

Réponds EXCLUSIVEMENT avec un objet JSON valide de la forme :
{{
  "items": [
    {{
      "zone": "France",
      "category": "Économie",
      "date": "{datetime.date.today().isoformat()}",
      "title": "Titre factuel court",
      "facts": "Résumé strictement factuel.",
      "impact": "Estimation chiffrée ou portée collective (≥ 1 000 personnes).",
      "sources": [
        {{"name": "Nom média 1", "url": "https://..."}}
      ]
    }}
  ]
}}
Si aucun fait ne remplit tous ces critères stricts, retourne {{"items": []}}."""

    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent?key={api_key}"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.1},
    }

    try:
        resp = requests.post(endpoint, json=payload, timeout=45)
        resp.raise_for_status()
        data = resp.json()
        text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            return []
        parsed_json = json.loads(match.group(0))
        raw_items = parsed_json.get("items", [])
        clean_items = []
        for it in raw_items:
            if not isinstance(it, dict):
                continue
            zone = it.get("zone")
            cat = it.get("category")
            sources = it.get("sources") if isinstance(it.get("sources"), list) else []
            if zone in ALLOWED_ZONES and cat in ALLOWED_CATEGORIES and len(sources) >= 3:
                clean_items.append({
                    "zone": zone,
                    "category": cat,
                    "date": str(it.get("date") or datetime.date.today().isoformat()),
                    "title": str(it.get("title") or "").strip(),
                    "facts": str(it.get("facts") or "").strip(),
                    "impact": str(it.get("impact") or "").strip(),
                    "sources": sources[:6],
                })
        return clean_items
    except Exception as e:
        print("GEMINI_ERR:", e) 
        return []


def main():
    candidates = collect_candidates()
    items = call_gemini(candidates)
    now_str = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    output = {
        "updated_at": now_str,
        "items": items,
    }
    with open("news.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
