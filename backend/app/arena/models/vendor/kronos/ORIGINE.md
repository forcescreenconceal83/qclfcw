# Origine du code Kronos

- Dépôt : https://github.com/shiyu-coder/Kronos (branche `master`)
- Commit : `67b630e67f6a18c9e9be918d9b4337c960db1e9a` (2026-04-13), copié le 2026-11-02
- Licence : MIT, Copyright (c) 2025 ShiYu (fichier `LICENSE` copié tel quel)
- Fichiers copiés : `model/kronos.py` et `model/module.py`, rien d'autre (ni entraînement, ni webui, ni exemples).
- Seule modification : dans `kronos.py`, `sys.path.append("../")` et `from model.module import *` sont remplacés par l'import relatif `from .module import *`. Le `__init__.py` est réécrit (sans `print`).
- Ce dossier est exclu de ruff et de mypy (style du dépôt d'origine conservé pour faciliter les mises à jour).
- Article : Kronos, A Foundation Model for the Language of Financial Markets, arXiv 2508.02739.

Les poids (`NeoQuasar/Kronos-mini`, `Kronos-small`, `Kronos-Tokenizer-2k`, `Kronos-Tokenizer-base`) ne sont pas ici : `scripts/arena_models_pull.py` les télécharge dans `data/arena/models/`.


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
