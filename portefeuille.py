"""
Suivi de portefeuille
---------------------
Interface web (Streamlit) pour enregistrer tes achats et tes ventes et suivre
la valeur de ton portefeuille avec les cours en direct (Yahoo Finance).

Chaque achat reste une ligne séparée (pas de prix moyen) : quand tu vends,
tu choisis quel achat tu vends.

Les opérations sont sauvegardées dans "portefeuille.db" (SQLite) :
elles sont conservées d'un lancement à l'autre.

Installation :  pip install streamlit yfinance plotly pandas
Lancement   :  streamlit run portefeuille.py
"""

# COMMENT MARCHE STREAMLIT (important pour comprendre ce fichier) :
# Streamlit relance TOUT ce fichier de haut en bas à chaque clic ou saisie.
# Il n'y a donc pas de boucle principale comme dans un jeu Pygame : chaque
# "relance" relit la base, refait les calculs et redessine la page.
# Pour ne pas retélécharger les cours à chaque fois, on utilise un cache (@st.cache_...).

import json        # lire / écrire le fichier parametres.json
import os          # chemins de fichiers et variables d'environnement
import sqlite3     # base de données dans un simple fichier (.db)
import ssl         # lire les certificats de Windows
import sys         # savoir si on est sous Windows
from datetime import date

import certifi                         # certificats "officiels" utilisés par Python
import pandas as pd                    # tableaux de données (DataFrame)
import plotly.express as px            # graphiques interactifs
import streamlit as st                 # l'interface web
import yfinance as yf                  # cours de bourse Yahoo Finance
from curl_cffi import requests as curl_requests  # connexion internet qui se fait passer pour Chrome (sinon Yahoo bloque parfois)

# On peut choisir un autre fichier de base (pratique pour tester sans toucher au vrai)
# os.environ.get("X", défaut) = valeur de la variable d'environnement X, ou défaut si elle n'existe pas
FICHIER_DB = os.environ.get("PORTEFEUILLE_DB", "portefeuille.db")
FICHIER_CERTIFS = "certificats.pem"

# Les nombres à virgule ne sont jamais parfaitement exacts en informatique
# (ex : 0.1 + 0.2 = 0.30000000000000004). On considère donc qu'une quantité
# plus petite que EPS vaut 0, pour éviter de garder des "0.0000000001 action".
EPS = 1e-9

# Couleurs : vert = gain, rouge = perte
VERT = "#16a34a"
ROUGE = "#dc2626"


# ======================================================================
# Connexion internet
# Certains antivirus (ex : Avast) analysent les connexions HTTPS avec leur
# propre certificat, que Windows connaît mais pas Python. On construit donc
# un fichier de certificats = ceux de Python + ceux de Windows.
# ======================================================================

def chemin_sans_accent(chemin):
    """Sous Windows, renvoie le chemin court (8.3), sans accents."""
    # Pourquoi ? La bibliothèque de connexion ne sait pas lire un chemin avec accents
    # (ex : "C:\Users\Hélène\..."). Windows donne pour chaque dossier un "nom court"
    # sans accents (ex : "HLNE~1"), qu'on récupère ici.
    if sys.platform != "win32":
        return chemin
    import ctypes  # permet d'appeler directement des fonctions de Windows
    buf = ctypes.create_unicode_buffer(1024)                      # zone de texte où Windows écrit la réponse
    ctypes.windll.kernel32.GetShortPathNameW(chemin, buf, 1024)   # fonction Windows qui donne le nom court
    return buf.value or chemin                                    # si ça échoue, on garde le chemin d'origine


# @st.cache_resource : la fonction n'est exécutée qu'UNE fois, puis Streamlit
# réutilise le même résultat à chaque relance de la page (on ne recrée pas la connexion)
@st.cache_resource
def session_internet():
    """Crée la connexion internet utilisée pour parler à Yahoo Finance."""
    # 1) Les certificats habituels de Python
    certifs = [open(certifi.where(), encoding="utf-8").read()]

    # 2) + les certificats installés dans Windows (dont celui de l'antivirus)
    #    "ROOT" et "CA" sont les deux "magasins" de certificats de Windows
    if sys.platform == "win32":
        for magasin in ("ROOT", "CA"):
            for der, encodage, _ in ssl.enum_certificates(magasin):
                if encodage == "x509_asn":                       # on ne garde que les vrais certificats
                    certifs.append(ssl.DER_cert_to_PEM_cert(der))  # conversion au format texte (PEM)

    # 3) On écrit le tout dans un seul fichier
    with open(FICHIER_CERTIFS, "w", encoding="ascii") as f:
        f.write("\n".join(certifs))

    # 4) Connexion qui imite le navigateur Chrome et qui fait confiance à ces certificats
    return curl_requests.Session(
        impersonate="chrome",
        verify=chemin_sans_accent(os.path.abspath(FICHIER_CERTIFS)),
    )


def actif(ticker):
    """Objet Yahoo Finance pour un ticker (ex : "AAPL"), qui passe par notre connexion."""
    return yf.Ticker(ticker, session=session_internet())


# ======================================================================
# Base de données (c'est ici que tout est sauvegardé)
# Une seule table "operations" : chaque ligne est un achat OU une vente.
# Une vente garde le numéro (achat_id) de l'achat qu'elle vend.
# ======================================================================

