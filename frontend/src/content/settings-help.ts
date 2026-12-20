// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
// Guides pas a pas des groupes de Configuration (icone info a cote du titre du groupe).

export interface GroupHelp {
  title: string;
  body: string;
}

export const GROUP_HELP: Record<string, GroupHelp> = {
  notifications: {
    title: "Configurer Discord pas à pas",
    body: `## 1. Avoir un serveur Discord

- Ouvrir Discord (application ou discord.com), se connecter.
- Si vous n'avez pas de serveur à vous : cliquer sur **+** (Ajouter un serveur) dans la colonne de gauche, **Créer le mien**, **Pour moi et mes amis**, donner un nom (ex. Maz CryptoBot), **Créer**.

## 2. Créer un salon pour les notifications

- Dans le serveur, à côté de **Salons textuels**, cliquer sur **+**.
- Type **Texte**, nom par exemple \`crypto-alertes\`, **Créer le salon**.
- Facultatif : cocher **Salon privé** pour être seul à le voir.

## 3. Créer le webhook

- Survoler le salon, cliquer sur la roue dentée **Modifier le salon**.
- Menu **Intégrations**, puis **Webhooks**, puis **Nouveau webhook**.
- Cliquer sur le webhook créé : donner un nom (ex. Maz CryptoBot) et, si vous le souhaitez, téléverser le logo comme avatar (fichier \`frontend/public/brand/logo-mark-128.png\`).
- Vérifier que le salon choisi est bien \`crypto-alertes\`.
- Cliquer sur **Copier l'URL du webhook**, puis **Enregistrer les modifications**.

L'URL ressemble à \`https://discord.com/api/webhooks/123456789/abcDEF...\`. C'est un secret : quiconque la connaît peut écrire dans le salon. Ne la partagez pas ; en cas de fuite, supprimez le webhook et recréez-en un.

## 4. Récupérer votre identifiant utilisateur (pour être mentionné)

- **Paramètres utilisateur** (roue dentée en bas à gauche), **Avancés**, activer **Mode développeur**.
- Fermer les paramètres, clic droit sur votre nom (dans la liste des membres ou sur un de vos messages), **Copier l'identifiant utilisateur**.
- C'est un nombre de 17 à 20 chiffres, par exemple \`123456789012345678\`.
- Sur mobile : appui long sur votre profil, **Copier l'identifiant**.

Les mentions déclenchent une notification push sur votre téléphone. Vérifier dans les paramètres de notification du serveur que les **@mentions** sont autorisées.

## 5. Renseigner la plateforme

Dans ce groupe **Notifications Discord** :

1. Coller l'URL dans **URL du webhook**.
2. Coller l'identifiant dans **Id utilisateur à mentionner**.
3. Cocher **Activer Discord**.
4. Choisir les **Catégories envoyées** et les **Catégories avec mention** (par défaut : ordres, résumés, recommandations, opportunités, alertes).
5. Régler l'**Heure du résumé quotidien** (20:00 par défaut, heure de Paris).
6. Cliquer sur **Enregistrer**, puis sur **Tester** : un message "Maz CryptoBot : test de notification OK" doit arriver dans le salon, avec votre mention.

## En cas de problème

- **Tester répond "URL du webhook absente"** : l'URL n'a pas été enregistrée, recoller puis Enregistrer.
- **"URL de webhook Discord invalide"** : copier l'URL entière depuis Discord (elle commence par \`https://discord.com/api/webhooks/\`).
- **"envoi refusé par Discord"** : le webhook a été supprimé ou l'URL est incomplète, en recréer un.
- **Pas de mention** : vérifier l'identifiant (chiffres uniquement) et que la catégorie est cochée dans **Catégories avec mention**.
- **Rien n'arrive alors que le test marche** : vérifier **Activer Discord** et la **Sévérité minimale** (info reçoit tout).
- Les liens des messages ouvrent l'interface sur le Mac qui fait tourner la plateforme.`,
  },
};
