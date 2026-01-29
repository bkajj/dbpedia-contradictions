import json
import os
from SPARQLWrapper import SPARQLWrapper, JSON
from concurrent.futures import ThreadPoolExecutor, as_completed

ENDPOINTS = {
    "en": "https://dbpedia.org/sparql",
    "fr": "https://fr.dbpedia.org/sparql",
    "es": "https://es.dbpedia.org/sparql",
    "ja": "https://ja.dbpedia.org/sparql"
}

PROPERTIES = [
    "http://dbpedia.org/ontology/populationTotal",
    "http://dbpedia.org/ontology/areaTotal"
]

JSON_FILE = "dbpedia_cities.json"
TOP_N = 100 # Liczba miast do sprawdzenia
OWL_BATCH = 10 # Batch do owl:sameAs

def run_sparql(endpoint, query):
    sparql = SPARQLWrapper(endpoint)
    sparql.setQuery(query)
    sparql.setReturnFormat(JSON)
    sparql.setMethod("POST")  # POST bo przy dlugim zapytaniu GET moze sie wysypac
    sparql.setTimeout(60)
    results = sparql.query().convert()
    return results["results"]["bindings"]

# Dzieli listę na czesci - przydaje sie przy podziale na batche
def chunks(lst, n):
    for i in range(0, len(lst), n):
        yield lst[i:i + n]

# Pobiera top N miast (po populacji) od danego miejsca (offset) w DBpedii
def get_top_cities(n=TOP_N, skip_list=[], offset=0):
    query = f"""
        SELECT ?city ?pop
        WHERE {{
        ?city a dbo:City ;
                dbo:populationTotal ?pop .
        }}
        ORDER BY DESC(?pop)
        LIMIT {n} OFFSET {offset}
        """
    
    print(f"Getting top {TOP_N} cities (by population)")

    results = run_sparql(ENDPOINTS["en"], query)
    cities = [r["city"]["value"] for r in results if r["city"]["value"] not in skip_list]

    print(f"Found {len(cities)} new cities")

    return cities

# Pobiera URI miast dla kazdego jezyka. Ogolnie nie jest to potrzebne zawsze 
# ale czasem w innych jezykach te same miasta moga miec rozne nazwy - szczegolnie po japonsku
def get_same_as_for_cities_batch(uris_batch):
    # Bez batch moglo by wyjsc bardzo dlugie zapytanie, ktore crashuje program
    uri_values = " ".join(f"<{uri}>" for uri in uris_batch)
    query = f"""
    SELECT ?city ?entity WHERE {{
      VALUES ?city {{ {uri_values} }}
      ?city owl:sameAs ?entity .
    }}
    """
    
    results = run_sparql(ENDPOINTS["en"], query)
    mapping = {}
    for r in results:
        city = r["city"]["value"]
        entity = r["entity"]["value"]

        # Szukamy odpowiadajacych miast i przypisujemy im jezyk
        if city not in mapping:
            mapping[city] = {}
        if entity.startswith("http://dbpedia.org/resource/"):
            mapping[city]["en"] = entity
        elif entity.startswith("http://fr.dbpedia.org/resource/"):
            mapping[city]["fr"] = entity
        elif entity.startswith("http://es.dbpedia.org/resource/"):
            mapping[city]["es"] = entity
        elif entity.startswith("http://ja.dbpedia.org/resource/"):
            mapping[city]["ja"] = entity

    # Dla wszystkich brakujacych jezyk angielski "en"
    for city in uris_batch:
        if city not in mapping:
            mapping[city] = {}
        mapping[city]["en"] = city
    return mapping


# Pobiera 
def get_same_as_for_cities_parallel(uris):
    print(f"Getting owl:sameAs for {len(uris)} miast...")

    mapping = {}
    with ThreadPoolExecutor(max_workers=4) as executor:  # 1 watek na jezyk
        futures = {executor.submit(get_same_as_for_cities_batch, batch): batch for batch in chunks(uris, OWL_BATCH)}
        for f in as_completed(futures):
            mapping.update(f.result())

    print(f"Found some owl:sameAs")
    return mapping

