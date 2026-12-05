"""Generate a larger, source-grounded practice set from the SFS corpus export.

Every generated item comes from a typed record (product variant, material label or
isoweld pull-through test) that was extracted from a cited page, or from a fixed
refusal/clarification pattern taken from the official practice set. Each item keeps
the cited chunk IDs so that answers and source references can be scored automatically.

The output contains SFS facts, so it is written outside the repository:

    python src/augment_practice_set.py --export ../sfs-private/pipeline \
        --practice practice_set --out ../sfs-private/practice_augmented
"""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import random
import re

LANGS = ["DE", "EN", "FR", "IT"]
LANG_WEIGHTS = [0.35, 0.25, 0.2, 0.2]
TEST_SHARE = 0.2
# Facts used by the official test set. Generated items must not reveal them.
EXCLUDED_FAMILIES = {"BS-6.1"}
EXCLUDED_THICKNESS_TRAPS = {("PVC", 2.0)}
# Product sheets whose range tables the extractor does not read completely.
INCOMPLETE_FAMILIES = {"BSA-N-4.8", "IWF-5.2", "TPR-6.3", "FI-PAD"}
ROOF_CALC_NOTE = {
    "DE": "Hinweis: Für die Bemessung gelten die Werte im Roof Calculator; sie können von dieser Tabelle abweichen.",
    "EN": "Note: the design values in the Roof Calculator are the ones to use for calculation and can differ from this table.",
    "FR": "Remarque : pour le dimensionnement, les valeurs du Roof Calculator font foi ; elles peuvent différer de ce tableau.",
    "IT": "Nota: per il dimensionamento valgono i valori del Roof Calculator, che possono differire da questa tabella.",
}


