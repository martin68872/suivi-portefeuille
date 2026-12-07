"""
Calculateur d'intérêts composés
-------------------------------
Simule l'évolution d'une épargne avec un capital de départ,
un versement mensuel et un rendement annuel supposé.

Les derniers paramètres saisis sont sauvegardés dans "parametres.json"
pour être reproposés au prochain lancement.

Lancement :  python interets_composes.py
Graphique :  nécessite matplotlib  ->  pip install matplotlib
"""

import json   # lire / écrire le fichier parametres.json
import os     # vérifier si un fichier existe

# Fichier où sont gardés les derniers chiffres saisis (partagé avec la page "Intérêts composés" de portefeuille.py)
FICHIER_PARAMS = "parametres.json"

# Valeurs proposées au tout premier lancement
PARAMS_PAR_DEFAUT = {
    "capital_initial": 1000.0,
    "versement_mensuel": 50.0,
    "rendement_annuel": 5.0,   # en %
    "duree_annees": 20,
}


# ---------- Sauvegarde / chargement (pour garder les données) ----------

def charger_parametres():
    """Relit les derniers paramètres s'ils existent, sinon valeurs par défaut."""
    if os.path.exists(FICHIER_PARAMS):
        try:
            with open(FICHIER_PARAMS, encoding="utf-8") as f:
                # {**A, **B} fusionne deux dictionnaires : les valeurs de B remplacent celles de A.
                # Si le fichier ne contient pas tous les paramètres, ceux qui manquent gardent leur valeur par défaut
                return {**PARAMS_PAR_DEFAUT, **json.load(f)}
        except (json.JSONDecodeError, OSError):
            pass  # fichier abîmé ou illisible -> on utilise les valeurs par défaut
    return dict(PARAMS_PAR_DEFAUT)  # dict(...) = une copie, pour ne jamais modifier les valeurs par défaut


def sauver_parametres(params):
    """Écrit les paramètres dans parametres.json (indent=2 : fichier lisible, sur plusieurs lignes)."""
    with open(FICHIER_PARAMS, "w", encoding="utf-8") as f:
        json.dump(params, f, indent=2)


# ---------- Saisie ----------

def demander_nombre(question, defaut, entier=False):
    """Pose une question ; Entrée = garder la valeur proposée."""
    # On repose la question tant que la réponse n'est pas valide
    while True:
        # strip() enlève les espaces autour ; replace : on accepte "5,5" (virgule française) comme "5.5"
        reponse = input(f"{question} [{defaut}] : ").strip().replace(",", ".")
        if reponse == "":       # simple Entrée -> on garde la valeur proposée
            return defaut
        try:
            # Conversion du texte en nombre (déclenche une ValueError si ce n'est pas un nombre)
            valeur = int(reponse) if entier else float(reponse)
            if valeur < 0:
                print("  -> Merci d'entrer un nombre positif.")
                continue        # on recommence la boucle (nouvelle question)
            return valeur
        except ValueError:
            print("  -> Ce n'est pas un nombre valide, réessaie.")


# ---------- Calcul ----------

