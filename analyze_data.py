import json
from collections import Counter
import math

JSON_FILE = "dbpedia_cities.json"
OUTPUT_FILE = "analysis_conflicts.json"
CONFLICTS_FILE = "conflicts_only.json"
EPSILONS = [0, 0.01, 0.05, 0.1, 0.2]
LANGS = ["en", "fr", "es", "ja"]

# probuje znormalizowac wartosci przez potegi 10
def try_normalize_values(vals):
    num_vals = {lang: v for lang, v in vals.items() if v is not None and v != 0}
    
    if len(num_vals) < 2:
        return vals, {"applied": False, "multipliers": {}, "potentials": 0}
    
    normalized = dict(vals)
    multipliers = {}
    rejected = {}
    potentials = 0
    
    ref_lang = list(num_vals.keys())[0]
    ref_val = num_vals[ref_lang]
    
    for lang, val in num_vals.items():
        if lang == ref_lang or val == 0 or ref_val == 0:
            continue
        
        ratio = val / ref_val
        if ratio <= 0:
            continue
        
        log_ratio = math.log10(ratio)
        rounded_log = round(log_ratio)
        
        # sprawdza czy wartosc mozna skorygowac potega 10
        if abs(log_ratio - rounded_log) < 0.1:
            potentials += 1
            multiplier = 10 ** (-rounded_log)
            normalized_val = val * multiplier
            relative_diff = abs(normalized_val - ref_val) / ref_val
            
            if relative_diff < 0.2:
                normalized[lang] = normalized_val
                multipliers[lang] = multiplier
            else:
                rejected[lang] = {
                    "original": val,
                    "normalized": normalized_val,
                    "ref": ref_val,
                    "diff": relative_diff
                }
    
    result_info = {
        "applied": bool(multipliers),
        "multipliers": multipliers,
        "potentials": potentials
    }
    if rejected:
        result_info["rejected"] = rejected
    
    return normalized, result_info

# sprawdza czy dwie wartosci maja mniejszy blad niz epsilon
def values_compatible(v1, v2, epsilon):
    if v1 == 0 and v2 == 0:
        return True
    elif v1 == 0 or v2 == 0:
        return False
    else:
        rel_diff = abs(v1 - v2) / max(abs(v1), abs(v2))
        return rel_diff <= epsilon

# uzywa algorytmu bron-kerbosh do sprawdzenia ktora wartosc z 4 wystepuje najczesciej
def find_all_cliques(num_vals, epsilon):
    langs = list(num_vals.keys())
    
    # tworzy graf zgodnosci, klucz=lang, wartosc=set jezykow kompatybilnych
    compatible = {}
    for lang1 in langs:
        compatible[lang1] = set()
        for lang2 in langs:
            if lang1 != lang2 and values_compatible(num_vals[lang1], num_vals[lang2], epsilon):
                compatible[lang1].add(lang2)
    
    cliques = []

     # bron-kerbosch rekurencyjnie znajduje wszystkie maksymalne kliki
    def bron_kerbosch(r, p, x):
        if not p and not x:
            if r:
                cliques.append(set(r))
            return
        
        # pivot optymalizuje przeszukiwanie
        pivot = max(p.union(x), key=lambda v: len(compatible[v].intersection(p))) if p.union(x) else None
        candidates = p - (compatible[pivot] if pivot else set())
        
        for v in list(candidates):
            bron_kerbosch(
                r.union({v}),
                p.intersection(compatible[v]),
                x.intersection(compatible[v])
            )
            p.remove(v)
            x.add(v)
    
    bron_kerbosch(set(), set(langs), set())
    return cliques