# Pobierz wlasciwosci dla miast poprzez zapytanie do DBpedii
def get_properties_for_entities(endpoint, entities, properties):
    if not entities:
        return {}
    
    # Przygotowanie zapytania
    city_values = " ".join(f"<{uri}>" for uri in entities.values()) 
    prop_triples = "\n".join(f"OPTIONAL {{ ?city <{prop}> ?{prop.split('/')[-1]} }}" for prop in properties)
    vars_list = " ".join(f"?{prop.split('/')[-1]}" for prop in properties)
    query = f"""
    SELECT ?city {vars_list}
    WHERE {{
      VALUES ?city {{ {city_values} }}
      {prop_triples}
    }}
    """

    results = run_sparql(endpoint, query)
    data = {}
    for r in results:
        city_uri = r["city"]["value"]
        data[city_uri] = {}

        for prop in properties:
            var = prop.split('/')[-1]
            if var in r:
                try:
                    data[city_uri][prop] = float(r[var]["value"])
                except:
                    data[city_uri][prop] = r[var]["value"]
            else:
                data[city_uri][prop] = None
    return data

# Pobierz wartosci dla wybranych miast i jezykow
def fetch_all_langs(mapping, properties):
    print(f"Getting properties for all languages...")

    results = {}
    def worker(lang):
        entities_lang = {city: mapping[city][lang] for city in mapping if lang in mapping[city]}
        data = get_properties_for_entities(ENDPOINTS[lang], entities_lang, properties)
        return lang, data

    # Jeden watek obsluguje jeden jezyk
    with ThreadPoolExecutor(max_workers=len(ENDPOINTS)) as executor:
        futures = [executor.submit(worker, lang) for lang in ENDPOINTS]
        for f in futures:
            lang, data = f.result()
            results[lang] = data

    print(f"Got some properties")
    return results

# --- MAIN ---
def main():
    # Program służy do wczytywania danych po kolei, aby nie wczytywać tych samych danych kilka razy
    # Za kadzym razem kiedy dajemy do niego zapytanie o ilosc elementow X to przy nastepnym zapytaniu 
    # te x elementow bedzie pomijane poprzez czytanie metadanej "offset" z pliku json

    if os.path.exists(JSON_FILE):
        print("Creating JSON file...")
        with open(JSON_FILE, "r", encoding="utf-8") as f:
            db = json.load(f)
    else:
        print("Loading JSON file...")
        db = {"_metadata": {"offset": 0}}

    # Miasta, ktore zostaly juz pobrane (sa w pliku JSON) pomijamy
    skip_list = [k for k in db.keys() if k != "_metadata"]
    offset = db["_metadata"].get("offset", 0)

    # Pobieramy top N miast po liczbie ludnosci
    top_cities = get_top_cities(TOP_N, skip_list, offset)
    if not top_cities:
        print("No cities detected")
        return
    
    # Pobieramy URI tych miast dla innych wersji jezykowych DBpedii
    mapping = get_same_as_for_cities_parallel(top_cities)

    # Pobieramy populacje i powierzchnie miast dla wybranych jezykow
    all_data = fetch_all_langs(mapping, PROPERTIES)

    # Dopisujemy dane do pliku JSON
    print("Updating JSON file...")
    for city in top_cities:
        city_name = city.split("/")[-1].replace("_", " ")
        db[city] = {
            "name": city_name,
            "properties": {}
        }

        for prop in PROPERTIES:
            prop_name = prop.split('/')[-1]
            db[city]["properties"][prop_name] = {}

            for lang in ENDPOINTS:
                val = all_data.get(lang, {}).get(mapping[city].get(lang, ""), {}).get(prop)
                db[city]["properties"][prop_name][lang] = val

    db["_metadata"]["offset"] = offset + len(top_cities)
    with open(JSON_FILE, "w", encoding="utf-8") as f:
        json.dump(db, f, indent=2, ensure_ascii=False)
    print(f"Saved {len(top_cities)} cities. New offset is {db['_metadata']['offset']}")

if __name__ == "__main__":
    main()