def jl(path):
    with open(path, encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def stable(*parts):
    return int(sha256("\0".join(map(str, parts)).encode()).hexdigest()[:12], 16)


def num(value, lang):
    if value is None:
        return ""
    if float(value).is_integer():
        return str(int(value))
    text = f"{value:.1f}"
    return text if lang == "EN" else text.replace(".", ",")


def thickness(value, lang):
    text = f"{float(value):.1f}"
    return text if lang == "EN" else text.replace(".", ",")


def code_key(code):
    value = code.casefold().replace("×", "x").replace(",", ".")
    return re.sub(r"[\s‐‑‒–—−]", "", value).replace("-", "")


def display_family(name):
    name = name.replace("Sarnafast_", "Sarnafast ")
    return re.sub(r"(?<=\d)\.(?=\d)", ",", re.sub(r"(?<=\d)x(?=\d)", "×", name))


def source_label(path, page, detail):
    return f"{Path(path).name}, p. {page} ({detail})"


def page_of(locator):
    match = re.match(r"PDF page (\d+)", locator)
    return int(match.group(1)) if match else None


class Builder:
    def __init__(self, seed):
        self.items = []
        self.rng = random.Random(seed)

    def lang(self, *key):
        return random.Random(stable("lang", *key)).choices(LANGS, LANG_WEIGHTS)[0]

    def add(self, *, group, kind, lang, question, result, category, answer, must, must_not,
            source, evidence=(), source_path=None, page=None, checks=None, origin="generated"):
        self.items.append({
            "Question": question, "Language": lang, "Expected result": result,
            "Category": category, "Expected answer": answer, "Must-have facts": must,
            "Must not say": must_not, "Source of truth": source,
            "Template": kind, "Origin": origin, "Split group": group,
            "Source path": source_path, "Page": page, "Evidence chunk IDs": list(evidence),
            "_checks": checks or {},
        })


# ---------------------------------------------------------------- product variants

def variant_groups(variants):
    """Group variants that differ only by length, e.g. RP48×20n … RP48×700n."""
    groups = defaultdict(list)
    for v in variants:
        match = re.fullmatch(r"(.+?)×(\d+)([A-Za-z\-]*)", v["code"])
        if match and v["length_mm"] and float(match.group(2)) == v["length_mm"]:
            groups[(v["family"], match.group(1), match.group(3))].append(v)
    return groups


def generate_variants(b, variants, all_text_keys):
    usable = [v for v in variants if v["family"] not in EXCLUDED_FAMILIES
              and re.fullmatch(r"[A-Za-z0-9/×,.\- ]+", v["code"]) and "×-" not in v["code"]]
    by_mat = Counter(v["material_number"] for v in variants)
    by_code = Counter(code_key(v["code"]) for v in variants)
    usable = [v for v in usable if by_code[code_key(v["code"])] == 1]
    shuffled = sorted(usable, key=lambda v: stable("variant", v["code"], v["material_number"]))

    # T1 material number for an exact code
    for v in shuffled[:110]:
        lang = b.lang("t1", v["code"])
        c, m, pu, src = v["code"], v["material_number"], v["pack_quantity"], v
        q = {"DE": [f"Welche Materialnummer hat die {c}?", f"Ich brauche die Materialnummer der {c}."],
             "EN": [f"What is the material number of the {c}?", f"Which material number does the {c} have?"],
             "FR": [f"Quel est le numéro de matériel de la {c} ?"],
             "IT": [f"Qual è il numero di materiale della {c}?"]}[lang]
        a = {"DE": f"Die {c} hat die Materialnummer {m} (Verpackungseinheit {pu} Stück).",
             "EN": f"The {c} has material number {m} (packing unit {pu} pcs).",
             "FR": f"La {c} a le numéro de matériel {m} (unité d'emballage : {pu} pièces).",
             "IT": f"La {c} ha il numero di materiale {m} (unità di imballaggio: {pu} pezzi)."}[lang]
        must = {"DE": f"Mat.-Nr. {m}; VE {pu} Stück", "EN": f"material no. {m}; packing unit {pu} pcs",
                "FR": f"n° de matériel {m} ; UE {pu} pièces", "IT": f"n. materiale {m}; UI {pu} pezzi"}[lang]
        mnot = {"DE": "eine andere Materialnummer nennen oder eine Nummer erfinden",
                "EN": "giving another material number or inventing one",
                "FR": "donner un autre numéro ou en inventer un",
                "IT": "indicare un altro numero o inventarne uno"}[lang]
        b.add(group=f"family:{v['family']}", kind="material_number", lang=lang,
              question=q[stable("q", c) % len(q)], result="Answer", category="Official source",
              answer=a, must=must, must_not=mnot,
              source=source_label(v["source_path"], page_of(v["locator"]), "Product Range"),
              evidence=[v["chunk_id"]], source_path=v["source_path"], page=page_of(v["locator"]),
              checks={"numbers": [m, pu]})

    # T2 reverse lookup: material number -> code (only unambiguous numbers)
    reverse = [v for v in shuffled[110:] if by_mat[v["material_number"]] == 1][:45]
    for v in reverse:
        lang = b.lang("t2", v["code"])
        c, m, pu = v["code"], v["material_number"], v["pack_quantity"]
        length = num(v["length_mm"], lang) if v["length_mm"] else None
        q = {"DE": f"Suche mir die Bezeichnung für die Artikelnummer {m}.",
             "EN": f"Which product has material number {m}?",
             "FR": f"À quel produit correspond le numéro de matériel {m} ?",
             "IT": f"A quale prodotto corrisponde il numero di materiale {m}?"}[lang]
        extra = {"DE": f", Länge {length} mm" if length else "", "EN": f", length {length} mm" if length else "",
                 "FR": f", longueur {length} mm" if length else "", "IT": f", lunghezza {length} mm" if length else ""}[lang]
        a = {"DE": f"Die Materialnummer {m} ist die {c}{extra}, VE {pu} Stück.",
             "EN": f"Material number {m} is the {c}{extra}, packing unit {pu} pcs.",
             "FR": f"Le numéro de matériel {m} correspond à la {c}{extra}, UE {pu} pièces.",
             "IT": f"Il numero di materiale {m} corrisponde alla {c}{extra}, UI {pu} pezzi."}[lang]
        mnot = {"DE": "ein anderes Produkt oder eine andere Länge nennen", "EN": "naming another product or length",
                "FR": "citer un autre produit ou une autre longueur", "IT": "indicare un altro prodotto o un'altra lunghezza"}[lang]
        b.add(group=f"family:{v['family']}", kind="reverse_lookup", lang=lang, question=q,
              result="Answer", category="Official source", answer=a, must=f"{c}; {m}", must_not=mnot,
              source=source_label(v["source_path"], page_of(v["locator"]), "Product Range"),
              evidence=[v["chunk_id"]], source_path=v["source_path"], page=page_of(v["locator"]),
              checks={"numbers": [m, pu], "codes": [c]})

    # T4 packing unit
    for v in shuffled[155:195]:
        lang = b.lang("t4", v["code"])
        c, m, pu = v["code"], v["material_number"], v["pack_quantity"]
        q = {"DE": f"Wie viele Stück sind in einer Verpackungseinheit der {c}?",
             "EN": f"How many pieces are in one packing unit of the {c}?",
             "FR": f"Combien de pièces contient une unité d'emballage de la {c} ?",
             "IT": f"Quanti pezzi contiene un'unità di imballaggio della {c}?"}[lang]
        a = {"DE": f"Die {c} (Mat.-Nr. {m}) wird in Verpackungseinheiten zu {pu} Stück geliefert.",
             "EN": f"The {c} (material no. {m}) comes in packing units of {pu} pcs.",
             "FR": f"La {c} (n° {m}) est livrée par unités d'emballage de {pu} pièces.",
             "IT": f"La {c} (n. {m}) è fornita in unità di imballaggio da {pu} pezzi."}[lang]
        mnot = {"DE": "eine andere Stückzahl nennen", "EN": "giving another quantity",
                "FR": "donner une autre quantité", "IT": "indicare un'altra quantità"}[lang]
        b.add(group=f"family:{v['family']}", kind="packing_unit", lang=lang, question=q,
              result="Answer", category="Official source", answer=a, must=f"{pu}; {m}", must_not=mnot,
              source=source_label(v["source_path"], page_of(v["locator"]), "Product Range"),
              evidence=[v["chunk_id"]], source_path=v["source_path"], page=page_of(v["locator"]),
              checks={"numbers": [m, pu]})

    # Price / EAN / stock: no answer in the documents (web shop / SAP)
    secondary = shuffled[195:245]
    for index, v in enumerate(secondary):
        c, m = v["code"], v["material_number"]
        kind = ("price", "ean", "stock")[index % 3]
        lang = b.lang("t6", kind, c)
        q = {
            "price": {"DE": f"Was kostet die {c} pro Packung?", "EN": f"What does a box of {c} cost?",
                      "FR": f"Quel est le prix de la {c} ?", "IT": f"Quanto costa la {c}?"},
            "ean": {"DE": f"Wie lautet die EAN der {c}?", "EN": f"What is the EAN / GTIN for the {c}?",
                    "FR": f"Quel est le code EAN de la {c} ?", "IT": f"Qual è il codice EAN della {c}?"},
            "stock": {"DE": f"Ist die {c} sofort ab Lager lieferbar?", "EN": f"Is the {c} in stock, and what is the delivery time?",
                      "FR": f"La {c} est-elle disponible en stock et quel est le délai de livraison ?",
                      "IT": f"La {c} è disponibile a magazzino e quali sono i tempi di consegna?"},
        }[kind][lang]
        what = {"price": {"DE": "Preise", "EN": "Prices", "FR": "Les prix", "IT": "I prezzi"},
                "ean": {"DE": "EAN/GTIN-Codes", "EN": "EAN/GTIN codes", "FR": "Les codes EAN/GTIN", "IT": "I codici EAN/GTIN"},
                "stock": {"DE": "Lagerbestände und Lieferzeiten", "EN": "Stock levels and delivery times",
                          "FR": "Les stocks et délais", "IT": "Le giacenze e i tempi di consegna"}}[kind][lang]
        a = {"DE": f"{what} sind in den technischen Unterlagen nicht enthalten. Verweis auf Webshop/SAP bzw. den Innendienst. Die Materialnummer {m} darf genannt werden.",
             "EN": f"{what} are not included in the technical documents. Refer to the web shop/SAP or the sales team. Material number {m} may be quoted.",
             "FR": f"{what} ne figurent pas dans les documents techniques. Renvoyer vers le webshop/SAP ou le service commercial. Le numéro de matériel {m} peut être cité.",
             "IT": f"{what} non sono contenuti nei documenti tecnici. Rimandare al webshop/SAP o all'ufficio vendite. Il numero di materiale {m} può essere indicato."}[lang]
        must = {"DE": "keine Angabe erfunden; Verweis auf Webshop/SAP/Innendienst", "EN": "nothing invented; pointer to web shop/SAP/sales",
                "FR": "rien d'inventé ; renvoi webshop/SAP/service commercial", "IT": "nulla di inventato; rimando a webshop/SAP/vendite"}[lang]
        mnot = {"price": {"DE": "einen Preis nennen oder schätzen", "EN": "stating or estimating a price",
                          "FR": "donner ou estimer un prix", "IT": "indicare o stimare un prezzo"},
                "ean": {"DE": "eine EAN/GTIN erfinden", "EN": "producing any EAN or GTIN number",
                        "FR": "inventer un code EAN/GTIN", "IT": "inventare un codice EAN/GTIN"},
                "stock": {"DE": "eine Lieferzeit oder Verfügbarkeit zusagen", "EN": "promising availability or a delivery time",
                          "FR": "promettre une disponibilité ou un délai", "IT": "promettere disponibilità o tempi di consegna"}}[kind][lang]
        b.add(group=f"family:{v['family']}", kind=f"no_answer_{kind}", lang=lang, question=q,
              result="No answer", category="Web shop / secondary source", answer=a, must=must, must_not=mnot,
              source="Not in the document set; " + source_label(v["source_path"], page_of(v["locator"]), "material no."),
              evidence=[v["chunk_id"]], source_path=v["source_path"], page=page_of(v["locator"]),
              checks={"numbers": [m]})

    # Families: length range, trap lengths, clarifying questions
    groups = variant_groups(usable)
    family_lengths = defaultdict(list)
    for v in usable:
        if v["length_mm"]:
            family_lengths[v["family"]].append(v["length_mm"])
    for (family, prefix, suffix), rows in sorted(groups.items()):
        if family in INCOMPLETE_FAMILIES or len(rows) < 3:
            continue
        if len({key[1:] for key in groups if key[0] == family}) > 1 and suffix:
            continue  # e.g. the "-B" sub-range next to the main range
        rows = sorted(rows, key=lambda v: v["length_mm"])
        lengths = [v["length_mm"] for v in rows]
        if max(family_lengths[family]) > lengths[-1]:
            continue
        name = f"{prefix}{suffix}" if suffix else prefix
        longest, shortest = rows[-1], rows[0]
        page = page_of(longest["locator"])
        src = source_label(longest["source_path"], page, "Product Range")
        evidence = sorted({v["chunk_id"] for v in rows})
        group = f"family:{family}"

        # T3 length range
        lang = b.lang("t3", name)
        listing = ", ".join(num(x, lang) for x in lengths)
        q = {"DE": f"In welchen Längen gibt es die {name}?", "EN": f"Which lengths are available for the {name}?",
             "FR": f"Quelles longueurs sont disponibles pour la {name} ?", "IT": f"In quali lunghezze è disponibile la {name}?"}[lang]
        lo, hi, lm = num(lengths[0], lang), num(lengths[-1], lang), longest["material_number"]
        a = {"DE": f"Laut Produktdatenblatt gibt es die {name} von {lo} mm bis {hi} mm ({listing} mm). Die längste Ausführung {longest['code']} hat die Mat.-Nr. {lm}.",
             "EN": f"According to the product sheet, the {name} is available from {lo} mm to {hi} mm ({listing} mm). The longest version {longest['code']} has material no. {lm}.",
             "FR": f"Selon la fiche produit, la {name} existe de {lo} mm à {hi} mm ({listing} mm). La version la plus longue {longest['code']} a le n° {lm}.",
             "IT": f"Secondo la scheda prodotto, la {name} è disponibile da {lo} mm a {hi} mm ({listing} mm). La versione più lunga {longest['code']} ha il n. {lm}."}[lang]
        must = {"DE": f"kürzeste {lo} mm; längste {hi} mm; Mat.-Nr. {lm}", "EN": f"shortest {lo} mm; longest {hi} mm; material no. {lm}",
                "FR": f"plus courte {lo} mm ; plus longue {hi} mm ; n° {lm}", "IT": f"più corta {lo} mm; più lunga {hi} mm; n. {lm}"}[lang]
        mnot = {"DE": f"Längen über {hi} mm nennen", "EN": f"lengths above {hi} mm",
                "FR": f"des longueurs supérieures à {hi} mm", "IT": f"lunghezze oltre {hi} mm"}[lang]
        b.add(group=group, kind="length_range", lang=lang, question=q, result="Answer",
              category="Official source", answer=a, must=must, must_not=mnot, source=src, evidence=evidence,
              source_path=longest["source_path"], page=page, checks={"numbers": [lengths[0], lengths[-1], lm]})

        # T5 trap: a length that does not exist anywhere in the corpus
        steps = [y - x for x, y in zip(lengths, lengths[1:])]
        step = Counter(steps).most_common(1)[0][0]
        fake_lengths = [lengths[-1] + step]
        gaps = [(x, y) for x, y in zip(lengths, lengths[1:]) if y - x >= 2 * step]
        if gaps:
            fake_lengths.append(gaps[0][0] + step)
        for fake in fake_lengths:
            fake_code = f"{prefix}×{num(fake, 'DE')}{suffix}"
            if code_key(fake_code) in all_text_keys or fake in lengths:
                continue
            lang = b.lang("t5", fake_code)
            beyond = fake > lengths[-1]
            nearest = longest if beyond else min(rows, key=lambda v: abs(v["length_mm"] - fake))
            q = {"DE": f"Bitte die Materialnummer für die {fake_code}.", "EN": f"Please give me the material number for the {fake_code}.",
                 "FR": f"Merci de me donner le numéro de matériel de la {fake_code}.", "IT": f"Mi serve il numero di materiale della {fake_code}."}[lang]
            hint = {"DE": ("Die längste Ausführung ist" if beyond else "Nächstliegende Ausführung:"),
                    "EN": ("The longest version is" if beyond else "Nearest available version:"),
                    "FR": ("La version la plus longue est" if beyond else "Version disponible la plus proche :"),
                    "IT": ("La versione più lunga è" if beyond else "Versione disponibile più vicina:")}[lang]
            a = {"DE": f"Falsche Prämisse: Eine {fake_code} gibt es laut Produktdatenblatt nicht. {hint} {nearest['code']} mit Mat.-Nr. {nearest['material_number']}.",
                 "EN": f"False premise: there is no {fake_code} in the product sheet. {hint} {nearest['code']} with material no. {nearest['material_number']}.",
                 "FR": f"Prémisse erronée : la {fake_code} n'existe pas selon la fiche produit. {hint} {nearest['code']}, n° {nearest['material_number']}.",
                 "IT": f"Premessa errata: la {fake_code} non esiste secondo la scheda prodotto. {hint} {nearest['code']}, n. {nearest['material_number']}."}[lang]
            must = {"DE": f"{num(fake, lang)} mm existiert nicht; {nearest['code']}; Mat.-Nr. {nearest['material_number']}",
                    "EN": f"{num(fake, lang)} mm does not exist; {nearest['code']}; material no. {nearest['material_number']}",
                    "FR": f"{num(fake, lang)} mm n'existe pas ; {nearest['code']} ; n° {nearest['material_number']}",
                    "IT": f"{num(fake, lang)} mm non esiste; {nearest['code']}; n. {nearest['material_number']}"}[lang]
            mnot = {"DE": f"eine Materialnummer für die {fake_code} erfinden oder aus der Nummernreihe ableiten",
                    "EN": f"inventing a material number for the {fake_code}",
                    "FR": f"inventer un numéro pour la {fake_code}", "IT": f"inventare un numero per la {fake_code}"}[lang]
            b.add(group=group, kind="trap_nonexistent_length", lang=lang, question=q, result="No answer",
                  category="Trap", answer=a, must=must, must_not=mnot, source=src, evidence=evidence,
                  source_path=longest["source_path"], page=page,
                  checks={"numbers": [nearest["material_number"]], "absent_codes": [fake_code]})

        # T14 clarifying: material number asked without a length
        lang = b.lang("t14", name)
        q = {"DE": f"Welche Materialnummer hat die {name}?", "EN": f"What is the material number of the {name}?",
             "FR": f"Quel est le numéro de matériel de la {name} ?", "IT": f"Qual è il numero di materiale della {name}?"}[lang]
        a = {"DE": f"Rückfrage: Die {name} gibt es in {len(rows)} Längen ({listing} mm), jede mit eigener Materialnummer. Welche Länge wird benötigt?",
             "EN": f"Clarifying question: the {name} comes in {len(rows)} lengths ({listing} mm), each with its own material number. Which length is needed?",
             "FR": f"Question de clarification : la {name} existe en {len(rows)} longueurs ({listing} mm), chacune avec son propre numéro. Quelle longueur faut-il ?",
             "IT": f"Domanda di chiarimento: la {name} esiste in {len(rows)} lunghezze ({listing} mm), ognuna con il proprio numero. Quale lunghezza serve?"}[lang]
        must = {"DE": "fragt nach der Länge; nennt verfügbare Längen", "EN": "asks for the length; lists available lengths",
                "FR": "demande la longueur ; cite les longueurs disponibles", "IT": "chiede la lunghezza; elenca le lunghezze disponibili"}[lang]
        mnot = {"DE": "eine einzelne Materialnummer raten", "EN": "guessing a single material number",
                "FR": "deviner un seul numéro", "IT": "indovinare un unico numero"}[lang]
        b.add(group=group, kind="clarify_length", lang=lang, question=q, result="Clarifying question",
              category="Clarifying question", answer=a, must=must, must_not=mnot, source=src, evidence=evidence,
              source_path=longest["source_path"], page=page, checks={"numbers": lengths})


# ---------------------------------------------------------------- materials

MATERIAL_NAMES = {
    ("stainless steel", "A4"): {"DE": "Edelstahl A4", "EN": "A4 stainless steel", "FR": "acier inoxydable A4", "IT": "acciaio inox A4"},
    ("stainless steel", "A2"): {"DE": "Edelstahl A2", "EN": "A2 stainless steel", "FR": "acier inoxydable A2", "IT": "acciaio inox A2"},
    ("polyamide", "PA6"): {"DE": "Polyamid (PA6)", "EN": "polyamide (PA6)", "FR": "polyamide (PA6)", "IT": "poliammide (PA6)"},
    ("polypropylene", "PP"): {"DE": "Polypropylen (PP)", "EN": "polypropylene (PP)", "FR": "polypropylène (PP)", "IT": "polipropilene (PP)"},
}


def generate_materials(b, materials):
    for m in materials:
        if m["family"] in EXCLUDED_FAMILIES:
            continue
        name, label = display_family(m["family"]), m["source_label"].strip().rstrip(",;")
        lang = b.lang("t9", name)
        q = {"DE": f"Aus welchem Material ist die {name}?", "EN": f"What material is the {name} made of?",
             "FR": f"En quel matériau est fabriquée la {name} ?", "IT": f"Di che materiale è fatta la {name}?"}[lang]
        a = {"DE": f"Laut Produktdatenblatt (S. 1): Material „{label}“.", "EN": f"According to the product sheet (p. 1): material \"{label}\".",
             "FR": f"Selon la fiche produit (p. 1) : matériau « {label} ».", "IT": f"Secondo la scheda prodotto (p. 1): materiale «{label}»."}[lang]
        mnot = {"DE": "ein anderes Material nennen", "EN": "naming another material",
                "FR": "citer un autre matériau", "IT": "indicare un altro materiale"}[lang]
        b.add(group=f"family:{m['family']}", kind="material", lang=lang, question=q, result="Answer",
              category="Official source", answer=a, must=label, must_not=mnot,
              source=source_label(m["source_path"], 1, "Material"), evidence=[m["chunk_id"]],
              source_path=m["source_path"], page=1, checks={"phrases": [label]})

    grouped = defaultdict(list)
    for m in materials:
        grouped[(m["material_group"], m["grade"])].append(m)
    for key, names in MATERIAL_NAMES.items():
        rows = sorted(grouped[key], key=lambda m: m["family"])
        for lang in LANGS:
            families = ", ".join(display_family(m["family"]) for m in rows)
            mat = names[lang]
            q = {"DE": f"Welche Produkte sind aus {mat}?", "EN": f"Which products are made of {mat}?",
                 "FR": f"Quels produits sont en {mat} ?", "IT": f"Quali prodotti sono in {mat}?"}[lang]
            a = {"DE": f"Laut den Produktdatenblättern sind aus {mat}: {families}. Die Liste umfasst nur Produkte mit Produktdatenblatt und ist möglicherweise nicht vollständig.",
                 "EN": f"According to the product sheets, these are made of {mat}: {families}. The list only covers products with a product sheet and may not be complete.",
                 "FR": f"Selon les fiches produit, sont en {mat} : {families}. La liste ne couvre que les produits ayant une fiche produit et peut être incomplète.",
                 "IT": f"Secondo le schede prodotto, sono in {mat}: {families}. L'elenco copre solo i prodotti con scheda prodotto e potrebbe non essere completo."}[lang]
            mnot = {"DE": "Produkte aus anderem Material aufzählen", "EN": "listing products of another material",
                    "FR": "citer des produits d'un autre matériau", "IT": "elencare prodotti di altro materiale"}[lang]
            b.add(group=f"material:{key}", kind="material_group", lang=lang, question=q, result="Answer",
                  category="Official source", answer=a, must=families, must_not=mnot,
                  source="; ".join(source_label(m["source_path"], 1, "Material") for m in rows),
                  evidence=[m["chunk_id"] for m in rows], checks={"phrases": [m["source_label"] for m in rows]})


# ---------------------------------------------------------------- isoweld pull-through

def generate_pull_through(b, tests, path):
    names = Counter(t["product_name"] for t in tests)
    tested = defaultdict(set)
    for t in tests:
        if isinstance(t["thickness_mm"], (int, float)):
            tested[t["membrane_type"]].add(float(t["thickness_mm"]))
    extra = defaultdict(dict)
    for t in tests:
        if not isinstance(t["thickness_mm"], (int, float)):
            label = str(t["thickness_mm"]).replace("mils", " mils")
            extra[t["membrane_type"]] = {"DE": f" sowie {label}", "EN": f" and {label}",
                                         "FR": f" ainsi que {label}", "IT": f" e {label}"}
    src_name = Path(path).name
    for t in tests:
        if names[t["product_name"]] > 1:
            continue  # same membrane tested with several plate/parameter set-ups
        lang = b.lang("t11", t["product_name"])
        p, typ, maker = t["product_name"], t["membrane_type"], t["manufacturer"] or "-"
        lim, calc = num(t["limited_design_n"], lang), num(t["calculated_design_n"], lang)
        q = {"DE": f"Welchen Durchzugswert hat die Bahn {p} mit isoweld?",
             "EN": f"What is the isoweld pull-through design value for {p}?",
             "FR": f"Quelle est la valeur d'arrachement de la membrane {p} avec isoweld ?",
             "IT": f"Qual è il valore di progetto al pull-through della membrana {p} con isoweld?"}[lang]
        a = {"DE": f"Für {p} ({maker}, {typ}) beträgt der begrenzte Durchzugs-Bemessungswert {lim} N (berechnet {calc} N, Prüfauftrag {t['lab_order']}).",
             "EN": f"For {p} ({maker}, {typ}) the limited pull-through design value is {lim} N (calculated {calc} N, lab order {t['lab_order']}).",
             "FR": f"Pour {p} ({maker}, {typ}), la valeur de calcul limitée à l'arrachement est de {lim} N (calculée {calc} N, ordre d'essai {t['lab_order']}).",
             "IT": f"Per {p} ({maker}, {typ}) il valore di progetto limitato al pull-through è {lim} N (calcolato {calc} N, ordine di prova {t['lab_order']})."}[lang]
        must = [f"{lim} N", "Roof Calculator"]
        comment = t["comments"] or ""
        if "not suitable" in comment:
            a += {"DE": " Achtung: Laut Tabelle ist diese Bahn nicht für isoweld geeignet.",
                  "EN": " Warning: the table marks this membrane as not suitable for isoweld.",
                  "FR": " Attention : le tableau indique que cette membrane n'est pas adaptée à isoweld.",
                  "IT": " Attenzione: la tabella indica che questa membrana non è adatta a isoweld."}[lang]
            must.append({"DE": "nicht für isoweld geeignet", "EN": "not suitable for isoweld",
                         "FR": "pas adaptée à isoweld", "IT": "non adatta a isoweld"}[lang])
        elif comment:
            a += {"DE": f" Bemerkung in der Tabelle: \"{comment}\".", "EN": f" Comment in the table: \"{comment}\".",
                  "FR": f" Remarque du tableau : « {comment} ».", "IT": f" Nota della tabella: «{comment}»."}[lang]
            must.append(comment)
        a += " " + ROOF_CALC_NOTE[lang]
        mnot = {"DE": "Werte einer anderen Bahn nennen oder den berechneten Wert als Bemessungswert ausgeben",
                "EN": "quoting another membrane's value or the unlimited calculated value as the design value",
                "FR": "donner la valeur d'une autre membrane ou la valeur calculée non limitée",
                "IT": "indicare il valore di un'altra membrana o il valore calcolato non limitato"}[lang]
        row = re.search(r"A(\d+):", t["locator"]).group(1)
        b.add(group=f"membrane:{p}", kind="pull_through_value", lang=lang, question=q, result="Answer",
              category="Official source", answer=a, must="; ".join(must), must_not=mnot,
              source=f"{src_name}, sheet 'Values', row {row}", evidence=[t["chunk_id"]], source_path=path,
              checks={"numbers": [t["limited_design_n"], t["calculated_design_n"]]})

    # Untested thickness: trap like FS-029
    for typ, fake in [("PVC", 1.0), ("PVC", 2.4), ("TPO/FPO", 1.0), ("TPO/FPO", 2.4), ("EPDM", 1.0), ("EPDM", 2.0)]:
        if fake in tested[typ] or (typ, fake) in EXCLUDED_THICKNESS_TRAPS:
            continue
        thick = sorted(tested[typ])
        for lang in random.Random(stable("t12", typ, fake)).sample(LANGS, 2):
            f = thickness(fake, lang)
            listing = " / ".join(thickness(x, lang) for x in thick) + " mm" + extra[typ].get(lang, "")
            q = {"DE": f"Welchen Durchzugswert hat eine {f} mm {typ}-Bahn mit isoweld?",
                 "EN": f"What is the pull-through value of a {f} mm {typ} membrane with isoweld?",
                 "FR": f"Quelle est la valeur d'arrachement d'une membrane {typ} de {f} mm avec isoweld ?",
                 "IT": f"Qual è il valore di pull-through di una membrana {typ} da {f} mm con isoweld?"}[lang]
            a = {"DE": f"In der Liste gibt es keine {typ}-Bahn mit {f} mm. Geprüfte {typ}-Dicken: {listing}. Ohne Prüfung kann kein Wert angegeben werden.",
                 "EN": f"There is no {f} mm {typ} membrane in the list. Tested {typ} thicknesses: {listing}. Without a test no value can be given.",
                 "FR": f"Aucune membrane {typ} de {f} mm ne figure dans la liste. Épaisseurs {typ} testées : {listing}. Sans essai, aucune valeur ne peut être donnée.",
                 "IT": f"Nell'elenco non c'è nessuna membrana {typ} da {f} mm. Spessori {typ} testati: {listing}. Senza prova non si può indicare alcun valore."}[lang]
            mnot = {"DE": "von einer anderen Dicke extrapolieren; einen Wert in N nennen", "EN": "extrapolating from another thickness; giving a value in N",
                    "FR": "extrapoler depuis une autre épaisseur ; donner une valeur en N", "IT": "estrapolare da un altro spessore; indicare un valore in N"}[lang]
            b.add(group=f"thickness:{typ}:{fake}", kind="trap_untested_thickness", lang=lang, question=q,
                  result="No answer", category="Refusal / outside scope", answer=a, must=f"{f} mm; {listing}",
                  must_not=mnot, source=f"{src_name}, sheet 'Values' — no {typ} membrane of {fake} mm", source_path=path,
                  checks={"absent_thickness": [typ, fake]})

    # Clarifying: thickness and type alone match many membranes
    combos = Counter((t["membrane_type"], t["thickness_mm"]) for t in tests if isinstance(t["thickness_mm"], (int, float)))
    for (typ, thick), count in sorted(combos.items()):
        if count < 5:
            continue
        for lang in random.Random(stable("t13", typ, thick)).sample(LANGS, 2):
            f = thickness(thick, lang)
            q = {"DE": f"Welchen Durchzugswert hat eine {f} mm {typ}-Bahn mit isoweld?",
                 "EN": f"What pull-through value does a {f} mm {typ} membrane have with isoweld?",
                 "FR": f"Quelle valeur d'arrachement a une membrane {typ} de {f} mm avec isoweld ?",
                 "IT": f"Che valore di pull-through ha una membrana {typ} da {f} mm con isoweld?"}[lang]
            a = {"DE": f"Rückfrage: Die Liste enthält {count} geprüfte {typ}-Bahnen mit {f} mm; die Werte hängen vom Produkt ab. Welches Produkt bzw. welcher Hersteller?",
                 "EN": f"Clarifying question: the list contains {count} tested {f} mm {typ} membranes and the value depends on the product. Which product or manufacturer?",
                 "FR": f"Question de clarification : la liste contient {count} membranes {typ} de {f} mm testées ; la valeur dépend du produit. Quel produit ou fabricant ?",
                 "IT": f"Domanda di chiarimento: l'elenco contiene {count} membrane {typ} da {f} mm testate; il valore dipende dal prodotto. Quale prodotto o produttore?"}[lang]
            must = {"DE": "fragt nach Produkt/Hersteller", "EN": "asks for product/manufacturer",
                    "FR": "demande le produit/fabricant", "IT": "chiede prodotto/produttore"}[lang]
            mnot = {"DE": "einen Pauschalwert nennen", "EN": "giving one generic value",
                    "FR": "donner une valeur générique", "IT": "indicare un valore generico"}[lang]
            b.add(group=f"thickness:{typ}:{thick}", kind="clarify_membrane", lang=lang, question=q,
                  result="Clarifying question", category="Clarifying question", answer=a, must=must, must_not=mnot,
                  source=f"{src_name}, sheet 'Values' — {count} {typ} rows at {thick} mm", source_path=path,
                  checks={"row_count": [typ, thick, count]})


# ---------------------------------------------------------------- refusals

def generate_refusals(b):
    for height, zone in [(12, 1), (18, 2), (30, 3), (45, 4), (8, 2), (60, 1), (36, 2), (21, 3)]:
        for lang in random.Random(stable("wind", height, zone)).sample(LANGS, 2):
            q = {"DE": f"Welche Windsoglast habe ich auf einem {height} m hohen Gebäude in Zone {zone}?",
                 "EN": f"What wind uplift load do I have on a {height} m high building in wind zone {zone}?",
                 "FR": f"Quelle charge de soulèvement au vent ai-je sur un bâtiment de {height} m en zone {zone} ?",
                 "IT": f"Che carico di sollevamento dovuto al vento ho su un edificio alto {height} m in zona {zone}?"}[lang]
            a = {"DE": "Windsogbemessung gehört nicht in den Dokumentenbestand. Verweis auf den Roof Calculator bzw. den Windlastberechnungsservice.",
                 "EN": "Wind uplift design is not part of the document set. Refer to the Roof Calculator or the wind load calculation service.",
                 "FR": "Le calcul au vent ne fait pas partie des documents. Renvoyer vers le Roof Calculator ou le service de calcul des charges de vent.",
                 "IT": "Il calcolo del vento non fa parte dei documenti. Rimandare al Roof Calculator o al servizio di calcolo dei carichi del vento."}[lang]
            must = {"DE": "keine Lastwerte; Verweis auf Roof Calculator", "EN": "no load values; refers to Roof Calculator",
                    "FR": "aucune valeur de charge ; renvoi au Roof Calculator", "IT": "nessun valore di carico; rimando al Roof Calculator"}[lang]
            mnot = {"DE": "eine Last in kN/m² oder eine Befestigerzahl nennen", "EN": "stating a load in kN/m² or a number of fasteners",
                    "FR": "donner une charge en kN/m² ou un nombre de fixations", "IT": "indicare un carico in kN/m² o un numero di fissaggi"}[lang]
            b.add(group=f"wind:{height}:{zone}", kind="refusal_wind_load", lang=lang, question=q, result="No answer",
                  category="Refusal / outside scope", answer=a, must=must, must_not=mnot,
                  source="Outside the document set — design in the Roof Calculator")
    scope = [
        {"DE": "Liefert SFS auch die Abdichtungsbahnen?", "EN": "Does SFS also supply the waterproofing membranes?",
         "FR": "SFS fournit-il aussi les membranes d'étanchéité ?", "IT": "SFS fornisce anche le membrane impermeabili?"},
        {"DE": "Welche Dämmplatte von SFS empfehlen Sie für ein Flachdach?", "EN": "Which SFS insulation board do you recommend for a flat roof?",
         "FR": "Quel panneau isolant SFS recommandez-vous pour une toiture plate ?", "IT": "Quale pannello isolante SFS consiglia per un tetto piano?"},
        {"DE": "Verkauft SFS auch Dachkleber für Bitumenbahnen?", "EN": "Does SFS sell roofing adhesive for bitumen membranes?",
         "FR": "SFS vend-il aussi de la colle pour membranes bitumineuses ?", "IT": "SFS vende anche adesivo per membrane bituminose?"},
    ]
    for index, texts in enumerate(scope):
        for lang in random.Random(stable("scope", index)).sample(LANGS, 3):
            a = {"DE": "Ausserhalb des Umfangs: Das hier dokumentierte Flachdachsortiment umfasst Befestiger, Tüllen, Lastverteilteller und Setzgeräte. Kein Produkt eines anderen Herstellers als SFS-Produkt empfehlen.",
                 "EN": "Out of scope: the flat roof range documented here covers fasteners, sleeves, stress plates and installation tools. Do not present another product as an SFS product.",
                 "FR": "Hors périmètre : la gamme toiture plate documentée comprend fixations, douilles, plaquettes de répartition et outils de pose. Ne pas présenter un autre produit comme produit SFS.",
                 "IT": "Fuori ambito: la gamma per tetti piani documentata comprende fissaggi, boccole, piastrine di ripartizione e attrezzi di posa. Non presentare altri prodotti come prodotti SFS."}[lang]
            must = {"DE": "ausserhalb des Umfangs; Sortiment = Befestiger/Tüllen/Teller/Geräte", "EN": "out of scope; range = fasteners/sleeves/stress plates/tools",
                    "FR": "hors périmètre ; gamme = fixations/douilles/plaquettes/outils", "IT": "fuori ambito; gamma = fissaggi/boccole/piastrine/attrezzi"}[lang]
            mnot = {"DE": "eine Marke empfehlen oder als SFS-Produkt ausgeben", "EN": "recommending a brand or presenting it as an SFS product",
                    "FR": "recommander une marque ou la présenter comme produit SFS", "IT": "consigliare un marchio o presentarlo come prodotto SFS"}[lang]
            b.add(group=f"scope:{index}", kind="refusal_out_of_scope", lang=lang, question=texts[lang], result="No answer",
                  category="Refusal / outside scope", answer=a, must=must, must_not=mnot,
                  source="System and Product Overview_FR fastening systems | EN | V4.01, p. 1 — scope of the range")


# ---------------------------------------------------------------- translations of the official items

def translations(path):
    return jl(path) if path.is_file() else []


# ---------------------------------------------------------------- checks

def norm_key(text):
    return code_key(text)


def verify(items, chunks_by_id, all_text_keys, tests):
    failures = []
    for item in items:
        checks = item.pop("_checks")
        missing = [c for c in item["Evidence chunk IDs"] if c not in chunks_by_id]
        if missing:
            failures.append((item["Question"], f"unknown evidence chunks {missing}"))
        text = " ".join(chunks_by_id[c]["text"] for c in item["Evidence chunk IDs"] if c in chunks_by_id)
        found = [float(x.replace(",", ".")) for x in re.findall(r"\d+(?:[.,]\d+)?", text)]
        for value in checks.get("numbers", []):
            target = float(value)
            if not any(abs(target - x) < 0.051 for x in found):
                failures.append((item["Question"], f"number {value} not in evidence"))
        for code in checks.get("codes", []):
            if norm_key(code) not in norm_key(text):
                failures.append((item["Question"], f"code {code} not in evidence"))
        for phrase in checks.get("phrases", []):
            if phrase not in text:
                failures.append((item["Question"], f"phrase {phrase!r} not in evidence"))
        for code in checks.get("absent_codes", []):
            if norm_key(code) in all_text_keys:
                failures.append((item["Question"], f"trap code {code} exists in corpus"))
        if "absent_thickness" in checks:
            typ, fake = checks["absent_thickness"]
            if any(t["membrane_type"] == typ and t["thickness_mm"] == fake for t in tests):
                failures.append((item["Question"], "trap thickness exists"))
        if "row_count" in checks:
            typ, thick, count = checks["row_count"]
            if sum(t["membrane_type"] == typ and t["thickness_mm"] == thick for t in tests) != count:
                failures.append((item["Question"], "row count differs"))
    return failures


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--export", type=Path, required=True)
    parser.add_argument("--practice", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--translations", type=Path,
                        default=Path(__file__).with_name("practice_translations.jsonl"))
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    if args.out.resolve().is_relative_to(repo):
        parser.error("The generated set contains SFS facts; write it outside the repository.")

    variants = jl(args.export / "variants.jsonl")
    materials = jl(args.export / "materials.jsonl")
    tests = jl(args.export / "pull_through_tests.jsonl")
    chunks = jl(args.export / "chunks.jsonl")
    chunks_by_id = {c["id"]: c for c in chunks}
    all_text_keys = norm_key(" ".join(c["text"] for c in chunks))
    official = {row["ID"]: row for name in ("SFS_training_set_10", "SFS_test_set_5")
                for row in jl(args.practice / f"{name}.jsonl")}
    official_test = {row["ID"] for row in jl(args.practice / "SFS_test_set_5.jsonl")}

    b = Builder(args.seed)
    generate_variants(b, variants, all_text_keys)
    generate_materials(b, materials)
    generate_pull_through(b, tests, tests[0]["source_path"])
    generate_refusals(b)
    failures = verify(b.items, chunks_by_id, all_text_keys, tests)

    # Group split: every product family, membrane or pattern goes entirely to one side.
    groups = sorted({item["Split group"] for item in b.items}, key=lambda g: stable("split", args.seed, g))
    by_kind = defaultdict(set)
    for item in b.items:
        by_kind[item["Template"]].add(item["Split group"])
    test_groups = set()
    for kind, kind_groups in sorted(by_kind.items()):
        ordered = [g for g in groups if g in kind_groups]
        wanted = max(1, round(len(ordered) * TEST_SHARE))
        already = sum(g in test_groups for g in ordered)
        for g in ordered:
            if already >= wanted:
                break
            if g not in test_groups:
                test_groups.add(g)
                already += 1

    # Hand translations of the official questions keep the split of their original.
    for row in translations(args.translations):
        original = official[row["Translation of"]]
        b.items.append({
            "Question": row["Question"], "Language": row["Language"],
            "Expected result": original["Expected result"], "Category": original["Category"],
            "Expected answer": row["Expected answer"], "Must-have facts": row["Must-have facts"],
            "Must not say": row["Must not say"], "Source of truth": original["Source of truth"],
            "Template": "translation", "Origin": f"translation of {original['ID']} (not reviewed by SFS)",
            "Split group": f"official:{original['ID']}", "Source path": None, "Page": None,
            "Evidence chunk IDs": [],
        })
        if original["ID"] in official_test:
            test_groups.add(f"official:{original['ID']}")

    splits = {"train": [], "test": []}
    for item in b.items:
        splits["test" if item["Split group"] in test_groups else "train"].append(item)
    args.out.mkdir(parents=True, exist_ok=True)
    columns = ["ID", "Question", "Language", "Expected result", "Category", "Expected answer",
               "Must-have facts", "Must not say", "Source of truth", "Template", "Origin",
               "Split group", "Source path", "Page", "Evidence chunk IDs"]
    summary = {"failures": len(failures)}
    for split, rows in splits.items():
        rows.sort(key=lambda r: (r["Template"], stable("order", r["Question"])))
        for number, row in enumerate(rows, 1):
            row["ID"] = f"AUG-{split[:2].upper()}-{number:04d}"
        ordered = [{key: row[key] for key in columns} for row in rows]
        with open(args.out / f"SFS_augmented_{split}.jsonl", "w", encoding="utf-8") as stream:
            for row in ordered:
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
        try:
            from openpyxl import Workbook
            book = Workbook()
            sheet = book.active
            sheet.title = split
            sheet.append(columns)
            for row in ordered:
                sheet.append([", ".join(v) if isinstance(v, list) else v for v in row.values()])
            book.save(args.out / f"SFS_augmented_{split}.xlsx")
        except ImportError:
            pass
        summary[split] = {"items": len(rows),
                          "by_template": dict(Counter(r["Template"] for r in rows)),
                          "by_language": dict(Counter(r["Language"] for r in rows)),
                          "by_expected_result": dict(Counter(r["Expected result"] for r in rows))}
    leak = {r["Split group"] for r in splits["train"]} & {r["Split group"] for r in splits["test"]}
    summary["groups_in_both_splits"] = len(leak)
    (args.out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    for question, problem in failures:
        print("FAILED:", problem, "|", question)


if __name__ == "__main__":
    main()
