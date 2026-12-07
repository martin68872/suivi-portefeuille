# Suivi de portefeuille boursier

![Tableau de bord](capture.png)

Une application web en Python pour suivre mes placements en bourse. J'enregistre mes achats et mes ventes, et l'application calcule la valeur du portefeuille avec les cours en direct de **Yahoo Finance**, ce que j'ai gagné ou perdu, et l'évolution dans le temps.

Elle tourne en local (Streamlit) et se lance en un double-clic.

## Fonctionnalités

| Page | Contenu |
|---|---|
| **Tableau de bord** | valeur actuelle, argent investi, plus-value latente et réalisée, une ligne par achat, graphique de répartition, courbe d'évolution |
| **Ventes & résultats** | une carte par vente : gain en € et en %, durée de détention, achats concernés, filtres gains / pertes |
| **Journal des opérations** | toutes les opérations, avec suppression |
| **Intérêts composés** | simulation d'une épargne (capital, versement mensuel, rendement, durée), avec graphique |

- **Un achat = une ligne** : chaque achat garde son propre prix (pas de prix moyen). À la vente, on choisit quel achat on vend.
- **Vérifications** : avant d'enregistrer une vente ou de supprimer une opération, l'application teste le résultat. Impossible de vendre plus que ce qu'on possède ou de supprimer un achat déjà vendu.
- **Cours en euros**, gardés en mémoire 10 minutes (bouton pour les actualiser).

## Lancer le projet

**Prérequis :** Python 3.10 ou plus récent

```bash
cd suivi-portefeuille
pip install -r requirements.txt
python -m streamlit run portefeuille.py
```

Sous Windows, un double-clic sur `lancer_portefeuille.bat` fait la même chose.

La base de données `portefeuille.db` est créée automatiquement au premier lancement. Pour tester sans toucher à ses vraies données :

```bash
set PORTEFEUILLE_DB=test.db
python -m streamlit run portefeuille.py
```

Le calculateur d'intérêts composés existe aussi en version terminal : `python interets_composes.py`.

## Comment ça marche

- **Données** : une base SQLite avec une table `operations` (achats et ventes). Une vente garde le numéro de l'achat qu'elle vend.
- **Calculs** : à chaque affichage, l'application rejoue toutes les opérations dans l'ordre des dates pour reconstruire le portefeuille. Le prix de revient de chaque achat inclut les frais.
- **Streamlit** relance tout le programme à chaque clic : les cours sont donc mis en cache pour ne pas être retéléchargés à chaque fois.

## Problèmes rencontrés

| Problème | Solution |
|---|---|
| L'antivirus (Avast) bloquait la connexion à Yahoo Finance (erreur de certificat) | au lancement, l'application ajoute les certificats de Windows à ceux de Python dans `certificats.pem` |
| Yahoo Finance bloquait parfois les requêtes | la connexion imite le navigateur Chrome (`curl_cffi`) |
| Le chemin du dossier contenait un accent, illisible pour la bibliothèque réseau | utilisation du nom court du dossier donné par Windows |

## Structure

```
suivi-portefeuille/
├── portefeuille.py          # l'application web (données, calculs, interface)
├── interets_composes.py     # calculateur d'intérêts composés en terminal
├── lancer_portefeuille.bat  # lancement en un double-clic (Windows)
└── requirements.txt         # bibliothèques à installer
```

Fichiers créés automatiquement et non publiés : `portefeuille.db` (les opérations), `certificats.pem`, `parametres.json`.

## Technologies

| Outil | Rôle |
|---|---|
| **Python** | langage du projet |
| **Streamlit** | interface web |
| **SQLite** | base de données |
| **pandas** | tableaux et calculs |
| **Plotly** | graphiques interactifs |
| **yfinance** | cours de bourse et taux de change |
| **Matplotlib** | graphique du calculateur en terminal |

## Limites et pistes d'amélioration

- Gérer les dividendes et l'argent disponible sur le compte
- Convertir les cours passés avec le taux de change de l'époque (aujourd'hui : taux du jour)
- Pouvoir modifier une opération au lieu de la supprimer et la ressaisir
- Séparer le code en plusieurs fichiers et ajouter des tests automatisés