def connexion():
    """Ouvre la base (la crée si elle n'existe pas) et s'assure qu'elle a le bon format."""
    db = sqlite3.connect(FICHIER_DB)  # crée le fichier .db s'il n'existe pas encore

    # Mise à jour automatique des anciennes bases
    # Dans une ancienne version, la table s'appelait "achats" (il n'y avait pas encore de ventes).
    # sqlite_master = table spéciale de SQLite qui liste toutes les tables de la base
    tables = {ligne[0] for ligne in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "achats" in tables and "operations" not in tables:
        db.execute("ALTER TABLE achats RENAME TO operations")

    # Crée la table si elle n'existe pas encore (sinon cette commande ne fait rien)
    # PRIMARY KEY AUTOINCREMENT : chaque opération reçoit automatiquement un numéro unique (id)
    db.execute("""
        CREATE TABLE IF NOT EXISTS operations (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            type      TEXT NOT NULL DEFAULT 'achat',   -- 'achat' ou 'vente'
            date      TEXT NOT NULL,
            ticker    TEXT NOT NULL,
            quantite  REAL NOT NULL,
            prix      REAL NOT NULL,                   -- prix unitaire, en €
            frais     REAL NOT NULL DEFAULT 0,
            achat_id  INTEGER                          -- pour une vente : l'achat vendu
        )
    """)

    # Les anciennes bases n'avaient pas les colonnes "type" et "achat_id" : on les ajoute si besoin
    # PRAGMA table_info = liste des colonnes de la table (ligne[1] = nom de la colonne)
    colonnes = {ligne[1] for ligne in db.execute("PRAGMA table_info(operations)")}
    if "type" not in colonnes:
        db.execute("ALTER TABLE operations ADD COLUMN type TEXT NOT NULL DEFAULT 'achat'")
    if "achat_id" not in colonnes:
        db.execute("ALTER TABLE operations ADD COLUMN achat_id INTEGER")
    db.commit()  # enregistre vraiment les changements dans le fichier
    return db


def ajouter_operation(type_op, d, ticker, quantite, prix, frais, achat_id=None):
    """Enregistre un achat ou une vente dans la base."""
    # "with connexion() as db" : à la fin du bloc, les changements sont enregistrés automatiquement
    with connexion() as db:
        # Les "?" sont remplacés par les valeurs du tuple. On ne colle jamais les valeurs
        # directement dans le texte SQL : c'est plus sûr (évite les "injections SQL")
        db.execute(
            "INSERT INTO operations (type, date, ticker, quantite, prix, frais, achat_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            # d.isoformat() : la date au format texte "2026-12-07" ; le ticker est mis en majuscules sans espaces
            (type_op, d.isoformat(), ticker.upper().strip(), quantite, prix, frais, achat_id),
        )


def supprimer_operation(id_operation):
    """Supprime l'opération qui a ce numéro (id)."""
    with connexion() as db:
        db.execute("DELETE FROM operations WHERE id = ?", (id_operation,))


def lire_operations():
    """Renvoie toutes les opérations sous forme de tableau pandas (les dates sont converties en vraies dates)."""
    with connexion() as db:
        return pd.read_sql("SELECT * FROM operations", db, parse_dates=["date"])


def trier(ops):
    """Ordre chronologique ; le même jour, dans l'ordre où les opérations ont été saisies."""
    return ops.sort_values(["date", "id"])


# ======================================================================
# Cours de bourse (Yahoo Finance), convertis en euros
#
# @st.cache_data(ttl=600) : le résultat est gardé en mémoire 600 secondes (10 min).
# Si on redemande le même ticker pendant ce temps, on ne réinterroge pas Yahoo :
# la page reste rapide et on ne se fait pas bloquer pour trop de requêtes.
# ======================================================================

@st.cache_data(ttl=600, show_spinner=False)
def taux_vers_eur(devise):
    """Combien vaut 1 unité de `devise` en euros."""
    if devise in (None, "EUR"):
        return 1.0
    if devise == "GBp":  # pence anglais (1 livre = 100 pence) : Londres cote souvent en pence
        return taux_vers_eur("GBP") / 100
    # Sur Yahoo, le taux de change USD -> EUR a pour ticker "USDEUR=X"
    # On prend 5 jours pour être sûr d'avoir au moins un cours (week-ends, jours fériés)
    hist = actif(f"{devise}EUR=X").history(period="5d")
    # iloc[-1] = la dernière ligne = le cours le plus récent ; si rien n'est trouvé, on garde 1
    return float(hist["Close"].iloc[-1]) if not hist.empty else 1.0


@st.cache_data(ttl=600, show_spinner=False)
def infos_actif(ticker):
    """Renvoie (nom, cours actuel en €) ou (ticker, None) si introuvable."""
    # try / except : si internet ou Yahoo plante, on renvoie None au lieu de faire planter toute la page
    try:
        t = actif(ticker)
        hist = t.history(period="5d")
        if hist.empty:                 # aucun cours -> ticker inconnu
            return ticker, None
        devise = t.fast_info.get("currency", "EUR")  # devise de cotation (USD pour Apple, EUR pour Paris...)
        try:
            nom = t.info.get("shortName") or ticker  # nom lisible (ex : "Apple Inc.")
        except Exception:
            nom = ticker               # si le nom n'est pas disponible, on affiche le ticker
        # Dernier cours de clôture, converti en euros
        return nom, float(hist["Close"].iloc[-1]) * taux_vers_eur(devise)
    except Exception:
        return ticker, None


@st.cache_data(ttl=3600, show_spinner=False)
def historique_cours(ticker, debut):
    """Cours de clôture quotidiens en € depuis `debut`."""
    t = actif(ticker)
    hist = t.history(start=debut)
    if hist.empty:
        return pd.Series(dtype=float)
    devise = t.fast_info.get("currency", "EUR")
    serie = hist["Close"] * taux_vers_eur(devise)  # (simplification : on utilise le taux de change d'aujourd'hui pour tout l'historique)
    # Les dates de Yahoo contiennent une heure et un fuseau horaire (ex : 2026-12-07 09:30 New York).
    # On garde juste le jour, sinon on ne pourrait pas mélanger les actions de pays différents
    serie.index = serie.index.tz_localize(None).normalize()
    return serie


# ======================================================================
# Calculs
# ======================================================================

# Notre propre type d'erreur : on peut ainsi l'attraper avec "except ErreurQuantite"
# sans attraper par erreur les autres problèmes (bug, internet...)
class ErreurQuantite(Exception):
    """Vente impossible (pas assez d'actions, achat lié introuvable...)."""


def analyser(ops):
    """
    Rejoue toutes les opérations dans l'ordre chronologique.

    Chaque achat est un "lot" séparé, avec son propre prix. Une vente retire
    des actions du lot choisi (achat_id). Les anciennes ventes sans achat lié
    prennent dans les achats les plus anciens d'abord.

    Renvoie :
      - lots_ouverts : les achats dont il te reste des actions
      - ventes       : une ligne par vente avec le gain réalisé
      - mouvements   : (date, ticker, variation de quantité, variation d'argent investi)
    """
    # lots = dictionnaire {numéro de l'achat: infos de l'achat}
    lots, ventes, mouvements = {}, [], []

    # iterrows() parcourt le tableau ligne par ligne ; "_" = numéro de ligne, qu'on n'utilise pas
    for _, op in trier(ops).iterrows():
        jour = f"{op['date']:%d/%m/%Y}"  # date au format français, pour les messages d'erreur

        # ----- Achat : on crée un nouveau lot -----
        if op["type"] == "achat":
            cout = op["quantite"] * op["prix"] + op["frais"]  # ce que l'achat a coûté au total, frais compris
            lots[int(op["id"])] = {
                "id": int(op["id"]),
                "ticker": op["ticker"],
                "date": op["date"],
                "quantite": op["quantite"],   # quantité achetée au départ
                "restant": op["quantite"],    # quantité pas encore vendue
                "prix": op["prix"],
                "frais": op["frais"],
                "cout_unitaire": cout / op["quantite"],  # prix + part des frais
            }
            # Pour le graphique d'évolution : +quantité d'actions, +argent investi
            mouvements.append((op["date"], op["ticker"], op["quantite"], cout))
            continue  # on passe directement à l'opération suivante

        # ----- Vente -----
        # 1) Trouver dans quel(s) lot(s) on prend les actions vendues
        achat_id = op.get("achat_id")
        lie = achat_id is not None and pd.notna(achat_id)  # pd.notna = "n'est pas vide" (une case vide vaut NaN dans pandas)
        if lie:
            lot = lots.get(int(achat_id))
            if lot is None or lot["ticker"] != op["ticker"]:
                raise ErreurQuantite(
                    f"La vente de {op['ticker']} du {jour} est liée à un achat "
                    f"qui n'existe pas (ou pas encore à cette date)."
                )
            candidats = [lot]  # vente liée : on prend uniquement dans l'achat choisi
        else:
            # Ancienne vente sans achat lié : tous les achats de cette action qui ont encore des actions.
            # Ils sont dans l'ordre chronologique, donc on vendra d'abord les plus anciens
            candidats = [l for l in lots.values() if l["ticker"] == op["ticker"] and l["restant"] > EPS]

        # 2) Vérifier qu'on ne vend pas plus d'actions qu'on en possède
        dispo = sum(l["restant"] for l in candidats)
        if op["quantite"] > dispo + EPS:
            raise ErreurQuantite(
                f"Le {jour}, tu vends {op['quantite']:g} {op['ticker']} alors que "
                f"{'cet achat n’en contient plus que' if lie else 'tu n’en détiens que'} {dispo:g}."
            )

        # 3) Retirer les actions des lots, un lot après l'autre
        reste = op["quantite"]  # actions qu'il reste à "trouver" dans les lots
        lots_vendus = []
        for l in candidats:
            if reste < EPS:      # on a trouvé toutes les actions vendues
                break
            pris = min(l["restant"], reste)  # on prend tout ce lot, ou juste ce qu'il manque
            # {**l, ...} = copie du lot avec des infos en plus (pour l'afficher plus tard sur la carte de vente)
            lots_vendus.append({**l, "vendu": pris, "restant_avant": l["restant"]})
            l["restant"] -= pris
            reste -= pris

        # 4) Calculer le gain de la vente
        cout_vendu = sum(l["vendu"] * l["cout_unitaire"] for l in lots_vendus)  # ce que t'avaient coûté ces actions
        encaisse = op["quantite"] * op["prix"] - op["frais"]                    # ce que tu récupères
        gain = encaisse - cout_vendu
        ventes.append({
            "id": op["id"],
            "date": op["date"],
            "ticker": op["ticker"],
            "quantite": op["quantite"],
            "prix": op["prix"],
            "frais": op["frais"],
            "cout_vendu": cout_vendu,
            "encaisse": encaisse,
            "gain": gain,
            "gain_pct": gain / cout_vendu * 100 if cout_vendu else 0.0,  # "if cout_vendu" évite une division par 0
            "lots": lots_vendus,
            # Nombre de jours entre le plus ancien achat vendu et la vente
            "duree_jours": (op["date"] - min(l["date"] for l in lots_vendus)).days,
        })
        # Pour le graphique d'évolution : -quantité d'actions, -argent investi (ce que ces actions avaient coûté)
        mouvements.append((op["date"], op["ticker"], -op["quantite"], -cout_vendu))

    # On ne garde que les achats dont il reste au moins une partie des actions
    lots_ouverts = [l for l in lots.values() if l["restant"] > EPS]
    return lots_ouverts, ventes, mouvements


def verifier(ops):
    """Renvoie un message d'erreur si ces opérations sont impossibles, sinon None."""
    # Astuce : on "rejoue" tout avec analyser(). Si ça déclenche une ErreurQuantite,
    # c'est que la liste d'opérations est impossible (ex : vente de plus d'actions que possédées)
    try:
        analyser(ops)
        return None
    except ErreurQuantite as e:
        return str(e)


def tableau_positions(lots_ouverts):
    """Une ligne par achat encore détenu, avec sa plus-value latente."""
    lignes = []
    # Tri par action, puis par date d'achat (pour que les achats d'une même action soient groupés)
    for l in sorted(lots_ouverts, key=lambda l: (l["ticker"], l["date"], l["id"])):
        nom, cours = infos_actif(l["ticker"])
        investi = l["restant"] * l["cout_unitaire"]                    # ce que ces actions t'ont coûté
        valeur = l["restant"] * cours if cours is not None else None   # ce qu'elles valent aujourd'hui (None si cours introuvable)
        # Chaque dictionnaire = une ligne du tableau, chaque clé = le nom d'une colonne
        lignes.append({
            "Actif": nom,
            "Ticker": l["ticker"],
            "Date d'achat": f"{l['date']:%d/%m/%Y}",
            "Quantité": l["restant"],
            "Prix d'achat (€)": l["prix"],
            "Cours actuel (€)": cours,
            "Investi (€)": investi,
            "Valeur (€)": valeur,
            "+/- value (€)": valeur - investi if valeur is not None else None,
            "+/- value (%)": (valeur / investi - 1) * 100 if valeur is not None and investi else None,
        })
    return pd.DataFrame(lignes)


def evolution_portefeuille(mouvements):
    """Valeur du portefeuille et argent investi, jour par jour."""
    # Principe : pour chaque jour, valeur = somme (nombre d'actions détenues ce jour-là × cours de ce jour-là)
    if not mouvements:
        return pd.DataFrame()  # tableau vide -> la page affichera un message
    mvt = pd.DataFrame(mouvements, columns=["date", "ticker", "quantite", "investi"])
    premier = mvt["date"].min()  # date de la toute première opération
    # On prend les cours 10 jours plus tôt pour avoir un "dernier cours connu"
    # même si la première opération tombe un week-end ou un jour férié.
    debut = (premier - pd.Timedelta(days=10)).date().isoformat()

    # 1) Historique des cours de chaque action (on retire celles dont on n'a trouvé aucun cours)
    tous_cours = {t: historique_cours(t, debut) for t in mvt["ticker"].unique()}
    tous_cours = {t: c for t, c in tous_cours.items() if not c.empty}
    if not tous_cours:
        return pd.DataFrame()

    # Tableau des cours : une ligne par jour, une colonne par action.
    # ffill() = "forward fill" : un jour sans cours (bourse fermée) reprend le dernier cours connu
    cours = pd.DataFrame(tous_cours).sort_index().ffill()
    cours = cours[cours.index >= premier]  # on enlève les 10 jours "de marge" d'avant la première opération

    # 2) Nombre d'actions détenues et argent investi, pour chaque jour
    quantites = pd.DataFrame(0.0, index=cours.index, columns=cours.columns)  # même forme que "cours", rempli de 0
    investi = pd.Series(0.0, index=cours.index)
    for _, m in mvt.iterrows():
        apres = cours.index >= m["date"]  # True pour tous les jours à partir de cette opération
        if m["ticker"] in quantites.columns:
            quantites.loc[apres, m["ticker"]] += m["quantite"]  # l'achat (+) ou la vente (-) compte pour tous les jours suivants
        investi[apres] += m["investi"]

    # 3) Valeur = quantité × cours, additionnée sur toutes les actions (axis=1 = on additionne les colonnes de chaque ligne)
    # clip(lower=0) remplace les nombres négatifs (petites erreurs d'arrondi) par 0
    valeur = (quantites.clip(lower=0) * cours.fillna(0)).sum(axis=1)
    return pd.DataFrame({"Valeur du portefeuille": valeur, "Argent investi": investi.clip(lower=0)})


def euros(x, signe=False):
    """Met un nombre au format "1 234.56 €" (avec "+" ou "-" devant si signe=True)."""
    if x is None or pd.isna(x):
        return "—"  # valeur inconnue
    # ",.2f" = séparateur de milliers + 2 chiffres après la virgule ; "+" force l'affichage du signe
    # Python met une virgule comme séparateur de milliers, on la remplace par un espace (format français)
    return (f"{x:+,.2f} €" if signe else f"{x:,.2f} €").replace(",", " ")


def couleur(x):
    """Vert si le nombre est positif ou nul, rouge s'il est négatif."""
    return VERT if x >= 0 else ROUGE


# ======================================================================
# Chargement des données (à chaque affichage)
# ======================================================================

# Titre de l'onglet du navigateur, et page en pleine largeur
st.set_page_config(page_title="Mon portefeuille", layout="wide")

# On relit la base et on refait tous les calculs (rappel : à chaque clic, tout le fichier est relancé)
operations = lire_operations()
try:
    lots_ouverts, ventes, mouvements = analyser(operations)
except ErreurQuantite as e:
    # Base incohérente : on prévient, mais on affiche quand même la page (vide) pour pouvoir corriger
    st.error(f"Ta base contient une incohérence : {e} Corrige-la dans le Journal des opérations.")
    lots_ouverts, ventes, mouvements = [], [], []

lots_par_id = {l["id"]: l for l in lots_ouverts}        # pour retrouver vite un achat grâce à son numéro
detenus = sorted({l["ticker"] for l in lots_ouverts})   # liste des actions encore détenues (sans doublons, triée)


# ======================================================================
# Barre latérale : nouvelle opération (achat ou vente)
# ======================================================================

with st.sidebar:  # tout ce qui est dans ce bloc s'affiche dans le panneau de gauche
    # Message laissé par l'action précédente (la page vient de se relancer)
    # st.session_state = petite mémoire qui survit aux relances de la page.
    # Après un enregistrement, on relance la page (st.rerun) : sans cette mémoire, le message "✅" serait perdu.
    if "message" in st.session_state:
        genre, texte = st.session_state.pop("message")  # pop = lire ET effacer (le message ne s'affiche qu'une fois)
        getattr(st, genre)(texte)  # genre = "success" -> appelle st.success(texte), "error" -> st.error(texte)...

    st.header("Nouvelle opération")
    # Bouton à deux choix ; "or" : si rien n'est sélectionné, on prend "Achat" par défaut
    type_op = st.segmented_control(
        "Type d'opération", ["🟦 Achat", "🟧 Vente"], default="🟦 Achat",
        label_visibility="collapsed", width="stretch",
    ) or "🟦 Achat"

    # ---------- Achat ----------
    if type_op == "🟦 Achat":
        # st.form : les champs ne relancent pas la page à chaque frappe, seulement au clic sur le bouton.
        # clear_on_submit=True : les champs sont vidés après l'envoi
        with st.form("achat", clear_on_submit=True):
            ticker = st.text_input(
                "Ticker Yahoo Finance",
                placeholder="ex : CW8.PA, AAPL, BTC-EUR",
                help="Cherche le symbole sur finance.yahoo.com. Les actions/ETF de Paris finissent par .PA",
            )
            d = st.date_input("Date d'achat", value=date.today(), max_value=date.today(), format="DD/MM/YYYY")
            quantite = st.number_input("Quantité", min_value=0.0, step=1.0, format="%.6g")
            prix = st.number_input("Prix unitaire payé (€)", min_value=0.0, step=1.0, format="%.4f")
            frais = st.number_input("Frais de courtage (€)", min_value=0.0, step=0.5, format="%.2f")
            valider = st.form_submit_button("Enregistrer l'achat", width="stretch", type="primary")

        # valider vaut True seulement lors de la relance qui suit le clic sur le bouton
        if valider:
            ticker = ticker.upper().strip()
            # Vérifications avant d'enregistrer
            if not ticker or quantite <= 0 or prix <= 0:
                st.error("Remplis le ticker, la quantité et le prix.")
            elif infos_actif(ticker)[1] is None:  # [1] = le cours ; None = Yahoo ne connaît pas ce ticker
                st.error(f"Ticker « {ticker} » introuvable sur Yahoo Finance.")
            else:
                ajouter_operation("achat", d, ticker, quantite, prix, frais)
                st.session_state["message"] = ("success", f"Achat de {quantite:g} {ticker} enregistré ✅")
                st.rerun()  # relance la page tout de suite pour afficher le nouvel achat partout

    # ---------- Vente ----------
    else:
        if not detenus:
            st.info("Tu ne détiens aucune action à vendre pour l'instant.")
        else:
            # Étape 1 : choisir l'action. format_func = texte affiché dans la liste pour chaque choix
            ticker_v = st.selectbox(
                "Action à vendre", detenus,
                format_func=lambda t: f"{t}  ({sum(l['restant'] for l in lots_ouverts if l['ticker'] == t):g} détenues)",
            )
            # Étape 2 : choisir lequel des achats de cette action on vend
            ids_lots = [l["id"] for l in lots_ouverts if l["ticker"] == ticker_v]
            lot_id = st.selectbox(
                "Quel achat vends-tu ?", ids_lots,
                format_func=lambda i: (
                    f"Achat du {lots_par_id[i]['date']:%d/%m/%Y} · "
                    f"{lots_par_id[i]['restant']:g} à {euros(lots_par_id[i]['prix'])}"
                ),
            )
            lot = lots_par_id[lot_id]
            cours_v = infos_actif(ticker_v)[1]
            st.caption(f"Prix d'achat : **{euros(lot['prix'])}** · Cours actuel : **{euros(cours_v)}**")

            # Étape 3 : le formulaire de vente.
            # Les key=f"..._{lot_id}" donnent un nom différent aux champs pour chaque achat :
            # quand on change d'achat, les champs sont recréés avec les bonnes valeurs par défaut
            with st.form("vente", clear_on_submit=True):
                d = st.date_input("Date de vente", value=date.today(), max_value=date.today(), format="DD/MM/YYYY")
                quantite = st.number_input(
                    "Quantité vendue", min_value=0.0, max_value=float(lot["restant"]), value=float(lot["restant"]),
                    step=1.0, format="%.6g", key=f"qte_vente_{lot_id}",
                    help=f"Cet achat contient encore {lot['restant']:g} action(s). Laisse ce nombre pour tout vendre.",
                )
                prix = st.number_input(
                    "Prix unitaire de vente (€)", min_value=0.0, step=1.0, format="%.4f",
                    value=round(cours_v, 4) if cours_v else 0.0, key=f"prix_vente_{lot_id}",
                    help="Pré-rempli avec le cours actuel : mets le prix réellement obtenu chez ton courtier.",
                )
                frais = st.number_input("Frais de courtage (€)", min_value=0.0, step=0.5, format="%.2f")
                valider = st.form_submit_button("Enregistrer la vente", width="stretch", type="primary")

            if valider:
                if quantite <= 0 or prix <= 0:
                    st.error("Remplis la quantité et le prix.")
                else:
                    # Avant d'enregistrer, on teste la vente "pour de faux" : on l'ajoute à une COPIE
                    # des opérations et on vérifie que tout reste possible (ex : une vente datée
                    # d'avant l'achat serait refusée). id = 10**12 : un numéro énorme, pour qu'elle
                    # passe après les vraies opérations du même jour
                    nouvelle = pd.DataFrame([{
                        "id": 10**12, "type": "vente", "date": pd.Timestamp(d), "ticker": ticker_v,
                        "quantite": quantite, "prix": prix, "frais": frais, "achat_id": lot_id,
                    }])
                    erreur = verifier(pd.concat([operations, nouvelle], ignore_index=True))
                    if erreur:
                        st.error(erreur)
                    else:
                        # Tout est bon : on enregistre pour de vrai et on affiche le gain
                        ajouter_operation("vente", d, ticker_v, quantite, prix, frais, achat_id=lot_id)
                        cout = lot["cout_unitaire"] * quantite  # ce que ces actions avaient coûté (frais d'achat compris)
                        gain = quantite * prix - frais - cout
                        st.session_state["message"] = (
                            "success" if gain >= 0 else "warning",
                            f"Vente enregistrée : {euros(gain, signe=True)} ({gain / cout * 100:+.2f} %)",
                        )
                        st.rerun()

    st.divider()
    if st.button("🔄 Actualiser les cours", width="stretch"):
        st.cache_data.clear()  # vide le cache : les cours seront retéléchargés au lieu d'attendre 10 min
        st.rerun()
    st.caption("Cours Yahoo Finance, mis en cache 10 min. Montants convertis en euros.")


# ======================================================================
# Page 1 : Tableau de bord
# ======================================================================

def page_tableau_de_bord():
    st.title("Portefeuille")

    if operations.empty:
        st.info("Ton portefeuille est vide. Ajoute ton premier achat dans le panneau de gauche 👈")
        return

    # st.spinner affiche "Récupération des cours…" avec une animation pendant le chargement
    with st.spinner("Récupération des cours…"):
        tableau = tableau_positions(lots_ouverts)

    # ---------- Les 4 chiffres clés ----------
    # sum(min_count=1) : si AUCUN cours n'est connu, le total vaut "inconnu" plutôt que 0
    valeur = tableau["Valeur (€)"].sum(min_count=1) if not tableau.empty else 0.0
    investi = tableau["Investi (€)"].sum() if not tableau.empty else 0.0
    latente = valeur - investi                   # gain "sur le papier" (actions pas encore vendues)
    realisee = sum(v["gain"] for v in ventes)    # gain réellement encaissé (actions vendues)

    # 4 colonnes côte à côte ; st.metric affiche un grand chiffre avec une petite variation en dessous
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Valeur actuelle", euros(valeur))
    c2.metric("Argent investi", euros(investi), help="Ce que t'ont coûté les actions que tu détiens encore.")
    c3.metric(
        "Plus-value latente", euros(latente, signe=True),
        f"{latente / investi * 100:+.2f} %" if investi else None,
        help="Gain ou perte « sur le papier » des actions que tu détiens encore.",
    )
    c4.metric(
        "Plus-value réalisée", euros(realisee, signe=True),
        f"{len(ventes)} vente(s)" if ventes else None,
        delta_color="normal" if realisee >= 0 else "inverse",
        help="Gain ou perte réellement encaissé grâce à tes ventes.",
    )
    total = latente + realisee
    st.markdown(
        f"Résultat total (latent + réalisé) : "
        f"<b style='color:{couleur(total)}'>{euros(total, signe=True)}</b>",
        unsafe_allow_html=True,  # autorise le HTML pour pouvoir colorer le texte
    )

    # ---------- Deux onglets : tableau des positions et graphique d'évolution ----------
    onglet_pos, onglet_evo = st.tabs(["📊 Positions", "📈 Évolution"])

    with onglet_pos:
        if tableau.empty:
            st.info("Tu as tout vendu : aucune position ouverte. Va voir tes résultats dans **Ventes & résultats**.")
        else:
            gauche, droite = st.columns([3, 2])  # 2 colonnes : 3/5 de la largeur pour le tableau, 2/5 pour le camembert
            with gauche:
                st.caption("Une ligne par achat : chaque achat garde son propre prix.")
                # .style.format : comment afficher chaque colonne (nombre de décimales, signe +)
                # .map(...) : colorie en vert les plus-values positives et en rouge les négatives
                st.dataframe(
                    tableau.style.format({
                        "Quantité": "{:g}",
                        "Prix d'achat (€)": "{:,.2f}",
                        "Cours actuel (€)": "{:,.2f}",
                        "Investi (€)": "{:,.2f}",
                        "Valeur (€)": "{:,.2f}",
                        "+/- value (€)": "{:+,.2f}",
                        "+/- value (%)": "{:+.2f} %",
                    }, na_rep="—").map(
                        lambda v: f"color: {VERT}" if isinstance(v, (int, float)) and v > 0
                        else (f"color: {ROUGE}" if isinstance(v, (int, float)) and v < 0 else ""),
                        subset=["+/- value (€)", "+/- value (%)"],
                    ),
                    hide_index=True,
                    width="stretch",
                )
            with droite:
                # La répartition reste par entreprise (plusieurs achats Apple = une seule part)
                # dropna : on enlève les lignes sans cours ; groupby + sum : on additionne la valeur par entreprise
                repartition = tableau.dropna(subset=["Valeur (€)"]).groupby("Actif", as_index=False)["Valeur (€)"].sum()
                # Camembert ; hole=0.45 fait un "donut" (trou au milieu)
                fig = px.pie(repartition, names="Actif", values="Valeur (€)", hole=0.45, title="Répartition")
                fig.update_traces(textinfo="percent+label")
                fig.update_layout(showlegend=False, margin=dict(t=40, b=0, l=0, r=0))
                st.plotly_chart(fig, width="stretch")

    with onglet_evo:
        with st.spinner("Calcul de l'historique…"):
            evo = evolution_portefeuille(mouvements)
        if evo.empty:
            st.warning("Pas assez de données de cours pour tracer l'évolution.")
        else:
            # Une courbe par colonne du tableau : "Valeur du portefeuille" et "Argent investi"
            # L'écart entre les deux courbes = ton gain ou ta perte
            fig = px.line(evo, labels={"value": "€", "index": "Date", "variable": ""})
            fig.update_layout(legend=dict(orientation="h", y=1.1), hovermode="x unified")
            st.plotly_chart(fig, width="stretch")


# ======================================================================
# Page 2 : Ventes & résultats (chaque vente avec son achat)
# ======================================================================

def carte_vente(v):
    """Une carte colorée : l'achat puis la vente, et le résultat."""
    # La carte est écrite en HTML (comme une page web) pour avoir une mise en forme libre
    c = couleur(v["gain"])
    fond = "rgba(22,163,74,0.10)" if v["gain"] >= 0 else "rgba(220,38,38,0.10)"  # vert ou rouge très clair (10 % d'opacité)
    icone = "🟢" if v["gain"] >= 0 else "🔴"
    nom = infos_actif(v["ticker"])[0]

    # Une ligne <li> (élément de liste HTML) par achat vendu, puis une ligne pour la vente
    lignes = ""
    partielle = False  # devient True si on n'a vendu qu'une partie d'un achat
    for l in v["lots"]:
        frais = f" + {euros(l['frais'])} de frais" if l["frais"] else ""
        detail = ""
        if l["vendu"] < l["restant_avant"] - EPS:
            partielle = True
            detail = f" <span style='opacity:.7'>({l['vendu']:g} vendue(s) sur {l['restant_avant']:g})</span>"
        lignes += (
            f"<li>🟦 <b>Achat</b> le {l['date']:%d/%m/%Y} : "
            f"{l['quantite']:g} × {euros(l['prix'])}{frais}{detail}</li>"
        )
    frais_v = f" − {euros(v['frais'])} de frais" if v["frais"] else ""
    lignes += (
        f"<li>🟧 <b>Vente</b> le {v['date']:%d/%m/%Y} : "
        f"{v['quantite']:g} × {euros(v['prix'])}{frais_v}</li>"
    )

    # Petite étiquette grise "vente partielle" à côté du nom
    badge = ""
    if partielle:
        badge = (
            "<span style='background:rgba(127,127,127,0.18); border-radius:6px; padding:1px 8px; "
            "font-size:0.8em; margin-left:6px'>vente partielle</span>"
        )

    # La carte complète : bordure colorée à gauche, nom + gain en haut, détail des opérations en dessous
    st.html(f"""
    <div style="border-left:6px solid {c}; background:{fond}; border-radius:10px;
                padding:14px 18px; margin-bottom:4px; font-family:inherit;">
      <div style="display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:8px;">
        <div>
          <div style="font-size:1.1em; font-weight:700">{icone} {nom} <span style="opacity:.6">({v['ticker']})</span>{badge}</div>
          <div style="opacity:.7; font-size:.9em">Vendu le {v['date']:%d/%m/%Y} · détenu {v['duree_jours']} jour(s)</div>
        </div>
        <div style="text-align:right; color:{c}; font-weight:800; font-size:1.4em; line-height:1.2">
          {euros(v['gain'], signe=True)}<br>
          <span style="font-size:.7em">{v['gain_pct']:+.2f} %</span>
        </div>
      </div>
      <ul style="margin:10px 0 6px 0; padding-left:20px; line-height:1.7">{lignes}</ul>
      <div style="opacity:.75; font-size:.88em">
        Coût des actions vendues : <b>{euros(v['cout_vendu'])}</b> ·
        Encaissé : <b>{euros(v['encaisse'])}</b>
      </div>
    </div>
    """)


def page_ventes():
    st.title("Ventes & résultats")

    if not ventes:
        st.info("Aucune vente pour l'instant. Choisis **🟧 Vente** dans le panneau de gauche pour en enregistrer une.")
        return

    df = pd.DataFrame(ventes)
    gagnantes = df[df["gain"] >= 0]   # filtre pandas : ne garde que les lignes où la condition est vraie
    perdantes = df[df["gain"] < 0]
    total = df["gain"].sum()

    # ---------- Résumé ----------
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Gain réalisé total", euros(total, signe=True),
              f"{total / df['cout_vendu'].sum() * 100:+.2f} %" if df["cout_vendu"].sum() else None)
    c2.metric("Ventes", len(df), f"{len(gagnantes)} 🟢 / {len(perdantes)} 🔴", delta_color="off", delta_arrow="off")
    c3.metric("Taux de réussite", f"{len(gagnantes) / len(df) * 100:.0f} %",
              help="Part de tes ventes qui ont rapporté de l'argent.")
    # idxmax() = numéro de la ligne qui a le plus grand gain ; df.loc[...] = cette ligne
    meilleure = df.loc[df["gain"].idxmax()]
    pire = df.loc[df["gain"].idxmin()]
    c4.metric("Meilleure vente", euros(meilleure["gain"], signe=True), meilleure["ticker"],
              delta_color="off", delta_arrow="off")
    if len(df) > 1 and pire["gain"] < 0:
        st.caption(f"Pire vente : **{pire['ticker']}** le {pire['date']:%d/%m/%Y} → "
                   f"<span style='color:{ROUGE}'>{euros(pire['gain'], signe=True)}</span>",
                   unsafe_allow_html=True)

    st.divider()

    # ---------- Filtres ----------
    f1, f2 = st.columns([1, 2])
    filtre = f1.segmented_control("Afficher", ["Toutes", "🟢 Gains", "🔴 Pertes"], default="Toutes") or "Toutes"
    choix = f2.multiselect("Actions", sorted(df["ticker"].unique()), placeholder="Toutes les actions")

    # Les ventes les plus récentes en premier (reverse=True), puis on applique les filtres choisis
    a_afficher = sorted(ventes, key=lambda v: (v["date"], v["id"]), reverse=True)
    if filtre == "🟢 Gains":
        a_afficher = [v for v in a_afficher if v["gain"] >= 0]
    elif filtre == "🔴 Pertes":
        a_afficher = [v for v in a_afficher if v["gain"] < 0]
    if choix:
        a_afficher = [v for v in a_afficher if v["ticker"] in choix]

    if not a_afficher:
        st.info("Aucune vente ne correspond à ces filtres.")
    for v in a_afficher:
        carte_vente(v)