def simuler(capital_initial, versement_mensuel, rendement_annuel, duree_annees):
    """
    Calcul mois par mois.
    Retourne une liste par année : (année, total_verse, valeur_totale).
    """
    # Taux mensuel ÉQUIVALENT au taux annuel : 12 mois à ce taux donnent exactement le rendement annuel.
    # Ex : 5 %/an -> environ 0,407 %/mois (et pas 5 / 12 = 0,417 %, qui donnerait un peu plus de 5 % sur l'année)
    taux_mensuel = (1 + rendement_annuel / 100) ** (1 / 12) - 1

    valeur = capital_initial        # ce que vaut l'épargne
    total_verse = capital_initial   # ce que tu as mis de ta poche
    resultats = [(0, total_verse, valeur)]  # année 0 = le départ

    for mois in range(1, duree_annees * 12 + 1):
        # Chaque mois : l'argent déjà placé rapporte des intérêts, PUIS on ajoute le versement du mois.
        # Les intérêts rapportent eux-mêmes des intérêts le mois suivant : ce sont les "intérêts composés"
        valeur = valeur * (1 + taux_mensuel) + versement_mensuel
        total_verse += versement_mensuel
        if mois % 12 == 0:  # tous les 12 mois, on note une ligne (mois // 12 = numéro de l'année)
            resultats.append((mois // 12, total_verse, valeur))

    return resultats


def euros(montant):
    """Met un nombre au format "12 345 €" (sans décimales, espace entre les milliers)."""
    return f"{montant:,.0f} €".replace(",", " ")


# ---------- Affichage ----------

def afficher_tableau(resultats):
    """Affiche le tableau année par année dans le terminal, puis le résumé final."""
    print()
    # {texte:>14} = texte aligné à droite sur 14 caractères : les colonnes restent bien alignées
    print(f"{'Année':>5} | {'Total versé':>14} | {'Valeur':>14} | {'Intérêts gagnés':>16}")
    print("-" * 60)  # ligne de 60 tirets
    for annee, verse, valeur in resultats:
        print(f"{annee:>5} | {euros(verse):>14} | {euros(valeur):>14} | {euros(valeur - verse):>16}")

    # Résumé : on reprend la dernière année ("_" = l'année, qu'on n'utilise pas)
    _, verse, valeur = resultats[-1]
    print()
    print(f"Au final : {euros(valeur)}")
    print(f"  dont versé par toi : {euros(verse)}")
    part = (valeur - verse) / valeur * 100 if valeur > 0 else 0
    print(f"  dont intérêts      : {euros(valeur - verse)}  ({part:.0f} % du total)")


def afficher_graphique(resultats, params):
    """Affiche le graphique : argent versé en bas, intérêts par-dessus."""
    # matplotlib est importé ici (et pas en haut du fichier) : si il n'est pas installé,
    # le programme affiche quand même le tableau au lieu de planter dès le lancement
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("\n(Pour voir le graphique, installe matplotlib :  pip install matplotlib)")
        return

    # On sépare les résultats en 3 listes : les années, l'argent versé, la valeur
    annees = [r[0] for r in resultats]
    verses = [r[1] for r in resultats]
    valeurs = [r[2] for r in resultats]

    plt.figure(figsize=(10, 6))  # taille de la fenêtre (en pouces)
    # fill_between colorie la zone entre deux courbes (alpha=0.5 : à moitié transparent)
    plt.fill_between(annees, 0, verses, alpha=0.5, label="Argent versé")             # de 0 jusqu'à l'argent versé
    plt.fill_between(annees, verses, valeurs, alpha=0.5, label="Intérêts composés")  # de l'argent versé jusqu'à la valeur
    plt.plot(annees, valeurs, linewidth=2, label="Valeur totale")
    plt.title(
        f"{euros(params['capital_initial'])} au départ + {euros(params['versement_mensuel'])}/mois "
        f"à {params['rendement_annuel']} %/an"
    )
    plt.xlabel("Années")
    plt.ylabel("Euros")
    plt.grid(alpha=0.3)   # quadrillage léger
    plt.legend()
    plt.tight_layout()    # ajuste les marges pour que rien ne soit coupé
    plt.show()


# ---------- Programme principal ----------

def main():
    print("=== Calculateur d'intérêts composés ===")
    print("(Appuie sur Entrée pour garder la valeur entre crochets)\n")

    # 1) On propose les derniers chiffres utilisés, puis on les sauvegarde pour la prochaine fois
    p = charger_parametres()
    p["capital_initial"] = demander_nombre("Capital de départ (€)", p["capital_initial"])
    p["versement_mensuel"] = demander_nombre("Versement mensuel (€)", p["versement_mensuel"])
    p["rendement_annuel"] = demander_nombre("Rendement annuel supposé (%)", p["rendement_annuel"])
    p["duree_annees"] = demander_nombre("Durée (années)", p["duree_annees"], entier=True)
    sauver_parametres(p)

    # 2) Calcul. **p "déballe" le dictionnaire : simuler(capital_initial=..., versement_mensuel=..., ...)
    resultats = simuler(**p)

    # 3) Affichage
    afficher_tableau(resultats)

    print("\nRappel : le rendement est une hypothèse, pas une garantie.")
    afficher_graphique(resultats, p)


# Ce bloc ne s'exécute que si on lance CE fichier directement (python interets_composes.py),
# pas si un autre fichier l'importe
if __name__ == "__main__":
    main()
