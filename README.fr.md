# Claude Wrapped

Le récapitulatif de votre temps passé avec Claude Code, sous forme de page animée à ouvrir dans le navigateur. Tapez `/wrapped` et obtenez quatorze slides : messages envoyés, heures actives, tokens, coût au tarif de l'API, heure de pointe, calendrier d'activité, records, outils, projets, langages, style de travail, badges, et une carte à enregistrer en image.

Tout est calculé sur votre machine. Rien n'est envoyé.

[English version](README.md)

![La slide de coût, avec des données de démonstration inventées](docs/cost.jpg)

![La carte à partager, avec des données de démonstration inventées](docs/card.jpg)

## Installer

Copiez ce dossier dans votre répertoire de skills personnel, sous le nom `wrapped`.

macOS et Linux :

```bash
git clone https://github.com/GirardotN/claude-wrapped.git ~/.claude/skills/wrapped
```

Windows (PowerShell) :

```powershell
git clone https://github.com/GirardotN/claude-wrapped.git "$env:USERPROFILE\.claude\skills\wrapped"
```

Il faut Python 3.8 ou plus récent. Rien d'autre à installer.

## Utiliser

Dans Claude Code :

```
/wrapped              l'année en cours
/wrapped 2025         une année donnée
/wrapped 2026-11      un mois donné
/wrapped mois         le mois en cours
/wrapped semaine      les 7 derniers jours
/wrapped 30j          les 30 derniers jours
/wrapped tout         tout votre historique
/wrapped tout en      choisir la langue (fr ou en)
/wrapped privé        ne pas inscrire les noms de projets, fichiers, commandes et skills
/wrapped demo         données inventées, pour les captures d'écran
```

Ou directement, sans Claude :

```bash
python wrapped.py 2026 fr
```

Dans la page : Espace ou les flèches pour changer de slide, `L` pour changer de langue, `P` pour masquer les noms de projets et de fichiers, `F` pour le plein écran.

## Ce qui est mesuré

| Slide | D'où vient le chiffre |
|---|---|
| Messages | Les messages que vous avez tapés. Les résultats d'outils, les consignes des sous-agents et les messages injectés par l'application ne comptent pas. |
| Temps actif | Les intervalles entre deux événements consécutifs, comptés seulement s'ils durent moins de 5 minutes, sur une seule chronologie pour ne pas doubler les sessions parallèles. |
| Tokens | L'usage enregistré avec chaque réponse, compté une fois par réponse. |
| Lignes de code | Les correctifs enregistrés après chaque modification. |
| Projets | Le dossier dans lequel chaque session a démarré. Les worktrees sont rattachés à leur projet. |
| Marathon | La plus longue période sans pause de plus de 15 minutes. |

Les sessions reprises ou dupliquées recopient des lignes dans un nouveau fichier. Chaque ligne est comptée une seule fois.

### Coût au tarif de l'API

Une slide indique ce que le même usage aurait coûté à l'API Claude, par modèle et par type de tokens. Chaque réponse est tarifée séparément, avec les tarifs publics inscrits dans `wrapped.py` (`PRICES`, relevés à la date `PRICES_DATE`) :

- entrée, sortie, lecture de cache, écriture de cache 5 minutes et 1 heure ont chacune leur tarif ;
- Claude Haiku 5.5 passe au tarif supérieur quand le prompt dépasse 100 000 tokens ;
- le mode rapide double le tarif sur les modèles qui le proposent ;
- les recherches web (facturées à part par l'API) ne sont pas comptées.

C'est une estimation : un abonnement n'est pas facturé au token. Quand les tarifs changent, corrigez `PRICES`, ou créez `~/.claude/wrapped/prices.json` avec des tarifs en dollars par million de tokens, indexés par le début de l'identifiant du modèle :

```json
{
  "claude-opus-5-5": { "input": 4, "output": 20, "cache_read": 0.2, "cache_write_5m": 5, "cache_write_1h": 8 }
}
```

### Une seule machine

Le skill lit les transcriptions présentes sur l'ordinateur où il s'exécute. Les sessions lancées sur un autre ordinateur ou dans le cloud n'y figurent pas.

## Confidentialité et sécurité

- `wrapped.py` n'utilise que la bibliothèque standard de Python. Il n'ouvre aucune connexion et ne lance aucun autre programme. Il demande au système d'ouvrir la page terminée dans le navigateur ; `--no-open` l'évite.
- Il lit `~/.claude/projects/**/*.jsonl` (ou `$CLAUDE_CONFIG_DIR/projects`).
- Il écrit deux fichiers, tous deux dans `~/.claude/wrapped/` : `cache.json` et la page. Le cache contient des compteurs, des horodatages, des noms d'outils et des noms de fichiers. Il ne contient ni le texte de vos messages ni le contenu de vos fichiers.
- La page porte une Content-Security-Policy `default-src 'none'` : elle ne peut charger ni script, ni police, ni image, ni envoyer de requête.
- Le texte issu des transcriptions est échappé avant d'être intégré et n'est jamais inséré autrement que comme du texte.
- La page contient vos noms de projets et de fichiers. Avant d'envoyer le fichier HTML à quelqu'un, générez-le avec `privé`. La carte en image ne contient jamais de noms.
- Le skill active `disable-model-invocation` : il ne s'exécute que si vous tapez `/wrapped`. Il ne pré-autorise aucun outil : Claude Code vous demande votre accord avant de lancer la commande.

## Développer

```bash
python -m unittest discover -s tests
python wrapped.py demo --out demo.html
```

`wrapped.py` lit et agrège ; `template.html` contient tout le balisage, les styles et les deux langues. Pour ajouter une langue, ajoutez un bloc à `STR` dans le gabarit.

## Crédits

L'idée d'un skill `/wrapped` vient de [natedemoss/Claude-Code-Wrapped-Skill](https://github.com/natedemoss/Claude-Code-Wrapped-Skill). Ceci est une réécriture indépendante, sans code commun.

Licence MIT.
