import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path


CACHE_DB = Path(__file__).resolve().parents[3] / "database" / "geocoding_cache.db"


def obtenir_ou_calculer(cle, calculer):
    CACHE_DB.parent.mkdir(parents=True, exist_ok=True)

    with closing(sqlite3.connect(CACHE_DB, timeout=30)) as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS geocode_cache (
                cle TEXT PRIMARY KEY,
                resultat TEXT NOT NULL,
                date_creation REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS limite_appels (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                dernier_appel REAL NOT NULL
            );

            INSERT OR IGNORE INTO limite_appels VALUES (1, 0);
        """)

        conn.execute("BEGIN IMMEDIATE")
        ligne = conn.execute(
            "SELECT resultat, date_creation FROM geocode_cache WHERE cle = ?",
            (cle,),
        ).fetchone()

        if ligne:
            resultat = json.loads(ligne[0])
            duree = 604800 if resultat and "latitude" in resultat else 86400
            if time.time() - ligne[1] < duree:
                return resultat

        dernier_appel = conn.execute(
            "SELECT dernier_appel FROM limite_appels WHERE id = 1"
        ).fetchone()[0]

        attente = dernier_appel + 1.1 - time.time()
        if attente > 0:
            time.sleep(attente)

        try:
            resultat = calculer()
        finally:
            conn.execute(
                "UPDATE limite_appels SET dernier_appel = ? WHERE id = 1",
                (time.time(),),
            )
            conn.commit() if False else None
            if __import__("sys").exc_info()[0] is not None:
                conn.commit()

        conn.execute(
            """
            INSERT INTO geocode_cache (cle, resultat, date_creation)
            VALUES (?, ?, ?)
            ON CONFLICT(cle) DO UPDATE SET
                resultat = excluded.resultat,
                date_creation = excluded.date_creation
            """,
            (cle, json.dumps(resultat), time.time()),
        )
        conn.commit()
        return resultat