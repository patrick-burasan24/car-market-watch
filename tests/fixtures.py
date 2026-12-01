"""HTML sintetic care imită structura reală a unei pagini Autovit (dec. 2026).

Nu salvăm o pagină reală ca fixture, pentru că ar conține și datele
vânzătorilor (regula 7). Am copiat doar FORMA JSON-ului, cu valori inventate.
"""

import json


def node(id_, title, price, year=2018, km=120000, currency="EUR", url=None):
    return {
        "id": id_, "title": title, "createdAt": "2026-11-28T09:58:14Z",
        "url": url or f"https://www.autovit.ro/autoturisme/anunt/x-ID{id_}.html",
        "location": {"city": {"name": "Cluj-Napoca"}, "region": {"name": "Cluj"}},
        "price": {"amount": {"units": price, "nanos": 0, "value": str(price), "currencyCode": currency}},
        "parameters": [
            {"key": "year", "value": str(year)}, {"key": "mileage", "value": str(km)},
            {"key": "fuel_type", "value": "diesel"}, {"key": "engine_capacity", "value": "1461"},
            {"key": "engine_power", "value": "90"},
        ],
        "seller": {"name": "NU TREBUIE SALVAT", "phone": "0700000000"},
    }


def listing_page(nodes):
    inner = json.dumps({"advertSearch": {"edges": [{"node": n} for n in nodes],
                                         "totalCount": len(nodes)}})
    nd = {"props": {"pageProps": {"urqlState": {"123abc": {"data": inner}}}}}
    return (f'<html><head><title>t</title></head><body><article data-id="1"></article>'
            f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(nd)}</script>'
            f'</body></html>')


def json_ld_page():
    ld = {"@context": "https://schema.org", "@type": "Webpage", "mainEntity": {
        "@type": "OfferCatalog", "itemListElement": [{
            "@type": "Offer",
            "priceSpecification": {"price": "15100", "priceCurrency": "EUR"},
            "itemOffered": {"@type": "Car", "name": "Dacia Logan TCe", "modelDate": "2025",
                            "url": "https://www.autovit.ro/autoturisme/anunt/dacia-ID7HR7sH.html"}}]}}
    return f'<html><script type="application/ld+json">{json.dumps(ld)}</script></html>'