# ======================================================================
# Page 3 : Journal de toutes les opérations
# ======================================================================

def page_journal():
    st.title("Journal des opérations")

    if operations.empty:
        st.info("Aucune opération enregistrée.")
        return

    # {numéro de l'achat: date} : pour afficher "achat du ..." à côté de chaque vente
    dates_achats = {int(o["id"]): o["date"] for _, o in operations[operations["type"] == "achat"].iterrows()}

    st.caption("Toutes tes opérations, de la plus récente à la plus ancienne. 🗑️ pour corriger une erreur de saisie.")
    # iloc[::-1] inverse l'ordre des lignes : la plus récente en premier
    for _, op in trier(operations).iloc[::-1].iterrows():
        achat = op["type"] == "achat"
        # Achat : on paie le prix + les frais ; vente : on encaisse le prix - les frais
        montant = op["quantite"] * op["prix"] + (op["frais"] if achat else -op["frais"])
        frais = f" {'+' if achat else '−'} {euros(op['frais'])} de frais" if op["frais"] else ""
        lien = ""
        if not achat and pd.notna(op.get("achat_id")) and int(op["achat_id"]) in dates_achats:
            lien = f" · _achat du {dates_achats[int(op['achat_id'])]:%d/%m/%Y}_"

        # Une ligne = 3 colonnes : étiquette Achat/Vente, texte, bouton poubelle
        col_type, col_texte, col_btn = st.columns([1, 7, 1], vertical_alignment="center")
        col_type.badge("Achat" if achat else "Vente", color="blue" if achat else "orange")
        col_texte.markdown(
            f"**{op['date']:%d/%m/%Y}** — {op['ticker']} : {op['quantite']:g} × {euros(op['prix'])}{frais}"
            f" = **{euros(montant)}** {'payés' if achat else 'encaissés'}{lien}"
        )
        # key=f"suppr_{id}" : chaque bouton doit avoir un nom unique pour que Streamlit sache lequel a été cliqué
        if col_btn.button("🗑️", key=f"suppr_{op['id']}", help="Supprimer cette opération"):
            # On teste d'abord sur toutes les opérations SAUF celle-ci : si une vente dépendait
            # de cet achat, analyser() échouerait, donc on refuse la suppression
            erreur = verifier(operations[operations["id"] != op["id"]])
            if erreur:
                st.session_state["message"] = (
                    "error", f"Suppression impossible : une vente dépend de cet achat. "
                             f"Supprime d'abord la vente. ({erreur})"
                )
            else:
                supprimer_operation(int(op["id"]))
                st.session_state["message"] = ("info", "Opération supprimée.")
            st.rerun()


