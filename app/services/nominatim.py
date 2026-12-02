import json
import os
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


URL_RECHERCHE = "https://nominatim.openstreetmap.org/search"


class GeocodingIndisponible(Exception):
    pass


def chercher_adresses(numero, rue, ville, *, recherche_libre=False):
    user_agent = os.getenv("NOMINATIM_USER_AGENT")
    if not user_agent:
        raise GeocodingIndisponible("NOMINATIM_USER_AGENT est manquant.")

    parametres = {
        "countrycodes": "ca",
        "format": "jsonv2",
        "addressdetails": 1,
        "accept-language": "fr",
        "limit": 10,
    }
    if recherche_libre:
        parametres["q"] = f"{numero} {rue}, {ville}, Québec"
    else:
        parametres.update(street=f"{numero} {rue}", city=ville, state="Québec")

    requete = Request(
        f"{URL_RECHERCHE}?{urlencode(parametres)}",
        headers={"User-Agent": user_agent, "Accept-Language": "fr"},
    )

    try:
        with urlopen(requete, timeout=8) as reponse:
            candidats = json.load(reponse)
    except (URLError, OSError, ValueError) as exc:
        raise GeocodingIndisponible("OpenStreetMap est indisponible.") from exc

    if not isinstance(candidats, list):
        raise GeocodingIndisponible("Réponse inattendue d’OpenStreetMap.")

    return candidats