# grupuje wartosci na poprawne i sprzeczne
def values_agree(vals, epsilon, try_normalization=True):
    normalization_info = {}
    
    if try_normalization:
        normalized_vals, norm_info = try_normalize_values(vals)
        if norm_info and norm_info.get("applied"):
            normalization_info = norm_info
            vals = normalized_vals
    
    num_vals = {lang: v for lang, v in vals.items() if v is not None}
    if not num_vals:
        return {}, None, {}, normalization_info, False
    
    # znajdz kliki zgodnosci wartosci
    cliques = find_all_cliques(num_vals, epsilon)
    if not cliques:
        cliques = [{lang} for lang in num_vals.keys()]
    
    # sortuj kliki po rozmiarze i priorytecie jezykow
    lang_priority = {"en": 0, "fr": 1, "es": 2, "ja": 3}
    cliques.sort(key=lambda c: (
        -len(c),
        min(lang_priority.get(lang, 999) for lang in c)
    ))
    
    max_size = len(cliques[0])
    top_cliques = [c for c in cliques if len(c) == max_size]
    is_undetermined = len(top_cliques) > 1
    
    # wybierz poprawna wartosc jako najwieksza klike
    correct_group = {lang: num_vals[lang] for lang in cliques[0]}
    correct_value = sum(correct_group.values()) / len(correct_group)
    
    # pozostale kliki to konflikty
    conflict_groups = {}
    for idx, clique in enumerate(cliques[1:], 1):
        conflict_groups[f"conflict_{idx}"] = {lang: num_vals[lang] for lang in clique}
    
    return correct_group, correct_value, conflict_groups, normalization_info, is_undetermined

# sprawdza czy wartosci sa sprzeczne
def extract_conflicts(vals, epsilon):
    normalized_vals, norm_info = try_normalize_values(vals)
    
    num_vals = {lang: v for lang, v in normalized_vals.items() if v is not None}
    if len(num_vals) < 2:
        return None
    
    # sprawdz czy ktoras z par jest sprzeczna
    has_conflict = False
    langs = list(num_vals.keys())
    
    for i in range(len(langs)):
        for j in range(i + 1, len(langs)):
            if not values_compatible(num_vals[langs[i]], num_vals[langs[j]], epsilon):
                has_conflict = True
                break
        if has_conflict:
            break
    
    if not has_conflict:
        return None
    
    return {
        "values": num_vals,
        "original_values": {k: v for k, v in vals.items() if v is not None},
        "normalized": norm_info.get("applied", False),
        "normalization_info": norm_info.get("multipliers", {}) if norm_info.get("applied") else None
    }