# ======================================================================
# Page 4 : Calculatrice d'intérêts composés
# ======================================================================

FICHIER_PARAMS = "parametres.json"  # le même fichier que interets_composes.py
PARAMS_PAR_DEFAUT = {"capital_initial": 1000.0, "versement_mensuel": 50.0,
                     "rendement_annuel": 5.0, "duree_annees": 20}


def charger_parametres():
    """Relit les derniers paramètres utilisés, sinon les valeurs par défaut."""
    try:
        with open(FICHIER_PARAMS, encoding="utf-8") as f:
            return {**PARAMS_PAR_DEFAUT, **json.load(f)}
    except (OSError, json.JSONDecodeError):
        return dict(PARAMS_PAR_DEFAUT)


def sauver_parametres(params):
    """Écrit les paramètres dans parametres.json (indent=2 : fichier lisible, sur plusieurs lignes)."""
    with open(FICHIER_PARAMS, "w", encoding="utf-8") as f:
        json.dump(params, f, indent=2)


def simuler(capital_initial, versement_mensuel, rendement_annuel, duree_annees):
    """Calcul mois par mois ; renvoie un tableau avec une ligne par année."""
    # Taux mensuel ÉQUIVALENT au taux annuel : 12 mois à ce taux donnent exactement le rendement annuel.
    # Ex : 5 %/an -> environ 0,407 %/mois (et pas 5 / 12 = 0,417 %, qui donnerait un peu plus de 5 % sur l'année)
    taux_mensuel = (1 + rendement_annuel / 100) ** (1 / 12) - 1
    valeur = verse = capital_initial
    lignes = [{"Année": 0, "Argent versé": verse, "Valeur": valeur}]
    for mois in range(1, int(duree_annees) * 12 + 1):
        # Chaque mois : l'argent déjà placé rapporte des intérêts, PUIS on ajoute le versement du mois.
        # Les intérêts rapportent eux-mêmes des intérêts le mois suivant : ce sont les "intérêts composés"
        valeur = valeur * (1 + taux_mensuel) + versement_mensuel
        verse += versement_mensuel
        if mois % 12 == 0:  # tous les 12 mois, on note une ligne pour le tableau
            lignes.append({"Année": mois // 12, "Argent versé": verse, "Valeur": valeur})
    df = pd.DataFrame(lignes)
    df["Intérêts gagnés"] = df["Valeur"] - df["Argent versé"]  # nouvelle colonne calculée à partir des deux autres
    return df


def page_interets_composes():
    st.title("Calculatrice d'intérêts composés")
    st.caption("Simule ce que deviendrait ton épargne avec un rendement annuel moyen supposé.")

    # Les champs sont pré-remplis avec les derniers chiffres utilisés
    p = charger_parametres()
    c1, c2, c3, c4 = st.columns(4)
    capital = c1.number_input("Capital de départ (€)", min_value=0.0, step=100.0, value=float(p["capital_initial"]))
    versement = c2.number_input("Versement mensuel (€)", min_value=0.0, step=10.0, value=float(p["versement_mensuel"]))
    rendement = c3.number_input("Rendement annuel (%)", min_value=-50.0, max_value=50.0, step=0.5,
                                value=float(p["rendement_annuel"]),
                                help="À titre indicatif : un livret rapporte quelques %, les actions mondiales "
                                     "ont fait en moyenne autour de 7 %/an sur le long terme, avec de fortes variations.")
    duree = c4.number_input("Durée (années)", min_value=1, max_value=70, step=1, value=int(p["duree_annees"]))

    # On sauvegarde seulement si un chiffre a changé (évite de réécrire le fichier à chaque relance)
    nouveaux = {"capital_initial": capital, "versement_mensuel": versement,
                "rendement_annuel": rendement, "duree_annees": int(duree)}
    if nouveaux != p:
        sauver_parametres(nouveaux)  # gardé pour la prochaine fois

    df = simuler(capital, versement, rendement, duree)
    final = df.iloc[-1]  # dernière ligne = la dernière année

    m1, m2, m3 = st.columns(3)
    m1.metric(f"Valeur dans {int(duree)} ans", euros(final["Valeur"]))
    m2.metric("Argent versé par toi", euros(final["Argent versé"]))
    part = final["Intérêts gagnés"] / final["Valeur"] * 100 if final["Valeur"] else 0
    m3.metric("Intérêts gagnés", euros(final["Intérêts gagnés"], signe=True),
              f"{part:.0f} % du total", delta_color="off", delta_arrow="off")

    # melt "déplie" le tableau : au lieu d'une colonne par catégorie, une ligne par (année, catégorie).
    # C'est le format qu'attend plotly pour colorier chaque catégorie différemment
    graph = df.melt(id_vars="Année", value_vars=["Argent versé", "Intérêts gagnés"],
                    var_name="Part", value_name="€")
    # Graphique en aires empilées : bleu = ton argent, vert = les intérêts par-dessus
    fig = px.area(graph, x="Année", y="€", color="Part",
                  color_discrete_map={"Argent versé": "#3b82f6", "Intérêts gagnés": VERT})
    fig.update_layout(legend=dict(orientation="h", y=1.1, title=None), hovermode="x unified",
                      margin=dict(t=30, b=0, l=0, r=0))
    st.plotly_chart(fig, width="stretch")

    with st.expander("Voir le détail année par année"):
        st.dataframe(
            df.style.format({"Argent versé": "{:,.0f} €", "Valeur": "{:,.0f} €", "Intérêts gagnés": "{:+,.0f} €"}),
            hide_index=True, width="stretch",
        )

    st.caption("Le rendement est une hypothèse, pas une garantie : en bourse, certaines années sont négatives.")


# ======================================================================
# Barre de navigation (en haut de la page)
# Chaque st.Page relie une fonction ci-dessus à un onglet du menu.
# navigation.run() exécute uniquement la fonction de la page choisie.
# (La barre latérale, elle, est affichée sur toutes les pages, car elle est en dehors des fonctions)
# ======================================================================

navigation = st.navigation(
    [
        st.Page(page_tableau_de_bord, title="Tableau de bord", icon="📊", url_path="tableau-de-bord", default=True),
        st.Page(page_ventes, title="Ventes & résultats", icon="💰", url_path="ventes"),
        st.Page(page_journal, title="Journal des opérations", icon="🧾", url_path="journal"),
        st.Page(page_interets_composes, title="Intérêts composés", icon="🧮", url_path="interets-composes"),
    ],
    position="top",
)
navigation.run()
