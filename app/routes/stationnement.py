from flask import Blueprint, abort, redirect, render_template, request, session, url_for

from app.form_responses import fail, success
from app.form_validation import lire_photo, valider_stationnement
from app.routes.auth import login_required
from app.services import stationnement
from app.services.reservation_manager import verifier_si_disponible


bp_stationnement = Blueprint("stationnement", __name__)
AJOUT = "stationnement/ajouter.jinja"
EDITION = "stationnement/edit.jinja"


def _publication_du_proprietaire(publication_id):
    publication = stationnement.obtenir_pour_proprietaire(publication_id, session["user_id"])
    if publication is None:
        abort(404, "Annonce introuvable.")
    return publication


def _erreur_formulaire(erreurs, template, publication=None):
    champs = ("adresse", "prix", "place", "ville", "emplacement")
    contexte = {champ: request.form[champ] for champ in champs if champ in request.form}

    if publication is not None:
        contexte["publication"] = publication
        contexte["has_coordinates"] = stationnement.a_des_coordonnees(publication.id)

    return fail(erreurs, template, **contexte)


@bp_stationnement.route("/ajouter", methods=["GET", "POST"])
@login_required
def ajouter_stationnement():
    if request.method == "GET":
        return render_template(AJOUT)

    data, erreurs = valider_stationnement(request.form, verifier_dates=False)
    photo, erreur_photo = lire_photo(request.files.get("image"), obligatoire=True)
    if erreur_photo:
        erreurs["image"] = erreur_photo
    if erreurs:
        return _erreur_formulaire(erreurs, AJOUT)

    try:
        stationnement.creer(data, photo, session["user_id"], request.form.get("geocode_token"))
    except stationnement.AdresseNonVerifiee as exc:
        return _erreur_formulaire({"adresse": str(exc)}, AJOUT)
    except stationnement.EnregistrementImpossible:
        return _erreur_formulaire({"_form": "Impossible de publier pour le moment."}, AJOUT)

    return success(url_for("detail.detail_profil"), message="Stationnement créé.")


@bp_stationnement.route("/edit/<int:publication_id>", methods=["GET", "POST"])
@login_required
def edit(publication_id):
    publication = _publication_du_proprietaire(publication_id)

    if request.method == "GET":
        return render_template(
            EDITION,
            publication=publication,
            has_coordinates=stationnement.a_des_coordonnees(publication_id),
            success=request.args.get("success"),
            img_success=request.args.get("img_success"),
        )

    data, erreurs = valider_stationnement(request.form, verifier_dates=False)
    if erreurs:
        return _erreur_formulaire(erreurs, EDITION, publication)

    try:
        stationnement.modifier(publication, data, request.form.get("geocode_token"))
    except stationnement.AdresseNonVerifiee as exc:
        return _erreur_formulaire({"adresse": str(exc)}, EDITION, publication)
    except stationnement.EnregistrementImpossible:
        return _erreur_formulaire({"_form": "Enregistrement impossible."}, EDITION, publication)

    return success(
        url_for("stationnement.edit", publication_id=publication_id,
                success="Informations mises à jour."),
        message="Annonce modifiée.",
    )


@bp_stationnement.route("/edit/<int:publication_id>/image", methods=["POST"])
@login_required
def change_img(publication_id):
    publication = _publication_du_proprietaire(publication_id)
    photo, erreur = lire_photo(request.files.get("image"))
    if erreur:
        return _erreur_formulaire({"image": erreur}, EDITION, publication)

    try:
        stationnement.changer_photo(publication, photo)
    except stationnement.EnregistrementImpossible:
        return _erreur_formulaire({"_form": "Impossible de modifier la photo."}, EDITION, publication)

    return success(
        url_for("stationnement.edit", publication_id=publication_id, img_success="Image modifiée."),
        message="Photo modifiée.",
    )


@bp_stationnement.route("/supprimer/<int:publication_id>", methods=["POST"])
@login_required
def delete(publication_id):
    _publication_du_proprietaire(publication_id)
    try:
        stationnement.supprimer(publication_id, session["user_id"])
    except stationnement.SuppressionImpossible as exc:
        return str(exc), 409

    return success(
        url_for("detail.detail_profil", success="Annonce supprimée."),
        message="Annonce supprimée.",
    )


@bp_stationnement.route("/detail/<int:publication_id>", methods=["GET", "POST"])
def detail(publication_id):
    publication = stationnement.obtenir(publication_id)
    if publication is None:
        abort(404, "Stationnement introuvable.")

    context = {"v_time": True, "can_submit": False, "message": "", "success": False}
    form = {
        "date_du": request.args.get("debut", ""),
        "date_au": request.args.get("fin", ""),
    }

    if request.method == "POST":
        if session.get("user_id") is None:
            return redirect(url_for("auth.login"))

        form = {
            "date_du": request.form.get("date_du", ""),
            "date_au": request.form.get("date_au", ""),
        }
        action = request.form.get("btn_submit")
        debut, fin = form["date_du"], form["date_au"]

        if action == "verification":
            disponible, message = verifier_si_disponible(publication_id, debut, fin)
            context.update(can_submit=disponible, v_time=disponible, message=message)
        elif action == "reservation":
            succes, message = stationnement.reserver(session["user_id"], debut, fin, publication_id)
            if succes:
                return redirect(url_for("detail.detail_profil", success="Réservation enregistrée."))
            context["message"] = message
        else:
            abort(400, "Action de réservation invalide.")

    return render_template(
        "stationnement/detail.jinja",
        publication=publication.to_dict(),
        context=context,
        form=form,
    )