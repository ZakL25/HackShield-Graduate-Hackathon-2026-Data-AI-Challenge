# ClaimLens

- Le backend utilise Python 3.11 ou plus récent, Pydantic v2 et pytest. Les modèles de vision, transcription et recherche dense restent optionnels.
- Le contrat partagé est décrit dans `API_SPEC.md`. Générer `contracts/claimlens-openapi.json` depuis FastAPI. Coordonner les modifications du contrat avec le frontend.
- Préserver `contracts/evidence-store.schema.json`, les données officielles dans `data/` et le jeu d’évaluation réservé. Lire les labels de référence uniquement dans les tests et l’évaluation.
- L’arbitre déterministe reçoit uniquement un EvidenceStore validé. Les extracteurs peuvent lire les pièces. Le cœur reste indépendant de FastAPI.
- Toute conclusion doit citer les preuves et clauses pertinentes. Conserver les limites, l’origine des observations, les résultats en cache et les erreurs visibles.
- Une pièce manquante conduit à une revue si elle bloque un contrôle. Une contradiction matérielle établie conserve son effet sur le routage.
- Réserver les secrets aux variables d’environnement et les poids des modèles à un stockage local externe. Le service sans authentification s’exécute en local.
- Le frontend génère ses types depuis le snapshot OpenAPI. Les simulations et les fixtures restent identifiées. Les extraits et transcriptions sont du texte.
- Exécuter les tests backend et vérifier le snapshot avant livraison. Le frontend valide son lint et son build dans son périmètre.
