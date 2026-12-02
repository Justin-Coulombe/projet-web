import json
import re
import unicodedata

from app.database.queries.geocoding_cache import obtenir_ou_calculer
from app.services.nominatim import chercher_adresses


TYPES_DE_VOIE = {"rue", "avenue", "boulevard", "chemin", "route", "place", "allee"}
ABREVIATIONS = {
    "av": "avenue",
    "ave": "avenue",
    "boul": "boulevard",
    "blvd": "boulevard",
    "ch": "chemin",
    "st": "saint",
    "ste": "sainte",
}
DIRECTIONS = {
    "o": "ouest", "w": "ouest", "west": "ouest", "ouest": "ouest",
    "e": "est", "east": "est", "est": "est",
    "n": "nord", "north": "nord", "nord": "nord",
    "s": "sud", "south": "sud", "sud": "sud",
}


class AdresseImprecise(ValueError):
    pass


def _nom(valeur):
    texte = unicodedata.normalize("NFKD", str(valeur or "").casefold())
    return "".join(c for c in texte if not unicodedata.combining(c))


def _numero(valeur):
    return re.sub(r"[\s-]", "", str(valeur or "")).casefold()


def _developper_rue(rue):
    return re.sub(
        r"\s+(o|w|e|n|s|west|east|north|south)\.?$",
        lambda match: " " + DIRECTIONS[match[1].lower()],
        rue,
        flags=re.IGNORECASE,
    )


def _composantes_rue(rue):
    mots = re.findall(r"[a-z0-9]+", _nom(_developper_rue(rue or "")))
    mots = [ABREVIATIONS.get(mot, mot) for mot in mots]
    direction = DIRECTIONS.get(mots[-1]) if mots else None
    if direction:
        mots.pop()

    type_voie = None
    if mots and mots[0] in TYPES_DE_VOIE:
        type_voie = mots.pop(0)

    return type_voie, mots, direction


def _score_rue(rue_demandee, rue_trouvee):
    type_demande, nom_demande, direction_demandee = rue_demandee
    type_trouve, nom_trouve, direction_trouvee = _composantes_rue(rue_trouvee)

    if not nom_demande or nom_demande != nom_trouve:
        return None
    if direction_demandee and direction_demandee != direction_trouvee:
        return None
    if type_demande and type_trouve and type_demande != type_trouve:
        return None

    return direction_demandee == direction_trouvee, type_demande == type_trouve


def _municipalite(details):
    return (
        details.get("city")
        or details.get("town")
        or details.get("village")
        or details.get("municipality")
    )


def _selectionner(candidats, numero, rue, ville):
    rue_demandee = _composantes_rue(rue)
    meilleur_score = None
    meilleure_position = None

    for candidat in candidats:
        details = candidat.get("address") or {}
        province = details.get("ISO3166-2-lvl4")
        if (province and province != "CA-QC") or (
            not province and _nom(details.get("state")) != "quebec"
        ):
            continue
        if _nom(_municipalite(details)) != _nom(ville):
            continue
        if _numero(details.get("house_number")) != _numero(numero):
            continue

        rue_trouvee = (
            details.get("road")
            or details.get("pedestrian")
            or details.get("residential")
            or details.get("living_street")
        )
        score_rue = _score_rue(rue_demandee, rue_trouvee)
        if score_rue is None:
            continue

        try:
            latitude = float(candidat["lat"])
            longitude = float(candidat["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            continue

        score = (*score_rue, candidat.get("addresstype") in {"house", "building"})
        if meilleur_score is None or score > meilleur_score:
            meilleur_score = score
            meilleure_position = {
                "latitude": latitude,
                "longitude": longitude,
                "numero_exact": True,
                "adresse_complete": (
                    candidat.get("display_name") or f"{numero} {rue_trouvee}, {ville}"
                ),
            }

    return meilleure_position


def trouver_coordonnees(adresse, ville):
    adresse = " ".join(adresse.split())
    ville = ville.strip()
    match = re.fullmatch(r"(\d+(?:-?[A-Za-z])?),?\s+(.+)", adresse)
    if not match:
        raise AdresseImprecise("Entrez le numéro civique suivi du nom de la rue.")

    numero, rue = match.groups()
    rue = _developper_rue(rue)

    for mode in ("structuree", "libre"):
        cle = json.dumps(["ville-v4", mode, numero, rue, ville], ensure_ascii=False)

        def rechercher():
            candidats = chercher_adresses(
                numero, rue, ville, recherche_libre=mode == "libre"
            )
            return _selectionner(candidats, numero, rue, ville)

        position = obtenir_ou_calculer(cle, rechercher)
        if position:
            return position

    return None
