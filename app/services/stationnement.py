import logging
import os
import sqlite3
import uuid
from pathlib import Path

from flask import current_app

from app.database.queries import publications, reservations
from app.services.geocoding_token import valider_jeton


logger = logging.getLogger(__name__)


class AdresseNonVerifiee(ValueError):
    pass


class EnregistrementImpossible(Exception):
    pass


class SuppressionImpossible(Exception):
    pass


def obtenir(publication_id):
    return publications.get_publications_by_id(publication_id)


def obtenir_pour_proprietaire(publication_id, user_id):
    publication = obtenir(publication_id)
    if publication and publication.author_id == user_id:
        return publication
    return None


def a_des_coordonnees(publication_id):
    coords = publications.get_publication_coordinates(publication_id)
    return bool(coords and coords[0] is not None and coords[1] is not None)


def rechercher_sur_carte(**filtres):
    return publications.get_publications_in_bounds(**filtres)


def _position_verifiee(data, jeton):
    position = valider_jeton(jeton, data["adresse"], data["ville"])
    if position is None:
        raise AdresseNonVerifiee("Vérifiez l'adresse sur la carte avant d'enregistrer.")
    return position


def _dossier_images():
    return Path(current_app.static_folder) / "img" / "stationnement"


def _enregistrer_photo(contenu, enregistrer_en_bd):
    dossier = _dossier_images()
    nom = f"{uuid.uuid4().hex}.jpg"
    chemin = dossier / nom

    try:
        dossier.mkdir(parents=True, exist_ok=True)
        chemin.write_bytes(contenu)
        enregistrer_en_bd(nom)
    except (OSError, sqlite3.Error) as exc:
        logger.exception("Échec de l'enregistrement du stationnement")
        try:
            chemin.unlink(missing_ok=True)
        except OSError:
            logger.warning("Impossible de nettoyer la photo %s", nom, exc_info=True)
        raise EnregistrementImpossible from exc


def creer(data, photo, user_id, jeton):
    position = _position_verifiee(data, jeton)

    def inserer(nom):
        publications.ajouter_stationnement(
            data["adresse"], data["prix"], data["place"], data["ville"],
            data["emplacement"], nom, user_id,
            position["latitude"], position["longitude"],
        )

    _enregistrer_photo(photo, inserer)


def modifier(publication, data, jeton):
    emplacement_modifie = (
        data["adresse"] != publication.address.strip()
        or data["ville"] != publication.city.strip()
    )
    position = {}
    if emplacement_modifie or not a_des_coordonnees(publication.id):
        position = _position_verifiee(data, jeton)

    try:
        publications.update_publication(
            publication.id, data["adresse"], data["prix"], data["place"],
            data["ville"], data["emplacement"],
            latitude=position.get("latitude"),
            longitude=position.get("longitude"),
        )
    except sqlite3.Error as exc:
        logger.exception("Échec de la modification du stationnement")
        raise EnregistrementImpossible from exc


def changer_photo(publication, photo):
    def enregistrer(nom):
        publications.update_image(publication.id, nom)

    _enregistrer_photo(photo, enregistrer)
    if publication.img:
        ancienne = _dossier_images() / os.path.basename(publication.img)
        try:
            ancienne.unlink(missing_ok=True)
        except OSError:
            logger.warning("Impossible de supprimer %s", ancienne, exc_info=True)


def supprimer(publication_id, user_id):
    try:
        publications.delete_publication(publication_id, user_id)
    except sqlite3.IntegrityError as exc:
        raise SuppressionImpossible("Impossible de supprimer : des réservations existent.") from exc


def reserver(user_id, debut, fin, publication_id):
    try:
        return reservations.creer_reservation(user_id, debut, fin, publication_id)
    except sqlite3.Error:
        logger.exception("Échec de la réservation")
        return False, "Impossible d'enregistrer la réservation pour le moment."