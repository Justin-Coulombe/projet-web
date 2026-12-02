import json
import re
import unicodedata

from app.database.queries.geocoding_cache import obtenir_ou_calculer
from app.services.nominatim import chercher_adresses


ABREVIATIONS = {
    "av": "avenue",
    "boul": "boulevard",
    "ch": "chemin",
    "st": "saint",
    "ste": "sainte",
}

ARRONDISSEMENTS_SAGUENAY = {"chicoutimi", "jonquiere", "la baie"}


class AdresseImprecise(ValueError):
    pass


def _nom(valeur):
    texte = unicodedata.normalize("NFKD", str(valeur or "").casefold())
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    mots = re.findall(r"[a-z0-9]+", texte)
    return " ".join(ABREVIATIONS.get(mot, mot) for mot in mots)


def _municipalite(details):
    ville = (
        details.get("city")
        or details.get("town")
        or details.get("village")
        or details.get("municipality")
    )
    if _nom(ville) in ARRONDISSEMENTS_SAGUENAY:
        return "Saguenay"
    return ville


def _selectionner(candidats, numero, rue, ville):
    positions = {}
    autres_villes = set()
    rue_demandee = _nom(rue)
    ville_demandee = _nom(ville)

    for candidat in candidats:
        details = candidat.get("address") or {}
        province = details.get("ISO3166-2-lvl4")

        if province:
            if province != "CA-QC":
                continue
        elif _nom(details.get("state")) != "quebec":
            continue

        if str(details.get("house_number", "")).strip().casefold() != numero.casefold():
            continue
        if _nom(details.get("road")) != rue_demandee:
            continue

        municipalite = _municipalite(details)
        if _nom(municipalite) != ville_demandee:
            if municipalite:
                autres_villes.add(municipalite)
            continue

        try:
            latitude = float(candidat["lat"])
            longitude = float(candidat["lon"])
        except (KeyError, TypeError, ValueError):
            continue

        if -90 <= latitude <= 90 and -180 <= longitude <= 180:
            positions[latitude, longitude] = {
                "latitude": latitude,
                "longitude": longitude,
                "numero_exact": True,
                "adresse_complete": (
                    candidat.get("display_name") or f"{numero} {rue}, {ville}"
                ),
            }

    if len(positions) == 1:
        return next(iter(positions.values()))
    if positions:
        return {"erreur": "Plusieurs emplacements correspondent. Précisez le nom complet de la rue."}
    if len(autres_villes) == 1:
        autre = autres_villes.pop()
        return {"erreur": f"Cette adresse a été trouvée à {autre}. Vérifiez la ville sélectionnée."}
    return None


def trouver_coordonnees(adresse, ville):
    adresse = " ".join(adresse.split())
    ville = ville.strip()
    match = re.fullmatch(r"(\d+[A-Za-z]?)\s*,?\s+(.+)", adresse)

    if not match:
        raise AdresseImprecise("Entrez le numéro civique suivi du nom de la rue.")

    numero, rue = match.groups()
    cle = json.dumps(["ville-v2", adresse.casefold(), ville.casefold()])

    def rechercher():
        candidats = chercher_adresses(numero, rue, ville)
        return _selectionner(candidats, numero, rue, ville)

    resultat = obtenir_ou_calculer(cle, rechercher)
    if resultat and "erreur" in resultat:
        raise AdresseImprecise(resultat["erreur"])
    return resultat