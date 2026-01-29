# Conflict Analysis in Multilingual DBpedia

A project for analyzing data inconsistencies in multilingual DBpedia versions. The system automatically detects value conflicts between different language versions, normalizes units of measurement, and classifies contradictions.

## Project Description

DBpedia is a multilingual knowledge base extracted from Wikipedia. Each language version (English, French, Spanish, Japanese, etc.) maintains its own data, which are often inconsistent:
- Different units of measurement (km² vs m²)
- Different values (different sources, different years)
- Automatic extraction errors

**Goal:** Automatic detection and analysis of these contradictions.

## Requirements

- Python 3.8+
- SPARQLWrapper

## Installation

1. Clone the repository:
```bash
git clone <repository-url>
cd dbpedia-conflicts
```

2. Install dependencies:
```bash
pip install SPARQLWrapper
```

## Usage

### Step 1: Data Collection
```bash
python fetch_data.py
```

**What it does:**
- Fetches top N cities by population from English DBpedia
- Finds equivalents in other languages (owl:sameAs)
- Extracts properties: `populationTotal`, `areaTotal`
- Saves to `dbpedia_cities.json`

**Parameters (in code):**
- `TOP_N = 50` - number of cities to fetch
- `ENDPOINTS` - DBpedia language versions
- `PROPERTIES` - properties to extract

**Note:** Script uses offset, so each run fetches next N cities. Data is incrementally added to JSON.

### Step 2: Conflict Analysis
```bash
python analyze_data.py
```

**What it does:**
- Normalizes units (detects power of 10 differences)
- Groups compatible values (graph-based clustering)
- Classifies: correct / conflict / undetermined
- Generates statistics and conflict dataset

**Parameters (in code):**
- `EPSILONS = [0, 0.01, 0.05, 0.1, 0.2]` - error tolerances
- `LANGS = ["en", "fr", "es", "ja"]` - analyzed languages

## Output Files

### 1. dbpedia_cities.json
Raw data from DBpedia:
```json
{
  "_metadata": {"offset": 121},
  "http://dbpedia.org/resource/Beijing": {
    "name": "Beijing",
    "properties": {
      "populationTotal": {
        "en": 21893095.0,
        "fr": 21893095.0,
        "es": 22000000.0,
        "ja": null
      },
      "areaTotal": {
        "en": 16410540000.0,
        "fr": 16410.54,
        "es": null,
        "ja": null
      }
    }
  }
}
```

### 2. analysis_conflicts.json
Full analysis with value classification:
```json
{
  "conflicts": [...],
  "normalization_stats": {
    "0.01": {
      "applied": 205,
      "helped": 74,
      "hurt": 0,
      "rejected": 2,
      "potentials": 287,
      "undetermined": 63
    }
  }
}
```

### 3. conflicts_only.json
Pure conflict dataset (for further analysis):
```json
{
  "epsilon_1pct": {
    "epsilon": 0.01,
    "total_conflicts": 202,
    "conflicts": [
      {
        "city": "Moscow",
        "city_uri": "http://dbpedia.org/resource/Moscow",
        "property": "populationTotal",
        "values": {
          "en": 13010112.0,
          "fr": 12655050.0,
          "es": 12108257.0,
          "ja": 12678079.0
        },
        "original_values": {...},
        "normalized": false,
        "normalization_info": null
      }
    ]
  }
}
```

## Links

- [DBpedia](https://www.dbpedia.org/)
- [SPARQL Endpoint](https://dbpedia.org/sparql)
- [DBpedia Ontology](https://dbpedia.org/ontology/)