# glowna funkcja robi wszystko, dluga bo zbiera statystyki
def analyze_json(file_path, epsilons):
    with open(file_path, "r", encoding="utf-8") as f:
        db = json.load(f)
    
    conflicts_data = []
    stats_results = {epsilon: {lang: Counter() for lang in LANGS} for epsilon in epsilons}
    normalization_stats = {epsilon: {
        "applied": 0,
        "helped": 0,
        "hurt": 0,
        "rejected": 0,
        "total_checks": 0,
        "potentials": 0,
        "undetermined": 0
    } for epsilon in epsilons}
    
    pure_conflicts = {epsilon: [] for epsilon in epsilons}
    
    for city_uri, city_data in db.items():
        if city_uri == "_metadata":
            continue
        
        # iteracja po powierzchni i ludnosci
        for prop_name, vals in city_data["properties"].items():
            for epsilon in epsilons:
                correct_group, correct_value, conflict_groups, norm_info, is_undetermined = values_agree(
                    vals, epsilon, try_normalization=True
                )
                
                # wydziel konflikty
                conflict_info = extract_conflicts(vals, epsilon)
                if conflict_info:
                    pure_conflicts[epsilon].append({
                        "city": city_data["name"],
                        "city_uri": city_uri,
                        "property": prop_name,
                        **conflict_info
                    })
                
                # aktualizuj statystyki normalizacji
                if is_undetermined:
                    normalization_stats[epsilon]["undetermined"] += 1
                
                if norm_info and norm_info.get("applied"):
                    normalization_stats[epsilon]["applied"] += 1
                    
                    if "potentials" in norm_info:
                        normalization_stats[epsilon]["potentials"] += norm_info["potentials"]
                    if "rejected" in norm_info:
                        normalization_stats[epsilon]["rejected"] += len(norm_info["rejected"])
                    
                    # sprawdz czy normalizacja pomogla
                    correct_group_no_norm, _, _, _, _ = values_agree(vals, epsilon, try_normalization=False)
                    
                    if len(correct_group) > len(correct_group_no_norm):
                        normalization_stats[epsilon]["helped"] += 1
                    elif len(correct_group) < len(correct_group_no_norm):
                        normalization_stats[epsilon]["hurt"] += 1
                
                # aktualizuj statystyki dla kazdego jezyka
                for lang in LANGS:
                    v = vals.get(lang)
                    if v is None:
                        stats_results[epsilon][lang]["none"] += 1
                    elif is_undetermined:
                        stats_results[epsilon][lang]["undetermined"] += 1
                    elif lang in correct_group:
                        stats_results[epsilon][lang]["correct"] += 1
                    else:
                        stats_results[epsilon][lang]["conflict"] += 1
                
                num_non_none = len([v for v in vals.values() if v is not None])
                if conflict_groups or len(correct_group) < num_non_none:
                    conflicts_data.append({
                        "city": city_data["name"],
                        "property": prop_name,
                        "original_values": {k: v for k, v in vals.items() if v is not None},
                        "epsilon": epsilon,
                        "correct_group": correct_group,
                        "correct_value": correct_value,
                        "conflict_groups": conflict_groups,
                        "normalization": norm_info,
                        "is_undetermined": is_undetermined
                    })
    
    # zapisz pelna analize
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump({
            "conflicts": conflicts_data,
            "normalization_stats": normalization_stats
        }, f, indent=2, ensure_ascii=False)
    
    # zapisz wynikowy zbior z sprzecznosciami
    conflicts_summary = {}
    for epsilon in epsilons:
        eps_key = f"epsilon_{int(epsilon*100)}pct"
        conflicts_summary[eps_key] = {
            "epsilon": epsilon,
            "total_conflicts": len(pure_conflicts[epsilon]),
            "conflicts": pure_conflicts[epsilon]
        }
    
    with open(CONFLICTS_FILE, "w", encoding="utf-8") as f:
        json.dump(conflicts_summary, f, indent=2, ensure_ascii=False)
    
    # wyniki
    for epsilon in epsilons:
        print(f"\n{'='*80}")
        print(f"EPSILON={epsilon*80:.0f}%")
        print(f"{'='*80}")
        
        print(f"\n{'Lang':<5} {'Correct':>8} {'Conflict':>9} {'None':>7} {'Undeter.':>9} {'Determ.':>9} | %Correct %Conflict")
        print("-" * 80)
        
        for lang in LANGS:
            counts = stats_results[epsilon][lang]
            determined = counts["correct"] + counts["conflict"]
            
            def perc(x):
                return f"{(counts[x]/determined*100):6.1f}%" if determined > 0 else "  0.0%"
            
            print(f"{lang:<5} {counts['correct']:>8} {counts['conflict']:>9} "
                  f"{counts['none']:>7} {counts.get('undetermined', 0):>9} {determined:>9} | "
                  f"{perc('correct')} {perc('conflict')}")
    
    print(f"\n{'='*80}")
    print(f"Results saved to: {OUTPUT_FILE}")
    print(f"Pure conflicts dataset saved to: {CONFLICTS_FILE}")
    
    print(f"\n{'='*80}")
    print(f"CONFLICTS SUMMARY")
    print(f"{'='*80}")
    for epsilon in epsilons:
        eps_key = f"epsilon_{int(epsilon*100)}pct"
        total = len(pure_conflicts[epsilon])
        print(f"  {eps_key}: {total} conflicts")
    print(f"{'='*80}\n")

if __name__ == "__main__":
    analyze_json(JSON_FILE, EPSILONS)