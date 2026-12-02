import math
from datetime import datetime

from flask import Blueprint, jsonify, request

from app.form_validation import CITIES
from app.routes.auth import login_required
from app.services.geocoding import AdresseImprecise, trouver_coordonnees
from app.services.geocoding_token import creer_jeton
from app.services.nominatim import GeocodingIndisponible
from app.services.stationnement import rechercher_sur_carte


Bp_api = Blueprint("API", __name__)


def _date(valeur):
    if not valeur:
        return None
    return datetime.strptime(valeur, "%Y-%m-%dT%H:%M").strftime("%Y-%m-%d %H:%M")


def _erreur_geocodage(message, status, champ=None):
    corps = {"ok": False, "success": False, "message": message}
    if champ:
        corps["errors"] = {champ: message}
    return jsonify(corps), status


@Bp_api.route("/geocode", methods=["POST"])
@login_required
def verifier_adresse():
    donnees = request.get_json(silent=True)
    if not isinstance(donnees, dict):
        return _erreur_geocodage("JSON invalide.", 400, "_form")

    adresse = donnees.get("adresse")
    ville = donnees.get("ville")

    if not isinstance(adresse, str) or not 5 <= len(adresse.strip()) <= 200:
        return _erreur_geocodage("Entrez une adresse valide.", 400, "adresse")
    if not isinstance(ville, str) or ville.strip() not in CITIES:
        return _erreur_geocodage("Sélectionnez une ville valide.", 400, "ville")

    adresse = adresse.strip()
    ville = ville.strip()
    try:
        position = trouver_coordonnees(adresse, ville)
    except AdresseImprecise as exc:
        return _erreur_geocodage(str(exc), 422, "adresse")
    except GeocodingIndisponible:
        return _erreur_geocodage("Géocodage indisponible, réessayez.", 503)

    if position is None:
        return _erreur_geocodage(
            f"Adresse introuvable à {ville}. Vérifiez le numéro et la rue.",
            422,
            "adresse",
        )

    return jsonify(
        ok=True,
        success=True,
        **position,
        token=creer_jeton(adresse, ville, position),
    )


@Bp_api.route("/publications/map", methods=["GET"])
def publications_map():
    ville = request.args.get("ville", "").strip()
    if ville and ville not in CITIES:
        return jsonify(error="Ville invalide"), 400

    try:
        south, north, west, east = (
            float(request.args[k]) for k in ("south", "north", "west", "east")
        )
        if not all(math.isfinite(v) for v in (south, north, west, east)):
            raise ValueError()
        if not (-90 <= south < north <= 90 and -180 <= west < east <= 180):
            raise ValueError()
    except (ValueError, KeyError, TypeError):
        return jsonify(error="Limites géographiques invalides."), 400

    emplacement = request.args.get("filter", "Tous")
    if emplacement not in {"Tous", "Intérieur", "Extérieur"}:
        return jsonify(error="Type de stationnement invalide."), 400

    try:
        debut = _date(request.args.get("debut"))
        fin = _date(request.args.get("fin"))
        if debut and fin and debut > fin:
            raise ValueError()
    except ValueError:
        return jsonify(error="Dates de recherche invalides."), 400

    return jsonify(rechercher_sur_carte(
        south=south, north=north, west=west, east=east,
        emplacement=emplacement, debut=debut, fin=fin, ville=ville or None,
    ))


def paginate_data(data, perpage):
    if data is None:
        return []
    if len(data) <= perpage or perpage <= 0:
        return [list(data)]
    return [data[i:i + perpage] for i in range(0, len(data), perpage)]