from flask import current_app, session
from itsdangerous import BadSignature, URLSafeTimedSerializer


def _serializer():
    return URLSafeTimedSerializer(current_app.secret_key, salt="parkshare-geocode-v2")


def _normaliser(texte):
    return " ".join(texte.split()).casefold()


def creer_jeton(adresse, ville, position):
    return _serializer().dumps({
        "user_id": session["user_id"],
        "adresse": _normaliser(adresse),
        "ville": _normaliser(ville),
        "latitude": position["latitude"],
        "longitude": position["longitude"],
    })


def valider_jeton(jeton, adresse, ville):
    if not jeton:
        return None

    try:
        donnees = _serializer().loads(jeton, max_age=1800)
    except BadSignature:
        return None

    if donnees.get("user_id") != session.get("user_id"):
        return None
    if donnees.get("adresse") != _normaliser(adresse):
        return None
    if donnees.get("ville") != _normaliser(ville):
        return None

    latitude = donnees.get("latitude")
    longitude = donnees.get("longitude")
    if not isinstance(latitude, (int, float)) or not -90 <= latitude <= 90:
        return None
    if not isinstance(longitude, (int, float)) or not -180 <= longitude <= 180:
        return None

    return {"latitude": latitude, "longitude": longitude}