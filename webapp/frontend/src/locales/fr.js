// locales/fr.js — Français — register: vous. Translate aggressively: 'conformité', never 'compliance'.
//
// `keyed` maps dotted keys (see locales/en.js). `byEn` maps the English sentence to its translation.
// Anything missing falls back to English, so this file is safe to fill in incrementally.
// NEVER translate the instrument names: NIS2, CRA / Cyber Resilience Act, DORA, EU AI Act, GDPR is
// the exception (RGPD / RODO). Product nouns stay English where the national security press keeps
// them English. Cite the NATIONAL transposition, not the Directive article, in customer-facing copy.
//
// Typography: French spacing is baked in as \u00a0 (nbsp) before : ; ! ? and inside « guillemets ».
// Fragments that concatenate with an inline <span> carry their leading/trailing space on purpose —
// e.g. "Ce que vous ne voyez pas est " + "déjà public". Never trim them.
// tab.* labels are capped at 8 characters: six of them share one 360px phone row.

export const keyed = {
  "perseus.more": "Tout sur Perseus",
  "nav.perseus": "Perseus",
  "ps.kick": "Perseus · pour MSP, opérateurs et intégrateurs",
  "ps.h1a": "Nous vous aidons à vendre de la cybersécurité.",
  "ps.h1b": "Chaque mois.",
  "ps.sub": "Perseus est un gardien de sécurité IA pour les sites et applications de vos clients. Vous le vendez sous votre nom, nous l'exploitons, et l'abonnement mensuel se renouvelle tout seul.",
  "ps.cta1": "Parlons d'un essai",
  "ps.cta2": "Programme partenaires",
  "ps.ctaDemo": "Voir d'abord un rapport Herkos",
  "ps.f1n": "30",
  "ps.f1": "jours en observation seule, pour le prouver sur le trafic réel",
  "ps.f2": "modification du pare-feu chez le client",
  "ps.f3": "devant chaque site et application",
  "ps.probK": "Votre problème",
  "ps.probH": "La connectivité est banalisée. La cyber est difficile à vendre.",
  "ps.probL": "Le client est déjà à vous. Mais votre marge sur la connectivité baisse chaque année, et les affaires de sécurité piétinent.",
  "ps.p1h": "« Tout va bien chez nous. »",
  "ps.p1b": "Le responsable informatique du client dit que la sécurité est couverte et de rappeler lors d'un appel d'offres. La plupart des appels s'arrêtent là.",
  "ps.p2h": "Vos commerciaux vendent des tuyaux",
  "ps.p2b": "Les account managers connaissent les liens, la bande passante et les SLA. Pare-feu, SOC et sécurité IA leur semblent trop techniques à présenter.",
  "ps.p3h": "Un SOC est une marche trop haute",
  "ps.p3b": "Les SOC des grandes marques sont chers et longs à mettre en place. Un client petit ou moyen ne signe pas cela au premier appel.",
  "ps.probNeed": "Ce qu'il vous faut : la preuve que tout ne va pas bien chez le client, et un produit assez petit pour dire oui.",
  "ps.momK": "Le moment des cinq secondes",
  "ps.momH": "Montrez-leur qui frappe à leur porte",
  "ps.momL": "Nous avons appliqué l'analyse de Perseus à notre propre petit site. Toute entreprise avec un site voit la même chose.",
  "ps.m1": "requêtes analysées",
  "ps.m2": "sources se sont comportées comme des scanners d'attaque",
  "ps.m3": "requêtes en forme d'attaque en 14 jours",
  "ps.momUse": "En rendez-vous, montrez au client cette vue pour son propre site. C'en est fini du « tout va bien ».",
  "ps.howK": "Ce que fait Perseus",
  "ps.howH": "Observer. Décider. Agir.",
  "ps.howL": "Un gardien de sécurité devant les sites et applications du client, 24 heures sur 24.",
  "ps.w1k": "01 · Observer",
  "ps.w1h": "Chaque visiteur",
  "ps.w1b": "Reconnaît les attaques qui visent tous les sites : sondes WordPress, fichiers de mots de passe volés, panneaux d'administration exposés, injection SQL et bien d'autres.",
  "ps.w2k": "02 · Décider",
  "ps.w2h": "En quelques millisecondes",
  "ps.w2b": "C'est le code qui décide, vite. Quatre modèles d'IA de quatre éditeurs examinent ensuite les résultats et ajustent les règles. Ils conseillent, ils ne commandent jamais.",
  "ps.w3k": "03 · Agir",
  "ps.w3h": "En sécurité",
  "ps.w3b": "Ralentit l'attaquant, puis le bloque pour une durée fixe. Chaque blocage expire de lui-même. Tout ce qui est plus important passe à un humain, preuves jointes.",
  "ps.howNote": "Il ne remplace ni le pare-feu, ni le WAF, ni le SIEM du client. Il couvre l'espace entre eux.",
  "ps.objK": "Pourquoi les clients disent oui",
  "ps.objH": "Chaque objection a déjà sa réponse",
  "ps.objL": "Les six questions d'un responsable informatique, et la réponse en une ligne que donne votre commercial.",
  "ps.q1": "« Est-ce que cela va casser notre réseau ? »",
  "ps.a1": "Aucune modification du pare-feu, du routage ou du réseau. Il se place devant l'application.",
  "ps.q2": "« Et s'il bloque un client ? »",
  "ps.a2": "Les blocages sont limités dans le temps et expirent. Si quelque chose tombe en panne dans Perseus, le trafic passe.",
  "ps.q3": "« Et le RGPD ? »",
  "ps.a3": "Le gardien tourne à côté de l'application, et les adresses des visiteurs peuvent être stockées sous forme hachée.",
  "ps.q4": "« Nous avons déjà un WAF. »",
  "ps.a4": "Gardez-le. Un WAF vérifie une requête ; Perseus observe le visiteur dans la durée.",
  "ps.q5": "« L'auditeur l'acceptera-t-il ? »",
  "ps.a5": "Aligné sur NIST 800-53, OWASP et MITRE ATT&CK. Chaque décision est journalisée.",
  "ps.q6": "« Comment savoir que cela fonctionne ? »",
  "ps.a6": "30 jours en observation seule sur votre trafic réel avant de bloquer quoi que ce soit.",
  "ps.playK": "Comment le vendre",
  "ps.playH": "Le plan des 30 jours",
  "ps.playL": "Pas d'appel d'offres, pas de grand projet. Quatre étapes simples du premier appel à la facture mensuelle.",
  "ps.d1k": "Jour 1",
  "ps.d1h": "Ouvrir la porte",
  "ps.d1b": "Lancez une évaluation Herkos sur le nom du client. Montrez les failles en deux minutes.",
  "ps.d2k": "Semaine 1",
  "ps.d2h": "Installer en observation",
  "ps.d2b": "Perseus se place devant un site ou une application. Rien n'est encore bloqué.",
  "ps.d3k": "Semaines 2-3",
  "ps.d3h": "Montrer les attaques",
  "ps.d3b": "Partagez le rapport des attaques réelles sur son propre site. C'est le moment des cinq secondes.",
  "ps.d4k": "Semaine 4",
  "ps.d4h": "Activer, signer",
  "ps.d4b": "Le client active le blocage et signe une formule mensuelle. Vous facturez, et cela se renouvelle.",
  "ps.playNote": "Nous formons vos commerciaux, vous accompagnons aux premiers rendez-vous et gérons la partie technique.",
  "ps.fitK": "À qui le vendre",
  "ps.fitH": "Commencez par les clients que vous servez déjà",
  "ps.fitL": "Perseus convient aux entreprises qui ont des sites, portails ou API et pas d'équipe de sécurité 24h/24.",
  "ps.fit1h": "Idéal pour",
  "ps.fit1a": "Petites et moyennes entreprises, jusqu'à environ 1 000 salariés",
  "ps.fit1b": "Portails clients, boutiques en ligne, sites de réservation, API",
  "ps.fit1c": "Entreprises réglementées qui doivent prouver une surveillance (NIS2, DORA)",
  "ps.fit1d": "Vos propres clients de connectivité et d'hébergement",
  "ps.fit2h": "Parlez à",
  "ps.fit2a": "Le directeur commercial, pas seulement l'informatique",
  "ps.fit2b": "Le responsable du site ou du portail client",
  "ps.fit2c": "La personne qui répond à l'auditeur",
  "ps.fit2d": "Montrez d'abord la vue des attaques, la technologie ensuite",
  "ps.fit3h": "Pas adapté (pour l'instant)",
  "ps.fit3a": "Les grands groupes mondiaux qui ont besoin d'un SOC de 500 personnes",
  "ps.fit3b": "Les entreprises sans système exposé sur le web",
  "ps.fit3c": "Ceux qui veulent une protection réseau plutôt que web",
  "ps.nextK": "Prochaine étape",
  "ps.nextH": "Choisissez trois clients. Nous faisons les 30 jours avec vous.",
  "ps.n1h": "Signer l'accord de partenariat",
  "ps.n1b": "Choisissez le niveau partenaire adapté à votre façon de vendre.",
  "ps.n2h": "Nommer trois clients",
  "ps.n2b": "Nous lançons Herkos sur eux le jour même.",
  "ps.n3h": "Lancer trois essais de 30 jours",
  "ps.n3b": "D'abord en observation, puis activation et facturation.",
  "ps.nextNote": "Les formules et conditions partenaires se conviennent directement avec vous.",
  "cab.reconnecting": "Le serveur se met à jour. Reconnexion en cours, vous restez connecté…",
  "sell.kick": "Pour les opérateurs, MSP et intégrateurs IT",
  "sell.h2a": "Vos clients vous font déjà confiance.",
  "sell.h2b": "Donnez-leur une raison d'acheter de la sécurité.",
  "sell.lede": "Vous vendez de la connectivité, du cloud ou des services IT. Herkos transforme le nom de n'importe quel client en un rapport sur ce qu'un attaquant voit déjà, chiffré en euros, et ce rapport est votre raison d'appeler. Perseus est le service mensuel que vous vendez dans la foulée. Le client reste le vôtre, sous votre propre marque si vous le souhaitez.",
  "sell.seeK": "HERKOS · VOIR",
  "sell.seeH": "Saisissez un nom d'entreprise",
  "sell.seeB": "Environ deux minutes plus tard : chaque système exposé, le risque en euros, qui attaquerait et quelles lois s'appliquent. Rien ne touche le client, aucune autorisation n'est donc nécessaire.",
  "sell.fixK": "VOUS · CORRIGEZ",
  "sell.fixH": "Vendez la correction",
  "sell.fixB": "Un correctif, un pare-feu, un service managé. Le rapport montre au client ce qui ne va pas et ce que coûte le statu quo.",
  "sell.guardK": "PERSEUS · PROTÉGER",
  "sell.guardH": "Un gardien de sécurité IA",
  "sell.guardB": "Se place devant les sites et applications du client, repère scanners et attaquants et les bloque en quelques millisecondes. Aucune modification du pare-feu. Chaque blocage expire de lui-même.",
  "sell.contract": "Un seul contrat partenaire couvre les deux produits.",
  "sell.cta1": "Devenir partenaire",
  "sell.cta2": "Parlez-nous",
  "perseus.kick": "Perseus",
  "perseus.h2a": "Le gardien qui reste",
  "perseus.h2b": "après le rapport.",
  "perseus.lede": "Herkos montre ce que voit un attaquant. Perseus arrête l'attaquant, chaque jour, sous forme d'abonnement mensuel. Il fonctionne devant ce que le client possède déjà et ne change rien en dessous.",
  "perseus.b1": "Reconnaît les scanners, les sondes de panneaux d'administration et les tentatives d'injection, et les bloque en quelques millisecondes.",
  "perseus.b2": "S'installe devant les sites et applications existants. Aucune modification du pare-feu ni du réseau.",
  "perseus.b3": "Chaque blocage est limité dans le temps et expire de lui-même. Rien n'est permanent.",
  "perseus.b4": "Quatre modèles d'IA de quatre éditeurs examinent les nouvelles règles. C'est le code qui décide.",
  "perseus.b5": "Une nouvelle règle observe d'abord et ne s'active que lorsque les preuves tiennent.",
  "perseus.b6": "Une règle qui commence à refuser de vrais visiteurs se désactive d'elle-même.",
  "foot.tag": "S4Biz Group · Herkos voit ce que voit un attaquant. Perseus arrête l'attaquant. Vendu par des partenaires IT, exploité depuis Francfort.",
  "admin.tabTasks": "Kaneo",
  "admin.tabCrm": "CRM",
  "tasks.h": "Tableau de tâches Kaneo sur tasks.herkos.net",
  "tasks.openBoard": "Ouvrir le tableau",
  "tasks.refresh": "Actualiser",
  "tasks.lede": "Qui peut se connecter, qui administre le tableau et ce que chacun y a fait. Une personne ajoutée ici entre avec le code herkos.net ; son compte Kaneo est créé à sa première connexion et le rôle défini ici s'applique sous 5 minutes. Un rôle défini ici l'emporte sur celui défini dans Kaneo.",
  "tasks.people": "personnes",
  "tasks.st.active": "connecté",
  "tasks.st.invited": "invité, pas encore connecté",
  "tasks.st.disabled": "bloqué",
  "tasks.st.domain": "connecté via @s4biz.io, absent de la liste",
  "tasks.projects": "projets",
  "tasks.tasks": "tâches",
  "tasks.dataFrom": "données du",
  "tasks.email": "E-mail",
  "tasks.name": "Nom",
  "tasks.role": "Rôle",
  "tasks.roleMember": "Membre",
  "tasks.roleAdmin": "Administrateur",
  "tasks.add": "Ajouter au tableau",
  "tasks.person": "Personne",
  "tasks.state": "État",
  "tasks.lastSeen": "Dernière visite",
  "tasks.lastAction": "Dernière action",
  "tasks.openTasks": "Tâches ouvertes",
  "tasks.done": "Terminées",
  "tasks.actions7d": "Actions, 7 jours",
  "tasks.fixed": "fixe",
  "tasks.pending": "appliqué à la prochaine synchronisation",
  "tasks.makeMember": "Passer membre",
  "tasks.makeAdmin": "Passer administrateur",
  "tasks.unlock": "Réautoriser",
  "tasks.lock": "Bloquer",
  "tasks.activityH": "Activité récente",
  "tasks.noActivity": "Aucune activité sur le tableau pour l'instant.",
  "tasks.when": "Quand",
  "tasks.who": "Qui",
  "tasks.what": "Quoi",
  "tasks.task": "Tâche",
  "tasks.loadFail": "Impossible de lire l'état de Kaneo.",
  "tasks.saved": "Enregistré.",
  "tasks.saveFail": "Non enregistré.",
  "tasks.loading": "Chargement de l'état du tableau…",
  "crm.h": "CRM sur crm.herkos.net",
  "crm.openApp": "Ouvrir le CRM",
  "crm.lede": "Qui peut se connecter au CRM, qui l'administre et ce que chacun y a fait. Seules les adresses @s4biz.io entrent, avec le code herkos.net. Le compte CRM apparaît à la première connexion et le rôle défini ici s'applique sous 5 minutes. Bloquer quelqu'un ferme ses sessions CRM à la prochaine synchronisation.",
  "crm.openDeals": "Affaires ouvertes",
  "crm.won": "Gagnées",
  "crm.openValue": "Pipeline ouvert",
  "crm.add": "Ajouter au CRM",
  "crm.lastSignin": "Dernière connexion",
  "crm.changes7d": "Modifications, 7 jours",
  "crm.subject": "Fiche",
  "crm.noActivity": "Aucune activité dans le CRM pour l'instant.",
  "crm.loadFail": "Impossible de lire l'état du CRM.",
  "crm.loading": "Chargement de l'état du CRM…",
  "crm.mailboxes": "Boîtes connectées",
  "crm.onDeals": "E-mails sur les affaires",
  "crm.mailbox": "Boîte mail",
  "crm.mb.connected": "connectée",
  "crm.mb.disconnected": "déconnectée",
  "crm.mb.none": "non connectée",
  "admin.tabUsers": "Utilisateurs",
  "admin.tabFleet": "Parc",
  "fleet.h": "Sidecar de sécurité sur tous les projets",
  "fleet.refresh": "Actualiser",
  "fleet.guarded": "protégés",
  "fleet.blindN": "non visibles",
  "fleet.unguardedN": "non protégés",
  "fleet.cycle": "cycle de règles",
  "fleet.blindWarn": "Aucune ligne de journal dans la fenêtre pour :",
  "fleet.project": "Projet",
  "fleet.state": "État",
  "fleet.sidecar": "Sidecar",
  "fleet.req": "Requêtes",
  "fleet.att": "Forme d'attaque",
  "fleet.vis": "Visiteurs",
  "fleet.cli": "Bots et outils",
  "fleet.vsUnknown": "non determinable",
  "fleet.vsAddr": "Adresses distinctes :",
  "fleet.vsUnjudged": "Adresses sans preuve cote client :",
  "fleet.vs.measured": "Chaque ligne de requete portait la preuve, cette repartition les couvre donc toutes.",
  "fleet.vs.partial": "Certaines lignes de requete ne portaient aucune preuve ; ces adresses ne sont comptees dans aucune des deux colonnes.",
  "fleet.vs.none": "Aucune ligne de requete ne portait la preuve, visiteurs et outils ne peuvent donc pas etre separes pour ce projet. C'est notre angle mort, pas un projet calme.",
  "fleet.alerts": "Alertes",
  "fleet.lastSeen": "Dernière ligne",
  "fleet.beat": "dernier battement",
  "fleet.s.live": "actif",
  "fleet.s.observed": "observé",
  "fleet.s.silent": "silencieux",
  "fleet.s.elsewhere": "ailleurs",
  "fleet.elsewhereN": "journal propre",
  "fleet.sc.active": "actif",
  "fleet.sc.stale": "obsolète",
  "fleet.sc.not_installed": "non installé",
  "fleet.sc.unverifiable": "non vérifiable ici",
  "fleet.loading": "Lecture du journal d'événements partagé…",
  "fleet.loadFail": "Impossible de lire l'état du parc.",
  "fleet.window": "Fenêtre :",
  "fleet.socH": "Ce qui est réellement appliqué",
  "fleet.socLede": "Tout ce qui précède relève de l'observation. Cette section indique si quelque chose serait réellement bloqué et si une attaque vous parviendrait.",
  "fleet.enforcingN": "projets qui appliquent des règles",
  "fleet.alertBlindN": "projets qui n'alertent personne",
  "fleet.blCycle": "Cycle du jeu de règles :",
  "fleet.blPatterns": "règles de blocage :",
  "fleet.blAge": "écrit :",
  "fleet.blUnread": "La liste de blocage publiée n'a pas pu être lue ici, son cycle et son nombre de règles sont donc inconnus. C'est notre angle mort, pas une affirmation sur perseus.",
  "fleet.blNever": "Aucune liste de blocage n'a jamais été publiée. Le cycle 0 signifie qu'aucune exécution nocturne ne s'est jamais terminée : chaque sidecar compare à une liste de règles vide et rien n'est bloqué sur ce parc.",
  "fleet.pubOff": "La consultation du journal de publication est désactivée sur cette machine (PERSEUS_LOKI_PUBLISH) ; nous n'avons donc pas demandé si le cerveau avait tourné.",
  "fleet.pubPending": "La consultation du journal de publication n'a pas encore terminé une requête ; savoir si le cerveau a tourné reste inconnu.",
  "fleet.pubNoAnswer": "Loki a été interrogé sur le journal de publication et n'a pas répondu ; savoir si le cerveau a tourné reste inconnu.",
  "fleet.pubNone": "Loki a répondu et ne contient aucune ligne de publication sur la fenêtre : le cerveau n'a pas publié une seule fois.",
  "fleet.pubRuns": "publications enregistrées sur la fenêtre",
  "fleet.pubFailed": "dont en échec",
  "fleet.colSoc": "SOC IA",
  "fleet.colTg": "Telegram",
  "fleet.soc.active": "actif",
  "fleet.soc.partial": "partiel",
  "fleet.soc.off": "inactif",
  "fleet.soc.unknown": "inconnu",
  "fleet.socNext": "Prochaine étape :",
  "fleet.colEnforce": "Application",
  "fleet.colRules": "Règles",
  "fleet.colAlerting": "Alertes",
  "fleet.colRefused": "Refusées (24 h)",
  "fleet.e.unknown": "inconnu",
  "fleet.e.none": "aucun jeu de règles",
  "fleet.e.armed": "jeu de règles chargé",
  "fleet.e.empty": "aucune règle",
  "fleet.e.active": "applique",
  "fleet.a.self": "alertes propres",
  "fleet.a.covered": "couvert",
  "fleet.a.unknown": "inconnu",
  "fleet.a.blind": "n'atteint personne",
  "fleet.a.selfWhy": "herkos.net exécute lui-même les règles de détection et les notifications.",
  "fleet.a.coveredWhy": "Ses lignes parviennent à herkos.net, qui leur applique la même détection et vous alerte.",
  "fleet.a.unknownWhy": "Ses lignes n'étaient pas dans le cache que lit cette page. La boucle d'alerte lit la même source mais l'attend : cette page ne peut donc pas se prononcer.",
  "fleet.a.blindWhy": "Rien ne transporte les lignes de ce projet vers herkos.net ; une attaque n'alerterait personne.",
  "fleet.unknown": "inconnu",
  "fleet.tarpitNote": "Le ralentissement (tarpit) n'écrit aucune ligne dans les journaux : cette page ne peut donc pas déterminer combien de fois une requête a été ralentie.",
  "side.pipeline": "Pipeline",
  "dr.tab": "Enregistrement d'affaire",
  "dr.termsH": "Conditions du programme",
  "dr.terms": "{days} jours de protection à partir de l'{clock} · décision sous {sla} jours ouvrés",
  "dr.clock.approval": "approbation",
  "dr.clock.submission": "soumission",
  "dr.scopeNote": "La protection est accordée par opportunité, pas par client : un autre projet chez le même client fait l'objet d'un enregistrement distinct. Si un autre partenaire a enregistré cette opportunité en premier, la remise, la protection et le support dédié lui reviennent — vous restez libre de proposer une offre à ce client aux conditions standard, et nous vous livrerons et vous tarifierons comme d'habitude.",
  "dr.company": "CLIENT FINAL",
  "dr.domain": "DOMAINE DU CLIENT",
  "dr.country": "PAYS",
  "dr.product": "GAMME",
  "dr.both": "Les deux",
  "dr.value": "MONTANT (EUR)",
  "dr.close": "CLÔTURE PRÉVUE",
  "dr.competitor": "FOURNISSEUR EN PLACE / CONCURRENCE",
  "dr.description": "DE QUOI S'AGIT-IL",
  "dr.descriptionPlaceholder": "le projet, la direction concernée et le budget — de quoi le distinguer de tout autre projet chez ce client",
  "dr.submit": "Enregistrer l'affaire",
  "dr.submitted": "Enregistrée sous {id}.",
  "dr.loadFail": "Impossible de charger les enregistrements.",
  "dr.saveFail": "Cela n'a pas été enregistré.",
  "dr.state.submitted": "Soumise",
  "dr.state.review": "En cours d'examen",
  "dr.state.returned": "Complément demandé",
  "dr.state.approved": "Approuvée",
  "dr.state.rejected": "Refusée",
  "dr.state.duplicate": "Déjà enregistrée",
  "dr.state.expired": "Expirée",
  "dr.state.won": "Gagnée",
  "dr.state.lost": "Perdue",
  "pipe.h1": "Pipeline",
  "pipe.lede": "Affaires partenaires et clients, sur les étapes de la carte du processus commercial. Faites glisser une carte vers une autre colonne pour la déplacer.",
  "pipe.company": "SOCIÉTÉ",
  "pipe.companyPlaceholder": "p. ex. Paratus",
  "pipe.add": "Ajouter une affaire",
  "pipe.gate": "Condition d'entrée",
  "pipe.exit": "Critère de sortie",
  "pipe.dragMe": "glissez-moi dans une autre colonne",
  "pipe.moveTo": "Déplacer vers",
  "pipe.moved": "{deal} est maintenant à l'étape {stage}.",
  "pipe.moveFail": "Déplacement refusé : la carte est revenue. {why}",
  "pipe.loadFail": "Impossible de charger le tableau.",
  "pipe.saveFail": "Cela n'a pas été enregistré.",
  "pipe.forbidden": "Le pipeline est réservé aux équipes S4biz et aux partenaires.",
  "pipe.mailH": "Boîtes lues dans ce tableau",
  "pipe.mailOff": "désactivé",
  "pipe.sweep": "Lire les messages",
  "pipe.swept": "{read} message(s) lus : {filed} classés, {unfiled} non placés.",
  "pipe.notes": "Notes et historique",
  "pipe.notePlaceholder": "ce qui s'est passé et la suite",
  "pipe.addNote": "Ajouter une note",
  "pipe.remove": "Retirer",
  "pipe.delete": "Supprimer cette affaire",
  "pipe.confirmDelete": "Supprimer {company} complètement ? C'est irréversible. Les messages classés dessus sont conservés, mais déclassés.",
  "pipe.deleted": "{company} a été supprimée. Les messages classés dessus sont revenus dans la file non classée.",
  "pipe.close": "Fermer",
  "pipe.mailOn": "Messages classés sur cette affaire",
  "pipe.noMail": "Rien ici pour l'instant.",
  "pipe.unfiledH": "Messages non placés",
  "pipe.unfiledNote": "L'appariement ne devine pas. Classez-les vous-même ou laissez-les.",
  "pipe.fileOn": "Classer sur une affaire",
  "side.admin": "Gestion",
  "side.password": "Mot de passe",
  "admin.h1": "Administration",
  "admin.lede": "Créez des utilisateurs, attribuez et réinitialisez les mots de passe, et voyez qui peut accéder à herkos.net. La connexion exige toujours le code à 6 chiffres envoyé par e-mail.",
  "admin.email": "ADRESSE E-MAIL",
  "admin.password": "MOT DE PASSE",
  "admin.pwPlaceholder": "laisser vide pour en générer un",
  "admin.pwHint": "Au moins {n} caractères, dont au moins un caractère spécial. Affiché une seule fois, jamais stocké en clair.",
  "admin.reset": "Réinitialiser le mot de passe",
  "admin.resetFor": "Nouveau mot de passe pour {email} : saisissez-le (ou laissez vide pour en générer un), puis Enregistrer.",
  "admin.note": "NOTE",
  "admin.notePlaceholder": "ex. partenaire, évaluation",
  "admin.issue": "Enregistrer",
  "admin.issuedH": "Mot de passe défini. Il n'est affiché que maintenant.",
  "admin.copy": "Copier",
  "admin.dismiss": "Terminé",
  "admin.issuedNote": "Transmettez-le par un canal de confiance. Il n'est pas envoyé par e-mail : le code à usage unique prouve déjà le contrôle de cette boîte, y envoyer aussi le mot de passe réunirait les deux facteurs au même endroit. S'il est perdu, définissez-en un nouveau.",
  "admin.usersH": "Qui peut accéder à la plateforme",
  "admin.search": "Filtrer par adresse",
  "admin.colEmail": "Adresse",
  "admin.colAccess": "Identifiant",
  "admin.colState": "État",
  "admin.colLast": "Dernière connexion",
  "admin.colRuns": "Évaluations",
  "admin.colActions": "Actions",
  "admin.tagAdmin": "administrateur",
  "admin.tagAssigned": "attribué",
  "admin.tagShared": "mot de passe partagé",
  "admin.tagNotAllowed": "hors liste d'accès",
  "admin.tagDisabled": "désactivé",
  "admin.tagMustChange": "à changer",
  "admin.tagActive": "actif",
  "admin.enable": "Activer",
  "admin.disable": "Désactiver",
  "admin.remove": "Retirer",
  "admin.confirmRemove": "Retirer le mot de passe attribué à {email} ? Si l'adresse reste sur la liste d'accès, le mot de passe partagé redevient valable.",
  "admin.removeNote": "Retirer un mot de passe attribué ne révoque pas l'accès à soi seul : une adresse encore sur la liste revient au mot de passe partagé. Désactivez le compte pour empêcher la connexion.",
  "admin.colMail": "Boîte mail",
  "admin.mailYes": "lue dans le Pipeline",
  "admin.mailNo": "non lue",
  "admin.mailUndecided": "non décidé",
  "admin.mailImpossible": "autre Workspace",
  "admin.mailImpossibleWhy": "Notre compte de service n'est délégué que dans notre propre Google Workspace. Une boîte chez une autre société ne peut pas être ouverte, qui que ce soit qui coche la case.",
  "admin.mailOn": "{email} : ses messages sont désormais lus dans le Pipeline.",
  "admin.mailOff": "{email} : ses messages ne sont plus lus.",
  "admin.colRole": "Rôle",
  "admin.apply": "Appliquer",
  "admin.roleSaved": "{email} est désormais {role}.",
  "admin.rolesShow": "Ce que permet chaque rôle",
  "admin.rolesHide": "Masquer les droits des rôles",
  "admin.colPerms": "Ce qu'il autorise",
  "admin.roleAdmin": "Administrateur de la plateforme",
  "admin.roleS4bizPower": "Utilisateur avancé S4biz",
  "admin.roleResellerAdmin": "Administrateur revendeur",
  "admin.roleCompanyAdmin": "Administrateur de société",
  "admin.rolePresales": "Ingénieur avant-vente",
  "admin.roleSalesRep": "Commercial",
  "admin.roleUser": "Utilisateur",
  "admin.roleNote": "Un rôle détermine ce qu'une personne peut faire, pas si elle peut se connecter. Il s'attribue à toute adresse de cette liste, y compris celles qui utilisent le mot de passe partagé et n'ont pas de compte ici. On ne peut attribuer qu'un rôle inférieur au sien : personne ne hisse quelqu'un à son propre niveau ou au-dessus.",
  "admin.sharedActive": "Un mot de passe d'accès partagé est toujours configuré. Toute personne sur la liste sans mot de passe attribué peut l'utiliser.",
  "admin.storeDown": "Le magasin d'identifiants ne peut pas être ouvert, les mots de passe attribués ne peuvent donc pas être vérifiés. Ceux qui en ont un sont refusés plutôt que renvoyés vers le mot de passe partagé.",
  "admin.none": "Aucun utilisateur pour l'instant.",
  "admin.loading": "Chargement…",
  "admin.forbidden": "Cette page est réservée aux administrateurs.",
  "admin.loadFail": "Impossible de charger la liste des utilisateurs.",
  "admin.saveFail": "Cela n'a pas fonctionné.",
  "pw.h1": "Changer votre mot de passe",
  "pw.h1Forced": "Définir votre propre mot de passe",
  "pw.lede": "Votre mot de passe est distinct du code à usage unique, toujours exigé à chaque connexion.",
  "pw.ledeForced": "Le mot de passe qui vous a été remis est temporaire. Choisissez le vôtre pour continuer.",
  "pw.current": "MOT DE PASSE ACTUEL",
  "pw.new": "NOUVEAU MOT DE PASSE",
  "pw.repeat": "RÉPÉTER LE NOUVEAU MOT DE PASSE",
  "pw.save": "Enregistrer",
  "pw.mismatch": "Les deux nouveaux mots de passe ne correspondent pas.",
  "pw.fail": "Le mot de passe n'a pas été changé.",
  "pw.hint": "Au moins {n} caractères, dont au moins un caractère spécial. Personne, pas même un administrateur, ne peut le relire ensuite.",
  "assess.refusedH": "Non évalué — il s'agit d'une zone partagée, pas d'une seule entreprise",
  "assess.zoneSurveyGo": "Analyser quand même toute la zone",
  "assess.docLangNote": "Les documents sont rédigés dans la langue sélectionnée ci-dessus. La langue de votre interface n'en fait pas partie : l'anglais est utilisé par défaut.",
  "login.h1a": "Ventes & pre-sales,",
  "login.h1b": "en autonomie.",
  "login.lede": "Un nom en entr\u00e9e, une analyse compl\u00e8te de la surface d'attaque en sortie. Le m\u00eame moteur que derri\u00e8re les bots Telegram \u2014 d\u00e9sormais sur le web, pour chaque commercial.",
  "login.prog1": "Connexion",
  "login.prog2": "V\u00e9rification",
  // ---- qui nous sommes / exp\u00e9rience (added 7 Aug 2026) -----------------------------------
  "guard.title": "Contenu protégé",
  "guard.body": "Le clic droit et les raccourcis d'affichage du code source sont désactivés sur ce site. La méthodologie d'évaluation, les textes et les visuels sont la propriété intellectuelle de S4Biz Group (Stars4business OÜ, S4biz UG, S4BIZ Lda, CyberGod LLC).",
  "nav.about": "Qui nous sommes",
  "nav.partners": "À qui cela s'adresse",
  "prt.situation": "Situation",
  "prt.complication": "Complication",
  "prt.answer": "Réponse",
  "tab.about": "\u00c0 propos",
  "exp.h1": "Qui nous sommes",
  "exp.sub": "Quatre immatriculations, deux continents, un interlocuteur responsable \u2014 et les r\u00e9alisations qui les attestent.",
  "exp.lead": "Les acheteurs ont raison de demander qui se trouve derri\u00e8re un produit de s\u00e9curit\u00e9 avant de le laisser approcher leur syst\u00e8me d'information. Voici donc la r\u00e9ponse compl\u00e8te\u00a0: les entit\u00e9s juridiques avec lesquelles vous contractez, leurs num\u00e9ros d'immatriculation et les missions r\u00e9ellement livr\u00e9es. Rien d'offshore, rien de vague.",
  "imp.ctl": "Entit\u00e9 contractante et responsable du traitement",
  "grp.h": "Le groupe",
  "grp.p": "Un seul architecte principal sur quatre juridictions \u2014 un c\u0153ur op\u00e9rationnel europ\u00e9en et une entit\u00e9 am\u00e9ricaine. Nous pouvons facturer depuis l'Estonie, l'Allemagne ou le Portugal, selon ce que pr\u00e9f\u00e8re votre service achats. Facturation en EUR et en USD.",
  "grp.note": "Les num\u00e9ros d'immatriculation sont publics et v\u00e9rifiables au registre du commerce de chaque juridiction. Les donn\u00e9es restent dans l'UE par conception.",
  "grp.jEe": "Estonie",
  "grp.jDe": "Allemagne",
  "grp.jPt": "Portugal",
  "grp.jUs": "Delaware, \u00c9tats-Unis",
  "grp.roleEe": "Si\u00e8ge UE \u00b7 conseil \u00b7 entit\u00e9 contractante",
  "grp.roleDe": "D\u00e9veloppement logiciel commercial",
  "grp.rolePt": "Op\u00e9rations Ib\u00e9rie",
  "grp.roleUs": "R\u00e9alisation cyber & cloud \u00b7 pr\u00e9sence aux \u00c9tats-Unis",
  "exp.who": "L'architecte responsable",
  "exp.role": "Fondateur & architecte principal",
  "exp.whoP": "Vingt-cinq ans dans trois domaines qui ne se rencontrent presque jamais chez une m\u00eame personne\u00a0: l'ing\u00e9nierie du renseignement offensif, le cloud \u00e0 tr\u00e8s grande \u00e9chelle et les r\u00e9seaux d'op\u00e9rateur. C'est cette intersection qui explique la teneur de l'analyse \u2014 elle est r\u00e9dig\u00e9e par quelqu'un qui a construit l'outillage de l'attaquant, le cloud sur lequel il s'ex\u00e9cute et le backbone qu'il traverse.",
  "exp.t1": "Renseignement & cyber",
  "exp.t2": "Cloud, plateforme & donn\u00e9es",
  "exp.t3": "Op\u00e9rateur & r\u00e9seau",
  "exp.work": "Livr\u00e9, en production",
  "exp.workP": "Des clients nomm\u00e9s, \u00e0 l'\u00e9chelle r\u00e9elle \u2014 op\u00e9rateurs, banques, automobile, d\u00e9fense, aviation, \u00e9nergie et assurance.",
  "exp.workNote": "Les chiffres sont ceux publi\u00e9s dans le dossier de comp\u00e9tences de l'architecte. D'autres missions incluent Orange, Sonangol, Cargill et un fabricant de semi-conducteurs.",
  "exp.sTelco": "T\u00e9l\u00e9communications",
  "exp.sAuto": "Automobile",
  "exp.sBank": "Banque",
  "exp.sCarrier": "Op\u00e9rateur Tier\u20111",
  "exp.sAvia": "Aviation",
  "exp.sDef": "D\u00e9fense",
  "exp.sEnergy": "\u00c9nergie",
  "exp.sIns": "Assurance",
  "exp.wTelefonica": "Programme de 200 M\u20ac \u00b7 plus de 400 applications vers AWS \u00b7 d'Oracle \u00e0 PostgreSQL",
  "exp.wDt": "Base de donn\u00e9es de 50 millions d'abonn\u00e9s \u00b7 26 d\u00e9ploiements Red Hat / OpenStack",
  "exp.wVw": "Appliance edge mondiale \u00b7 Kubernetes \u00b7 diagnostic SD-WAN",
  "exp.wBank": "Durcissement des terminaux sur 70 000 postes \u00b7 mise en conformit\u00e9 DORA",
  "exp.wCogent": "Des centaines de projets SD-WAN, MPLS, centre de donn\u00e9es et DDoS",
  "exp.wLuxair": "Deux centres de donn\u00e9es vers Azure \u00b7 migration mainframe et ERP",
  "exp.wElta": "De Cisco / VMware / NetApp vers Canonical OpenStack",
  "exp.wEon": "25 000 terminaux \u00b7 services d'annuaire \u00b7 s\u00e9curit\u00e9 des terminaux",
  "exp.wAon": "Migration RGPD post-Brexit vers un centre de donn\u00e9es de Francfort",
  "exp.build": "Et c'est construit, pas seulement sp\u00e9cifi\u00e9",
  "exp.buildP": "Les architectes capables de concevoir et de livrer sont rares. La preuve de concept est \u00e9crite par l'architecte lui-m\u00eame \u2014 huit langages en production depuis 2001, jusqu'au natif Android.",
  "exp.oss": "Open source\u00a0:",
  "exp.talk": "Parlez \u00e0 l'architecte, pas \u00e0 un commercial",
  "exp.talkP": "Si ce n'est pas utile, cela s'arr\u00eate au bout de vingt minutes. Nous vendons par l'interm\u00e9diaire de revendeurs et d'int\u00e9grateurs\u00a0: la premi\u00e8re conversation ne vous co\u00fbte rien.",

  "nav.why": "Pourquoi c'est décisif",
  "nav.live": "Voir en direct",
  "nav.machine": "La machine",
  "nav.deep": "En détail",
  "nav.secure": "Sécurité",
  "nav.demo": "Démo",
  "nav.more": "Plus",
  "nav.privacy": "Confidentialit\u00e9",
  "nav.contact": "Contact",
  "nav.open": "Ouvrir l'application",
  "nav.login": "Se connecter",
  "nav.home": "Accueil",
  "nav.back": "Retour à la page d'accueil",
  "tab.why": "Enjeux",
  "tab.live": "Live",
  "tab.machine": "Machine",
  "tab.deep": "Détails",
  "tab.secure": "Sûreté",
  "tab.open": "Ouvrir",
  "hero.kick": "S4Biz Group · Herkos + Perseus",
  "hero.h1a": "Le voir.",
  "hero.h1b": "Le corriger.",
  "hero.h1c": "Le protéger.",
  "hero.sub": "Nous sommes un outil d'évaluation de cybersécurité fondé sur l'IA : il regarde une organisation du point de vue d'un attaquant et en tire des preuves exploitables par l'entreprise, sur lesquelles même des dirigeants non techniques peuvent agir en quelques minutes, sans jamais accéder à leurs systèmes.",
  "hero.cta1": "Devenir partenaire",
  "hero.cta2": "Voir un rapport de démonstration complet",
  "creed.kick": "Le nom n'est pas un hasard",
  "creed.l1": "Cassandre avait prédit la chute de Troie — et personne ne l'a crue.",
  "creed.l2a": "Nous prédisons les ",
  "creed.l2b": "cyber-risques critiques",
  "creed.l2c": ", nous les arrêtons ",
  "creed.l2d": "avant qu'ils ne se matérialisent",
  "creed.l2e": ", et nous tenons tout ",
  "creed.l2f": "cheval de Troie",
  "creed.l2g": " à l'écart de votre système d'information.",
  "demo.warnH": "CECI EST UNE DÉMONSTRATION — TOUS LES RÉSULTATS SONT FICTIFS",
  "demo.warn1a": "Trojan Empire est une entreprise fictive.",
  "demo.warn1b": " Chaque hôte, certificat, CVE, acteur malveillant et montant en euros ci-dessous est ",
  "demo.warn1c": "inventé",
  "demo.warn1d": " afin de vous montrer la forme du livrable. Rien n'a été scanné. Aucune organisation réelle n'est décrite. Les adresses IP proviennent des plages de documentation de l'IETF (192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24), qui ne peuvent atteindre aucune machine réelle.",
  "demo.warn2": "Ce qui n'est pas fictif, c'est la mécanique\u00a0: ces fichiers sortent du même moteur et des mêmes générateurs de présentations qu'une mission facturée.",
  "demo.whatH": "Ce que fait réellement la plateforme",
  "demo.s1h": "Vous saisissez un nom d'entreprise",
  "demo.s1b": "C'est la totalité de la saisie. Aucune plage d'adresses IP, aucun ASN, aucun certificat à coller. Le moteur déduit le reste — y compris les filiales qui opèrent sous des noms totalement différents, là où se cache l'essentiel de l'exposition réelle.",
  "demo.s2h": "Il trouve ce qui est déjà public",
  "demo.s2b": "Entièrement passif. Il lit ce que les scanners d'envergure mondiale, les journaux de transparence des certificats et le DNS public publient déjà sur le parc. Aucun paquet n'est envoyé vers la cible\u00a0: aucune autorisation n'est nécessaire et aucune alarme ne se déclenche.",
  "demo.s3h": "Il prouve ce qui appartient à qui",
  "demo.s3b": "Le plus difficile n'est pas de trouver des hôtes, mais de savoir lesquels sont les leurs. Chaque actif est noté sur la base d'indices indépendants (structure de groupe publiée, certificats, propriétaire enregistré pour chaque IP) et les motifs sont consignés\u00a0: un hôte contesté peut ainsi être expliqué plutôt que débattu.",
  "demo.s4h": "Il rédige les documents du conseil",
  "demo.s4b": "Quatre présentations et un rapport animé\u00a0: ce qui est exposé, ce que cela coûterait en euros, qui viendrait plausiblement s'en prendre à vous et quel service comble chaque écart. Environ trois minutes, de bout en bout.",
  "demo.deckH": "Les livrables — à télécharger",
  "demo.deckLead": "Ce sont les fichiers réels, générés pour l'entreprise fictive Trojan Empire. Ouvrez-les\u00a0: c'est exactement ce qui arrive dans votre boîte de réception pour une cible réelle.",
  "demo.deckWait": "Préparation des livrables de démonstration…",
  "demo.deckErr": "Les livrables de démonstration sont en cours de préparation. Veuillez actualiser la page dans un instant.",
  "demo.d1": "Constats sur la surface d'attaque",
  "demo.d2": "Impact métier, chiffré en euros",
  "demo.d3": "Qui vous viserait, et pourquoi",
  "demo.d4": "Rapport de menace animé",
  "demo.techH": "Comment cela fonctionne, techniquement",
  "demo.accessH": "Lancer l'analyse sur votre propre parc",
  "demo.access1": "La démonstration ci-dessus est ouverte à tous. Les analyses réelles sont réservées aux partenaires agréés\u00a0: chacune consomme de la capacité de scan sous licence et produit un document portant sur une organisation réelle.",
  "demo.access2": "Si vous vendez de la cybersécurité et souhaitez un accès, écrivez-nous\u00a0:",
  "demo.access3": "Merci d'indiquer votre entreprise et votre fonction afin que l'accès puisse être confirmé.",
  "demo.haveAccess": "J'ai déjà un accès",
  "lede.edge": "Votre surface exposée sur Internet s'étend chaque trimestre - un hôte oublié, un portail fournisseur, un VPN que personne n'a jamais désactivé, un certificat qui nomme discrètement un système interne. Un attaquant énumère l'ensemble en quelques minutes, depuis des sources publiques, sans jamais vous toucher. La plupart des organisations ne se sont jamais regardées ainsi.",
  "q3.h": "Trois questions décident d'un budget de sécurité. Vous devriez pouvoir répondre aux trois dès aujourd'hui.",
  "clocks.lede": "Trois textes européens concernent désormais la plupart des organisations de taille intermédiaire\u00a0: NIS2, le Cyber Resilience Act et l'EU AI Act. Ces dates sont inscrites dans la loi, pas sur la diapositive d'un fournisseur - et les sanctions se mesurent au chiffre d'affaires mondial.",
  "touch.body": "Ce n'est ni un test d'intrusion ni un scan de vos systèmes. Aucun port n'est sondé, aucune connexion tentée, aucun agent installé, aucun identifiant requis. Seul est lu ce qui est déjà public - l'équivalent, sur Internet, de noter quelles portes sont visibles depuis la rue.",
  "touch.bold": "C'est précisément pour cela qu'il peut vous montrer ce qu'un attaquant voit déjà\u00a0: sans demande de changement, sans fenêtre de maintenance et sans un seul paquet envoyé vers votre infrastructure.",
  "earn.01h": "Devant le conseil",
  "earn.01b": "Présentez l'exposition et le montant en euros plutôt que des adjectifs.",
  "earn.02h": "Avant un audit",
  "earn.02b": "Applicabilité, obligations et échéances NIS2, CRA et EU AI Act sur une seule page.",
  "earn.03h": "Après une acquisition",
  "earn.03b": "Découvrez le parc dont vous venez d'hériter, cartographié de l'extérieur.",
  "earn.04h": "Risque fournisseurs",
  "earn.04b": "Évaluez un fournisseur de la même manière - sans accès, sans questionnaire, sans attente.",
  "earn.05h": "Trimestre après trimestre",
  "earn.05b": "Relancez l'analyse et voyez exactement ce qui a changé sur votre périmètre.",
  "earn.06h": "Votre premier regard",
  "earn.06b": "La plupart des organisations découvrent quelque chose de public dont elles ignoraient l'existence.",
  "demo.t1h": "L'attribution avant l'analyse.",
  "demo.t1b": " La propriété est notée sur une échelle de confiance de 0 à 100, construite à partir d'indices indépendants — la structure de groupe publiée par l'entreprise elle-même, les noms portés par les certificats, l'organisation enregistrée pour chaque IP, les identifiants de tenant chez les éditeurs, le DNS que l'entreprise contrôle. Deux indices faibles qui concordent l'emportent sur un indice fort isolé, et chaque score conserve les règles qui l'ont produit.",
  "demo.t2h": "La protection contre les colocataires.",
  "demo.t2b": " Un bloc d'adresses partagé n'est pas un client. Lorsque plusieurs entreprises se partagent une plage d'hébergeur, c'est la propriété enregistrée IP par IP qui tranche\u00a0: l'interface d'administration exposée d'un voisin n'apparaît jamais dans votre rapport.",
  "demo.t3h": "L'IA rédige la prose, jamais les faits.",
  "demo.t3b": " La criticité, les preuves et les identifiants CVE proviennent exclusivement des données de scan. Le modèle de langage reformule l'explication et la remédiation, et un second modèle, d'un autre éditeur, en contrôle le résultat de façon indépendante. Toute CVE citée par le modèle mais absente des preuves est supprimée avant la génération des présentations.",
  "demo.t4h": "Un rendu déterministe.",
  "demo.t4b": " Les présentations sont générées par du code, non par un modèle\u00a0: la même entrée produit toujours le même document — et la mise en page est vérifiée automatiquement contre les débordements avant toute livraison.",
  "demo.t5h": "Hébergé dans l'UE.",
  "demo.t5b": " L'application, les données et les journaux tournent à Francfort. Les analyses sont passives\u00a0: aucun paquet n'est envoyé vers la cible.",
  "faq.1q": "«\u00a0Est-ce légal\u00a0?\u00a0»",
  "faq.1a": "Oui. La plateforme s'appuie sur des sources publiques que n'importe quel chercheur pourrait consulter et n'interagit jamais avec vos systèmes. Rien n'est exploité, aucune connexion n'est établie.",
  "faq.2q": "«\u00a0Quelle est sa fiabilité\u00a0?\u00a0»",
  "faq.2a": "Chaque constat s'accompagne de la preuve qui le fonde. Lorsqu'une source est inaccessible, il indique «\u00a0inconnu\u00a0» plutôt que d'inventer une faiblesse - et il vous demande de confirmer tout ce qu'il n'a pas pu établir.",
  "faq.3q": "«\u00a0Que devons-nous fournir\u00a0?\u00a0»",
  "faq.3a": "Le nom de votre entreprise. Aucun accès, aucun questionnaire, aucun NDA pour commencer et rien à installer. Les montants en euros sont des fourchettes modélisées, dont les hypothèses sont affichées.",
  "login.h": "Connexion",
  "login.zero": "Accès zero trust pour les équipes commerciales en cybersécurité.",
  "login.email": "E-mail professionnel",
  "login.pw": "Mot de passe d'accès",
  "login.send": "Envoyez-moi un code",
  "login.code": "Code à 6 chiffres",
  "login.verify": "Vérifier",
  "login.sent": "Un code à 6 chiffres a été envoyé dans votre boîte de réception.",
  "login.portal": "Se connecter au portail",
  "login.pwPh": "Mot de passe d'accès partagé",
  "login.continue": "Continuer →",
  "login.codeH": "Saisissez votre code",
  "login.codeSub": "Nous avons envoyé un code à 6 chiffres à ",
  "login.back": "← Retour à la présentation",
  "login.iam": "Identité et accès",
  "login.step1": "Votre identité",
  "login.step1b": "votre e-mail agréé + le mot de passe d'accès partagé",
  "login.step2": "Code à usage unique",
  "login.step2b": "Un code à 6 chiffres arrive dans votre boîte de réception",
  "login.step3": "Vous êtes connecté",
  "login.step3b": "Votre espace personnel\u00a0: analyses, assistant, historique",
  "login.foot": "Zero trust · partenaires agréés uniquement",

  // ================================================================================================
  // L'ESPACE CLIENT (tout ce qui est derrière la connexion).
  // Rien de ce que le SERVEUR rédige n'apparaît ici : phases du moteur, noms de fichiers, questions
  // de clarification et messages d'erreur de l'API arrivent en tant que données et ne sont jamais
  // traduits — une entrée manquante afficherait une clé brute à la place d'une sortie serveur.
  // ================================================================================================

  // ---- barre latérale / barre d'onglets sur téléphone -------------------------------------------
  // COURT par contrat : les quatre premiers libellés occupent le rail étroit du bureau ET la barre
  // d'onglets du téléphone. Au-delà de ~11 caractères le libellé passe à la ligne et la barre double
  // de hauteur. « Analyse / Conformité / Assistant / Historique » reprend le vocabulaire du site.
  "side.assess": "Analyse",
  "side.compliance": "Conformité",
  "side.assistant": "Assistant",
  "side.history": "Historique",
  "side.logout": "Déconnexion",
  "side.signedIn": "connecté en tant que",
  // Les trois liens légaux portent en anglais le nom allemand des pages (§5 TMG / DSGVO). En
  // français on garde la dénomination usuelle du site vitrine (voir byEn plus bas) : le pied de
  // page et la barre latérale doivent nommer la même page de la même façon.
  "side.impressum": "Mentions légales",
  "side.privacy": "Protection des données",
  "side.contact": "Contact",

  // ---- Analyse (nouvelle analyse) ---------------------------------------------------------------
  "assess.h1": "Nouvelle analyse",
  "assess.sub": "Une seule saisie : un nom d'entreprise ou un domaine. Le moteur détermine toute la surface exposée, balaie Shodan et rédige les quatre présentations pour le conseil. Aucune adresse IP, aucun ASN, aucun certificat à saisir.",
  "assess.company": "Nom de l'entreprise",
  "assess.companyPh": "ex. Volkswagen AG",
  "assess.docLang": "Langue du document",
  "assess.go": "Analyser",
  "assess.running": "Analyse en cours…",
  "assess.phaseIdle": "Traitement en cours…",
  "assess.phaseStart": "Démarrage du moteur…",
  "assess.phaseRescope": "Redéfinition du périmètre avec vos réponses…",
  "assess.noteLong": "Traitement toujours en cours. Une exécution longue signifie généralement que la reconnaissance Shodan a trouvé un parc étendu, ou qu'un modèle d'IA est lent et que nous basculons vers le suivant — le journal ci-dessus indique lequel.",
  "assess.noteShort": "En général 3 à 7 minutes : la reconnaissance Shodan est la partie longue (2 à 3 min sur un périmètre normal, bornée par un budget de temps sur un grand), puis l'IA rédige le texte (~1 min).",
  "assess.noteKeepOpen": "Vous pouvez quitter cet onglet ou l'actualiser : l'exécution se poursuit sur le serveur et cette page se reconnecte à votre retour.",
  "assess.logStarting": "Démarrage…",
  "assess.statusWorking": "Traitement en cours. Deux minutes sont la norme ; un grand périmètre prend plus de temps et reste borné par le budget de temps de la reconnaissance.",
  "assess.done": "Terminé. Vos rapports sont prêts.",
  "assess.download": "Télécharger",
  // Bannières de connexion en flux. assess.dropped est aussi comparée dans es.onopen pour effacer
  // la bannière : elle doit rester UNE seule clé (ne pas la scinder).
  "assess.reconnected": "Reconnecté à une analyse déjà en cours sur le serveur.",
  "assess.dropped": "Connexion interrompue — reconnexion… (l'analyse se poursuit sur le serveur)",
  // ---- Arr\u00eat d'une analyse (11 nov. 2026). Voir en.js pour l'incident.
  "assess.cancel": "Arr\u00eater",
  "assess.cancelling": "Arr\u00eat en cours\u2026",
  "assess.cancelConfirm": "Arr\u00eater cette analyse ? Le moteur est arr\u00eat\u00e9 et aucun document n'est produit.",
  "assess.cancelled": "Analyse arr\u00eat\u00e9e. Plus rien ne tourne sur le serveur.",
  "assess.cancelOrphan": "Rien ne tournait derri\u00e8re cette page : l'analyse \u00e9tait d\u00e9j\u00e0 termin\u00e9e sur le serveur.",
  "assess.timedOut": "Analyse arr\u00eat\u00e9e : elle a d\u00e9pass\u00e9 sa limite de temps. Les derni\u00e8res lignes du journal indiquent la phase en cours.",
  "assess.interrupted": "Cette analyse a \u00e9t\u00e9 termin\u00e9e par un red\u00e9marrage du service. Rien ne tournait derri\u00e8re cette page \u2014 relancez-la.",
  // Repli utilisé uniquement lorsque le serveur n'envoie aucun message.
  "assess.errFailed": "L'analyse a échoué.",
  "assess.errStart": "Impossible de démarrer l'analyse.",
  "assess.errRefine": "Impossible d'affiner l'analyse.",
  // panneau de clarification / affinage après l'exécution
  "assess.refineH": "Affiner cette analyse",
  "assess.refineSub": "Les présentations ci-dessus sont prêtes. Pour préciser le périmètre, répondez ci-dessous à ce qui vous concerne : confirmez ce qui vous appartient, ajoutez les plages d'adresses IP ou les systèmes que la reconnaissance automatique n'a pas pu voir, ou signalez ce qui n'est pas à vous. Je redéfinirai le périmètre et régénérerai les quatre présentations ainsi que le rapport animé.",
  "assess.yes": "Oui",
  "assess.refineGo": "Affiner et régénérer",
  "assess.refineBusy": "Affinage en cours…",
  "assess.refineHint": "Répondez à au moins une question pour affiner.",

  // ---- Conformité (NIS2 / CRA / EU AI Act) ------------------------------------------------------
  "comp.h1": "Évaluation de conformité",
  // Quatre fragments de liaison autour des trois titres réglementaires en gras, jamais traduits.
  // L'assemblage est : a + NIS2 + b + Cyber Resilience Act + c + EU AI Act + d. Les prépositions
  // françaises (« à », « au », « à l' ») portent donc sur le fragment qui PRÉCÈDE chaque nom, et
  // comp.sub.c se termine par une élision — pas d'espace finale après « l' ».
  "comp.jurisdiction": "Juridiction",
  "comp.regimesGraded": "régimes évalués",
  "comp.decks": "decks",
  "comp.sub1": "Une seule entrée : un nom d'entreprise. Le moteur évalue l'exposition à ",
  "comp.and": " et ",
  "comp.sub2": " — applicabilité, obligations, écarts, échéances et exposition aux sanctions — et produit un deck par régime, un deck de feuille de route et un rapport animé. Il déduit le périmètre du nom ; vous le confirmez ensuite.",
  "comp.company": "Nom de l'entreprise",
  "comp.companyPh": "ex. Siemens Healthineers AG",
  "comp.docLang": "Langue du document",
  "comp.go": "Évaluer la conformité",
  "comp.running": "Évaluation en cours…",
  "comp.phaseIdle": "Traitement en cours…",
  "comp.phaseStart": "Démarrage du moteur…",
  "comp.phaseRescope": "Redéfinition du périmètre avec vos réponses…",
  "comp.note": "En général une minute environ. Vous pouvez quitter cet onglet ou l'actualiser : l'exécution se poursuit sur le serveur et cette page se reconnecte.",
  "comp.logStarting": "Démarrage…",
  "comp.done": "Terminé. Vos présentations NIS2, CRA, AI Act et feuille de route sont prêtes.",
  "comp.download": "Télécharger",
  "comp.openReport": "Ouvrir le rapport",
  "comp.reconnected": "Reconnecté à une évaluation de conformité déjà en cours.",
  "comp.dropped": "Connexion interrompue — reconnexion… (l'évaluation se poursuit sur le serveur)",
  "comp.errFailed": "L'évaluation a échoué.",
  "comp.errStart": "Impossible de démarrer l'évaluation.",
  "comp.errRefine": "Impossible d'affiner l'évaluation.",
  "comp.confirmH": "Confirmez le périmètre",
  "comp.confirmSub": "Les présentations ci-dessus reposent sur des hypothèses déduites du nom de l'entreprise. La conformité dépend de faits que je ne peux que supposer : confirmez ceux ci-dessous et je redéfinirai le périmètre et régénérerai les documents.",
  "comp.yes": "Oui",
  "comp.refineGo": "Affiner et régénérer",
  "comp.refineBusy": "Affinage en cours…",
  "comp.refineHint": "Répondez à au moins une question pour affiner.",

  // ---- Assistant (Cassandra) ---------------------------------------------------------------------
  "assist.h1": "Assistant",
  "assist.sub": "Cassandra - recherche, qualification MEDDPICC et rédaction de messages de prospection pour vos comptes.",
  "assist.greeting": "Bonjour, je suis Cassandra - votre copilote avant-vente. Demandez-moi une recherche sur une entreprise, une analyse MEDDPICC ou un texte de prospection.",
  "assist.ph": "Posez votre question à Cassandra…",
  "assist.send": "Envoyer",
  "assist.errServer": "Une erreur est survenue. Réessayez.",
  "assist.errNet": "Impossible de joindre le serveur. Réessayez.",

  // ---- Historique --------------------------------------------------------------------------------
  "hist.h1": "Historique",
  "hist.sub": "Toutes les analyses que vous avez lancées, avec les présentations prêtes à être retéléchargées.",
  "hist.loading": "Chargement…",
  "hist.err": "Impossible de charger l'historique.",
  // « Nouvelle analyse » doit reprendre mot pour mot assess.h1 : c'est le nom de l'écran visé.
  "hist.empty": "Aucune analyse pour l'instant. Lancez-en une depuis « Nouvelle analyse ».",

  // ---- White Label (Proteus) ----
  "side.brand": "White Label",
  "wl.h1": "White Label",
  "wl.lede": "Importez votre propre modèle PowerPoint : chaque présentation et rapport généré ensuite reprendra vos couleurs, vos polices et votre logo.",
  "wl.template": "Votre modèle PowerPoint",
  "wl.uploadHint": ".pptx ou .potx. Nous y lisons les couleurs, les polices et le logo, et ne conservons pas le fichier.",
  "wl.logo": "Logo (facultatif)",
  "wl.logoHint": "PNG, JPEG, GIF ou WebP, jusqu’à {n} Ko. Laissez vide pour utiliser le logo trouvé dans le modèle.",
  "wl.name": "Nom sur les documents",
  "wl.namePlaceholder": "Acme Security GmbH",
  "wl.save": "Appliquer l’identité",
  "wl.saving": "Lecture du modèle…",
  "wl.remove": "Retirer l’identité",
  "wl.confirmRemove": "Retirer votre identité ? Les prochains documents utiliseront le design de herkos.net.",
  "wl.none": "Aucune identité pour l’instant. Vos documents utilisent le design de herkos.net.",
  "wl.active": "active",
  "wl.palette": "Couleurs lues dans votre modèle",
  "wl.stopLight": "Accent clair",
  "wl.stopMid": "Intermédiaire",
  "wl.stopDark": "Fond sombre",
  "wl.tune": "Corrigez ces valeurs si nous les avons mal lues",
  "wl.tuneHint": "Hexad\u00e9cimal \u00e0 six chiffres. Ce que vous saisissez l'emporte sur notre lecture, et l'aper\u00e7u ci-dessous est une vraie couverture construite avec.",
  "wl.previewH": "Votre couverture, telle qu'elle sera construite",
  "wl.previewHint": "C'est la diapositive que le g\u00e9n\u00e9rateur produit r\u00e9ellement avec ces r\u00e9glages, pas une maquette.",
  "wl.refresh": "Actualiser l'aper\u00e7u",
  "wl.fontsKept": "Votre fichier ne contient aucune police de marque, les rapports conservent donc les leurs.",
  "wl.fonts": "Polices",
  "wl.decided": "Comment cela a été décidé",
  "wl.colModel": "Modèle IA",
  "wl.colVote": "Choix",
  "wl.voteNone": "pas de réponse",
  "wl.warnings": "À savoir",
  "wl.severityNote": "Critique, élevé et moyen gardent le rouge, l’orange et l’ambre. Ces couleurs portent un sens pour le lecteur et ne sont jamais modifiées.",
  "wl.poweredNote": "Chaque couverture porte une petite ligne « Powered by herkos.net ».",
  "wl.panelOff": "Ignorer le panel IA et lire le modèle de façon déterministe (plus rapide)",
  "wl.netFail": "La requête n’a jamais atteint le serveur.",
  "wl.starting": "démarrage…",
  "wl.saveFail": "Impossible d’appliquer ce modèle.",
  "wl.loadFail": "Impossible de charger votre identité.",
  "wl.chip": "Les documents porteront votre identité {name}.",
  "wl.chipNone": "Les documents utilisent le design de herkos.net.",
  "wl.chipEdit": "White Label",
  // ---- the sales campaign (pages/Campaign.jsx)
  "side.campaign": "Campagne",
  "camp.h1": "Campagne commerciale",
  "camp.lede": "La machine trouve les entreprises qui conviennent, vérifie qui décide et écrit. Vous la lancez, validez les premiers textes, cliquez sur Envoyer dans LinkedIn et répondez aux personnes.",
  "camp.loadFail": "La campagne n'a pas pu être chargée.",
  "camp.saveFail": "Cela n'a pas été enregistré.",
  "camp.searchOff": "La recherche web est arrêtée :",
  "camp.fault": "Dernière erreur :",
  "camp.tab.today": "Aujourd'hui",
  "camp.tab.camps": "Campagnes",
  "camp.tab.companies": "Entreprises",
  "camp.tab.people": "Personnes",
  "camp.tab.texts": "E-mails",
  "camp.tab.desk": "LinkedIn",
  "camp.tab.replies": "Réponses",
  "camp.tab.rules": "Règles",
  "camp.first": "Avant le premier e-mail",
  "camp.s0": "Autoriser la lecture de votre boîte sur la page Gestion, pour qu'un non soit entendu",
  "camp.s1": "Charger vos contacts LinkedIn",
  "camp.s2": "Autoriser l'envoi depuis votre boîte",
  "camp.s3": "Saisir l'adresse postale placée sous chaque e-mail",
  "camp.s4": "Créer une campagne",
  "camp.s5": "La lancer",
  "camp.nCompanies": "entreprises",
  "camp.nGood": "conviennent",
  "camp.nPeople": "personnes vérifiées",
  "camp.nMails": "e-mails envoyés",
  "camp.nLinkedin": "messages LinkedIn",
  "camp.nBack": "revenus",
  "camp.nAnswers": "réponses",
  "camp.nYes": "intéressés",
  "camp.nNo": "ont dit non",
  "camp.nMeetings": "rendez-vous",
  "camp.waits": "Vous attend",
  "camp.wTexts": "{n} e-mails à lire et à valider",
  "camp.wDesk": "{n} messages LinkedIn, un clic chacun",
  "camp.call": "Appeler :",
  "camp.done": "Terminé",
  "camp.nothing": "Rien n'attend pour le moment.",
  "camp.diary": "Ce que la machine a fait",
  "camp.alive": "La machine est active.",
  "camp.asleep": "La machine ne répond plus depuis 20 minutes.",
  "camp.cost": "Aujourd'hui ${day} pour {n} recherches, ${all} au total.",
  "camp.st.draft": "pas lancée",
  "camp.st.running": "en cours",
  "camp.st.paused": "en pause",
  "camp.st.ended": "terminée",
  "camp.start": "Lancer",
  "camp.pause": "Pause",
  "camp.end": "Terminer",
  "camp.endAsk": "Terminer cette campagne ? Tous les e-mails en attente sont retirés de la file.",
  "camp.started": "Lancée. Aucun e-mail ne part avant votre validation.",
  "camp.from": "De",
  "camp.approved": "{n} des {of} premiers textes lus par une personne",
  "camp.addList": "Ajouter des entreprises à la main",
  "camp.addHint": "Une entreprise par ligne : nom ; site ; pays",
  "camp.add": "Ajouter",
  "camp.made": "La campagne est créée. Lancez-la quand vous êtes prêt.",
  "camp.new": "Nouvelle campagne",
  "camp.name": "NOM",
  "camp.nameHint": "Partenaires au Royaume-Uni",
  "camp.countries": "Pays",
  "camp.addCountry": "Choisir un pays",
  "camp.types": "QUELLES ENTREPRISES (aucun choix = toutes)",
  "camp.sources": "OÙ CHERCHER",
  "camp.src.contacts": "Mes contacts LinkedIn",
  "camp.src.web": "Recherche web",
  "camp.src.networks": "Liste des réseaux (bgp.tools)",
  "camp.max": "AU PLUS CE NOMBRE D'ENTREPRISES",
  "camp.newNote": "Les e-mails partent de votre propre boîte. Rien n'est envoyé avant que vous lanciez la campagne et validiez les premiers textes.",
  "camp.create": "Créer la campagne",
  "camp.d.open": "e-mail tout de suite",
  "camp.d.company": "d'abord l'adresse générale",
  "camp.d.ask": "d'abord une question",
  "camp.d.yes": "seulement après un oui",
  "camp.all": "Toutes",
  "camp.s.found": "trouvée",
  "camp.s.good": "convient",
  "camp.s.people": "personnes vérifiées",
  "camp.s.text": "textes écrits",
  "camp.s.contacted": "contactée",
  "camp.s.talks": "en discussion",
  "camp.s.meeting": "rendez-vous pris",
  "camp.s.notforus": "pas pour nous",
  "camp.s.nobody": "personne trouvée",
  "camp.s.silent": "sans réponse",
  "camp.s.later": "plus tard",
  "camp.s.stop": "plus jamais",
  "camp.sourceIs": "Trouvée par :",
  "camp.aGood": "Elle convient, continuer",
  "camp.aAgain": "Vérifier à nouveau",
  "camp.aNot": "Pas pour nous",
  "camp.aMeet": "Rendez-vous pris",
  "camp.aStop": "Plus jamais",
  "camp.stopAsk": "Ne plus jamais écrire à {c} ?",
  "camp.noCompanies": "Pas encore d'entreprise. Elles arrivent quand une campagne tourne.",
  "camp.contacts": "Mes contacts LinkedIn",
  "camp.contactsHow": "LinkedIn : Préférences, Confidentialité des données, Obtenir une copie de vos données, Relations. Envoyez le ZIP ou Connections.csv. Les adresses e-mail de vos contacts ne sont pas gardées, et seuls vous et la machine utilisez la liste.",
  "camp.contactsUp": "Envoyer les contacts",
  "camp.contactsOk": "{n} contacts chargés.",
  "camp.contactsDel": "Supprimer ma liste",
  "camp.contactsAsk": "Supprimer votre liste de ce serveur ?",
  "camp.loading": "chargement",
  "camp.p.OWNER": "dirigeant",
  "camp.p.SALES": "ventes",
  "camp.p.PARTNER": "partenaires, produit",
  "camp.p.FRIEND": "vous la connaissez",
  "camp.proof": "Preuve :",
  "camp.noPeople": "Personne pour le moment.",
  "camp.m.draft": "à valider",
  "camp.m.approved": "en attente d'envoi",
  "camp.m.sent": "envoyés",
  "camp.m.back": "revenus",
  "camp.m.unknown": "envoi incertain",
  "camp.m.refused": "refusés par Google",
  "camp.m.cancelled": "non envoyés",
  "camp.textsNote": "Lisez les {n} premiers e-mails. Ensuite, la machine envoie seule les textes qui passent son contrôle.",
  "camp.many": "Valider les {n}",
  "camp.manyAsk": "Les avez-vous lus ? {n} e-mails et leurs relances partiront l'un après l'autre.",
  "camp.manyOk": "Validés.",
  "camp.noTexts": "Aucun e-mail ici.",
  "camp.subject": "Objet",
  "camp.text": "Texte",
  "camp.followups": "{n} relances, seulement sans réponse",
  "camp.approve": "Valider",
  "camp.approvedOk": "Validé. Il part au prochain moment libre.",
  "camp.edit": "Modifier",
  "camp.undo": "Laisser tel quel",
  "camp.drop": "Ne pas écrire",
  "camp.deskH": "LinkedIn aujourd'hui : {n} sur {of}",
  "camp.deskNote": "Le bouton copie le texte et ouvre le profil. Vous le collez et cliquez vous-même sur Envoyer. LinkedIn ferme les comptes utilisés par un programme.",
  "camp.friend": "vous vous connaissez",
  "camp.open": "Copier le texte et ouvrir le profil",
  "camp.copied": "Copié, collez-le là-bas",
  "camp.iSent": "Je l'ai envoyé",
  "camp.skip": "Passer",
  "camp.repliesNote": "Une réponse arrête tous les autres e-mails à cette entreprise. Vous répondez depuis votre boîte.",
  "camp.draft": "Brouillon de réponse",
  "camp.answer": "Répondre dans Gmail",
  "camp.later": "Pas maintenant, dans 3 mois",
  "camp.isNo": "C'est un non",
  "camp.noReplies": "Pas encore de réponse.",
  "camp.k.yes": "intéressé",
  "camp.k.question": "question",
  "camp.k.wrong": "mauvaise personne",
  "camp.k.notnow": "pas maintenant",
  "camp.k.no": "non",
  "camp.k.never": "jamais, toute l'entreprise",
  "camp.k.angry": "plainte",
  "camp.k.ooo": "absent",
  "camp.box": "Ma boîte",
  "camp.boxNote": "Les e-mails de vos campagnes partent de {me}. Vous seul pouvez l'activer. Un administrateur doit autoriser la lecture des réponses sur la page Gestion, sinon personne n'entendrait un non.",
  "camp.on": "active",
  "camp.off": "inactive",
  "camp.paused": "arrêtée",
  "camp.resume": "Je l'ai lu, rouvrir",
  "camp.myName": "PRÉNOM ET NOM, TELS QU'ILS FIGURENT SOUS VOS E-MAILS",
  "camp.boxOn": "Oui, envoyer depuis ma boîte",
  "camp.boxOff": "Désactiver",
  "camp.health": "jusqu'à {today} nouvelles personnes par jour, 7 derniers jours : {sent} envoyés, {back} revenus",
  "camp.limits": "Limites",
  "camp.address": "ADRESSE POSTALE SOUS CHAQUE E-MAIL",
  "camp.addressHint": "Entreprise, rue, code postal, ville, pays",
  "camp.save": "Enregistrer",
  "camp.saved": "Enregistré.",
  "camp.l.day_usd": "DOLLARS PAR JOUR POUR L'IA",
  "camp.l.day_searches": "RECHERCHES PAR JOUR",
  "camp.l.demo_places": "DÉMOS PAR SEMAINE",
  "camp.l.linkedin_day": "LINKEDIN PAR JOUR",
  "camp.stopAll": "Tout arrêter maintenant",
  "camp.goAll": "Relancer",
  "camp.try": "Tester la recherche web (1 centime)",
  "camp.tryOk": "La recherche web fonctionne.",
  "camp.tryBad": "La recherche web ne fonctionne pas :",
  "camp.never": "Ne jamais écrire à",
  "camp.neverNote": "{n} sur la liste, enregistrés sans nom. {y} personnes ont demandé des informations sur notre page :",
  "camp.neverHint": "nom@entreprise.fr ou entreprise.fr",
  "camp.countriesNote": "Un pays que personne n'a vérifié est fermé : nous n'y écrivons qu'après un oui. Modifiez une ligne quand l'avocat a répondu.",
  "camp.way": "Voie",
  "camp.whoChecked": "Qui a vérifié, et quand",
  // ---- end of the sales campaign
  // ---- the deep pass (components/DeepPanel.jsx)
  "deep.h": "Recherche approfondie",
  "deep.doneH": "La version 2 est prête",
  "deep.sub": "Le premier résultat est ci-dessus. Nous continuons avec plus de temps : le web, tous les certificats, davantage de serveurs. Cela prend 30 à 60 minutes. Vous pouvez fermer la page, un e-mail vous préviendra.",
  "deep.waiting": "En file d'attente, {n} avant",
  "deep.s.read": "Lire le premier résultat",
  "deep.s.web": "Chercher sur le web",
  "deep.s.prove": "Vérifier chaque fait à la source",
  "deep.s.judge": "Le juge lit les cas douteux",
  "deep.s.scan": "Chercher à nouveau tous les serveurs, avec du temps",
  "deep.s.deliver": "Comparer et écrire la version 2",
  "deep.stop": "Arrêter",
  "deep.start": "Lancer",
  "deep.again": "Relancer",
  "deep.none": "Cette analyse n'a que le premier résultat. La recherche approfondie continue pendant 30 à 60 minutes.",
  "deep.failed": "Elle n'a pas abouti. Le premier résultat reste valable.",
  "deep.stopped": "Arrêtée. Le premier résultat reste tel quel.",
  "deep.fail": "Cela n'a pas fonctionné.",
  "deep.sum": "Nouveaux constats : {n}. Serveurs vus : {a} avant, {b} maintenant.",
  "deep.partial": "L'entreprise est très grande, le temps s'est écoulé avant la fin de la liste.",
  "deep.facts": "Ce que dit le web ({n})",
  "deep.source": "source",
  "deep.taken": "Rachetées (facultatif)",
  "deep.takenPh": "société achetée : anciennebanque.fr",
  // ---- end of the deep pass
};

export const byEn = {
  "PERSEUS":
    "PERSEUS",
  "AI guard for the sites":
    "gardien IA des sites",
  "12 - Perseus guards the sites themselves: it spots scanners and attackers and blocks them in milliseconds, under rules the four-model panel has vetted.":
    "12 - Perseus protège les sites eux-mêmes : il repère scanners et attaquants et les bloque en quelques millisecondes, selon des règles validées par le panel des quatre modèles.",
  "Perseus: the AI guard in front of the apps":
    "Perseus : le gardien IA devant les applications",
  "Herkos shows what an attacker sees. <b>Perseus</b> stops the attacker. It sits in front of websites and apps, recognises scanners and attack patterns, and blocks them in milliseconds, with no firewall change. New rules are proposed by the AI panel and only go live when plain code agrees.":
    "Herkos montre ce que voit un attaquant. <b>Perseus</b> arrête l'attaquant. Il se place devant les sites et applications, reconnaît les scanners et les schémas d'attaque et les bloque en quelques millisecondes, sans modifier le pare-feu. Les nouvelles règles sont proposées par le panel d'IA et ne s'activent que si le code donne son accord.",
  "Enforcement inside our own container at the HTTP layer; iptables and the host firewall are never touched":
    "Application dans notre propre conteneur, au niveau HTTP ; iptables et le pare-feu de l'hôte ne sont jamais touchés",
  "A new rule watches first and is promoted only after a quorum of models from different vendors and zero hits on clean traffic":
    "Une nouvelle règle observe d'abord et n'est promue qu'après un quorum de modèles d'éditeurs différents et zéro correspondance sur du trafic sain",
  "A rule that starts refusing legitimate-looking traffic demotes itself":
    "Une règle qui commence à refuser du trafic d'apparence légitime se rétrograde d'elle-même",
  " blocks accidental commits.":
    " empêche les commits accidentels.",
  " internet footprint itself, then hunts every exposure, prices it, and writes the decks.":
    " la surface exposée de la cible, puis traque chaque exposition, la chiffre et rédige les présentations.",
  "+ a one-time code emailed to that inbox":
    "+ un code à usage unique envoyé à cette boîte",
  ". Guessing the first two isn't enough.":
    ". Deviner les deux premiers ne suffit pas.",
  "1 - One input: a company name. From Telegram, or from the herkos.net web app.":
    "1 - Une seule saisie\u00a0: un nom d'entreprise. Depuis Telegram ou depuis l'application web herkos.net.",
  "10 - patchwatch backs up to Spaces, then patches the server itself every 3 days.":
    "10 - patchwatch sauvegarde vers Spaces, puis met à jour le serveur lui-même tous les 3 jours.",
  "11 - One command builds, scans and ships it - and proves the container really holds the new code.":
    "11 - Une seule commande compile, analyse et déploie - et prouve que le conteneur contient réellement le nouveau code.",
  "11 live security rules: brute force, spraying, scanners, IDOR probes, exfil bursts":
    "11 règles de sécurité en direct\u00a0: force brute, password spraying, scanners, sondes IDOR, pics d'exfiltration",
  "2 - Zero-trust: approved email + password + a one-time code emailed to that inbox.":
    "2 - Zero trust\u00a0: e-mail agréé + mot de passe + un code à usage unique envoyé à cette boîte.",
  "2 CRIT / 4 HIGH / evidence + fixes":
    "2 CRIT / 4 ÉLEVÉ / preuves + correctifs",
  "2FA code / HTTPS":
    "Code 2FA / HTTPS",
  "2nd model checks it":
    "un 2e modèle le vérifie",
  "3 - The engine auto-resolves the company's entire footprint. You type no IPs.":
    "3 - Le moteur détermine seul toute la surface exposée de l'entreprise. Vous ne saisissez aucune adresse IP.",
  "30+ super-filters; edge appliances (firewalls, VPN concentrators) = CRITICAL":
    "Plus de 30 super-filtres\u00a0; équipements de périmètre (pare-feu, concentrateurs VPN) = CRITIQUE",
  "4 - It sweeps Shodan for every exposed door - and pivots on their own private CA.":
    "4 - Il balaie Shodan à la recherche de chaque porte exposée - et pivote sur leur propre autorité de certification privée.",
  "4 decks":
    "4 présentations",
  "4 decks + live report":
    "4 présentations + rapport animé",
  "4 models, 4 vendors":
    "4 modèles, 4 éditeurs",
  "5 - A multi-vendor AI chain writes the prose; templates lock the numbers into the decks.":
    "5 - Une chaîne d'IA multi-éditeurs rédige le texte\u00a0; les gabarits verrouillent les chiffres dans les présentations.",
  "6 - A SECOND AI, from a different vendor, audits the findings for false positives before you ever see them.":
    "6 - Une SECONDE IA, issue d'un autre éditeur, audite les constats à la recherche de faux positifs avant que vous ne les voyiez.",
  "7 - Decks land first - then it asks what it could not resolve. You answer, it re-scopes and rebuilds.":
    "7 - Les présentations arrivent d'abord - puis il vous demande ce qu'il n'a pas pu établir. Vous répondez, il redéfinit le périmètre et régénère tout.",
  "8 - Compliance: NIS2, the Cyber Resilience Act and the EU AI Act - from the same one input.":
    "8 - Conformité\u00a0: NIS2, le Cyber Resilience Act et l'EU AI Act - à partir de la même unique saisie.",
  "9 - Every login, assessment, audit and patch is logged live to Grafana.":
    "9 - Chaque connexion, analyse, audit et mise à jour est journalisé en direct dans Grafana.",
  "<code>audit_fp.py</code> picks an auditor that differs from the deck author - it refuses to self-audit":
    "<code>audit_fp.py</code> choisit un auditeur différent de l'auteur des présentations - il refuse de s'auditer lui-même",
  "<code>patchwatch/</code> systemd timer; backup-first (abort if the backup fails)":
    "Minuteur systemd <code>patchwatch/</code>\u00a0; sauvegarde d'abord (abandon si la sauvegarde échoue)",
  "<code>pptxgenjs</code> templates lock layout; numbers stay deterministic":
    "Les gabarits <code>pptxgenjs</code> verrouillent la mise en page\u00a0; les chiffres restent déterministes",
  "<code>python ship.py</code>: test to commit to push to deploy to VERIFY":
    "<code>python ship.py</code>\u00a0: test puis commit puis push puis déploiement puis VÉRIFICATION",
  "<code>python-telegram-bot</code>, one per bot, in Docker":
    "<code>python-telegram-bot</code>, un par bot, dans Docker",
  "A chain of AI models writes the words; fixed templates guarantee the structure and the maths. You get <b>Findings / C-BIQ (EUR) / GEOPOL / DELTAS</b> plus a <b>live animated report</b> you present on screen.":
    "Une chaîne de modèles d'IA rédige le texte\u00a0; des gabarits figés garantissent la structure et les calculs. Vous obtenez <b>Findings / C-BIQ (EUR) / GEOPOL / DELTAS</b> ainsi qu'un <b>rapport animé en direct</b> que vous présentez à l'écran.",
  "A findings spreadsheet with no price attached to anything":
    "Un tableur de constats où rien n'est chiffré",
  "A number the board can actually make a decision on":
    "Un chiffre sur lequel le conseil peut réellement décider",
  "A rate limit, an outage or a blind spot is provider-wide. A chain of four models from one vendor is one model wearing four hats. Ours are deepseek, Meta, Google and Moonshot — when one refuses, the next answers.":
    "Une limite de débit, une panne ou un angle mort concernent l'éditeur tout entier. Une chaîne de quatre modèles issus d'un seul éditeur, c'est un seul modèle avec quatre casquettes. Les nôtres viennent de deepseek, Meta, Google et Moonshot — quand l'un refuse, le suivant répond.",
  "A real approved email address + the shared password ":
    "Une adresse e-mail agréée réelle + le mot de passe partagé ",
  "A second AI audits the first":
    "Une seconde IA audite la première",
  "A server nobody patches gets hacked. Every 3 days it <b>backs itself up</b> to Spaces, upgrades the OS/Docker, and an AI writes a risk digest. Reboots happen at 4am.":
    "Un serveur que personne ne met à jour finit compromis. Tous les 3 jours, il <b>se sauvegarde</b> vers Spaces, met à jour l'OS et Docker, et une IA rédige une synthèse des risques. Les redémarrages ont lieu à 4 h du matin.",
  "AI AUDIT":
    "AUDIT IA",
  "AI CONSENSUS":
    "CONSENSUS IA",
  "AI MODELS":
    "MODÈLES IA",
  "AI digest to Telegram + Grafana":
    "Synthèse IA vers Telegram + Grafana",
  "APT41/Winnti +4 adversaries":
    "APT41/Winnti + 4 adversaires",
  "ASNs+prefixes from RIPE + CAIDA + PeeringDB + bgpview":
    "ASN et préfixes depuis RIPE + CAIDA + PeeringDB + bgpview",
  "Always watching":
    "Sous surveillance permanente",
  "An annual test, scoped to what you remembered to list":
    "Un test annuel, limité à ce que vous avez pensé à déclarer",
  "An isolated container stack; existing services and the firewall are untouched.":
    "Une pile de conteneurs isolée\u00a0; les services existants et le pare-feu restent intacts.",
  "Assessing Volkswagen AG ...":
    "Analyse de Volkswagen AG ...",
  "Because you asserted the fact, the zero-false-positive rules stay intact":
    "Parce que c'est vous qui affirmez le fait, les règles zéro faux positif restent intactes",
  "Before you ever see the decks, a <b>different model from a different vendor</b> re-reads every finding and challenges anything that looks like it isn't really theirs. A model is never allowed to mark its own homework.":
    "Avant même que vous ne voyiez les présentations, un <b>modèle différent, issu d'un autre éditeur</b>, relit chaque constat et conteste tout ce qui ne semble pas réellement appartenir à l'entreprise. Aucun modèle n'est autorisé à corriger sa propre copie.",
  "Betrieben in Deutschland · Server in Frankfurt am Main (FRA1) · Ihre Daten bleiben in der EU.":
    "Exploité en Allemagne · serveurs à Francfort-sur-le-Main (FRA1) · vos données restent dans l'UE.",
  "Brains":
    "Intelligence",
  "Brand domains/subdomains: <code>crt.sh</code> + CertSpotter CT logs + DNS probe":
    "Domaines et sous-domaines de la marque\u00a0: journaux CT <code>crt.sh</code> + CertSpotter + sondage DNS",
  "CDN/honeypot false-positives dropped automatically":
    "Faux positifs CDN et pots de miel écartés automatiquement",
  "CLARIFY":
    "CLARIFICATION",
  "COMPLIANCE":
    "CONFORMITÉ",
  "COST LEDGER":
    "REGISTRE COÛTS",
  "Change the code, run one thing, it's live - and it <b>proves</b> the running container actually holds the new code before it reports success.":
    "Modifiez le code, lancez une seule commande, c'est en ligne - et il <b>prouve</b> que le conteneur en service contient bien le nouveau code avant d'annoncer la réussite.",
  "Code decides, models advise":
    "Le code décide, les modèles conseillent",
  "Code emailed. Reply /verify <code> (valid 10 min).":
    "Code envoyé par e-mail. Répondez /verify <code> (valable 10 min).",
  "Compliance deadlines live in somebody’s inbox.":
    "Les échéances de conformité dorment dans la boîte mail de quelqu’un.",
  "Compliance: NIS2, CRA, EU AI Act":
    "Conformité\u00a0: NIS2, CRA, EU AI Act",
  "Cost, measured per run":
    "Coût, mesuré à chaque exécution",
  "Cyber Resilience Act":
    "Cyber Resilience Act",
  "Cybergod LLC / S4Biz Group - external cyber-risk and EU compliance assessment / one company name in, four boardroom documents out.":
    "Cybergod LLC / S4Biz Group - évaluation du cyber-risque externe et de la conformité UE / un nom d'entreprise en entrée, quatre documents de conseil en sortie.",
  "DELIVERABLES":
    "LIVRABLES",
  "DO Spaces tarball + optional droplet snapshot":
    "Archive tar vers DO Spaces + instantané du droplet en option",
  "Datenschutz / Privacy":
    "Protection des données",
  "Deep ":
    "Analyse ",
  "DeepSeek prose":
    "Texte rédigé par DeepSeek",
  "Deterministic fallback holds the fixed facts, so obligations and fines are right even if the model is down":
    "Un repli déterministe conserve les faits fixes\u00a0: obligations et sanctions restent exactes même si le modèle est indisponible",
  "Do this in the web app":
    "À faire dans l'application web",
  "Done in 2m 10s. 4 decks ready.":
    "Terminé en 2 min 10 s. 4 présentations prêtes.",
  "ENGINE":
    "MOTEUR",
  "EU + Canada regimes":
    "Régimes UE + Canada",
  "EU AI Act":
    "EU AI Act",
  "Engine-hash check: sha256 inside the container vs the repo - a stale container fails the ship":
    "Contrôle d'empreinte du moteur\u00a0: sha256 dans le conteneur comparé au dépôt - un conteneur obsolète fait échouer la livraison",
  "Every audit is logged: auditor vs author, verdict, dropped, refused":
    "Chaque audit est journalisé\u00a0: auditeur contre auteur, verdict, constats écartés, refus",
  "Every exposure modelled in euros, with the method shown":
    "Chaque exposition modélisée en euros, avec la méthode affichée",
  "Every finding carries the evidence behind it. Where a source cannot be reached it says “unknown” rather than inventing a weakness - and it asks you to confirm anything it could not resolve.":
    "Chaque constat s'accompagne de la preuve qui le fonde. Lorsqu'une source est inaccessible, il indique «\u00a0inconnu\u00a0» plutôt que d'inventer une faiblesse - et il vous demande de confirmer tout ce qu'il n'a pas pu établir.",
  "Every identifier the model writes is cross-checked against the scan evidence before it reaches a slide. A CVE that is not in the raw findings is stripped, the prose is kept, and the removal is logged.":
    "Chaque identifiant écrit par le modèle est recoupé avec les preuves du scan avant d'atteindre une diapositive. Une CVE absente des constats bruts est retirée, le texte est conservé, et le retrait est journalisé.",
  "Every login, assessment, audit, cost and patch prints a structured line that flows into <b>your existing Grafana</b> - no second monitoring stack.":
    "Chaque connexion, analyse, audit, coût et mise à jour écrit une ligne structurée qui alimente <b>votre Grafana existant</b> - aucune seconde pile de supervision.",
  "FOOTPRINT":
    "SURFACE EXPOSÉE",
  "For boards, CISOs and risk owners":
    "Pour les conseils d'administration, les RSSI et les responsables des risques",
  "Four models. Four vendors. ":
    "Quatre modèles. Quatre éditeurs. ",
  "From just the name the engine finds the company's <b>networks, domains and certificates</b> - then hunts, scores and writes. You never hand it an IP.":
    "À partir du seul nom, le moteur trouve les <b>réseaux, domaines et certificats</b> de l'entreprise - puis il traque, évalue et rédige. Vous ne lui fournissez jamais d'adresse IP.",
  "GITHUB CI/CD":
    "CI/CD GITHUB",
  "GMAIL API":
    "API GMAIL",
  "GRAFANA":
    "GRAFANA",
  "Grounded ONLY in a committed reference of the primary legal texts":
    "Fondé UNIQUEMENT sur une référence versionnée des textes juridiques d'origine",
  "Guided tour":
    "Visite guidée",
  "Hallucination guard: any CVE not in the scan evidence is stripped, and logged":
    "Garde-fou anti-hallucination\u00a0: toute CVE absente des preuves de scan est supprimée et journalisée",
  "Hard guardrail: it can never empty a deck, or drop more than 40% of findings":
    "Garde-fou strict\u00a0: il ne peut jamais vider une présentation ni écarter plus de 40 % des constats",
  "Hover a box to see its wires. Click it to jump to the details. Or hit play for a guided tour.":
    "Survolez un bloc pour voir ses liaisons. Cliquez dessus pour accéder au détail. Ou lancez la visite guidée.",
  "How it usually goes":
    "Comment cela se passe d'ordinaire",
  "Impressum":
    "Mentions légales",
  "It asks you what it couldn't work out":
    "Il vous demande ce qu'il n'a pas pu établir",
  "It is whether you know what.":
    "Mais de savoir quoi.",
  "It patches itself":
    "Il se met à jour tout seul",
  "It queries Shodan for exposed remote-access, databases, VPNs, mail, industrial gear and known-vulnerable systems - plus the killer pivot: the company's own private CA and whois-org, which reveal the hidden estate.":
    "Il interroge Shodan sur les accès distants, bases de données, VPN, serveurs de messagerie, équipements industriels et systèmes vulnérables connus qui sont exposés - et exploite le pivot décisif\u00a0: l'autorité de certification privée de l'entreprise et son organisation whois, qui révèlent la partie cachée du parc.",
  "Keys live only on the server or as encrypted GitHub secrets; ":
    "Les clés résident uniquement sur le serveur ou sous forme de secrets GitHub chiffrés\u00a0; ",
  "Kontakt / Contact":
    "Contact",
  "LIVE NOW":
    "EN DIRECT",
  "Locked ":
    "Verrouillé ",
  "Minutes, not weeks - and repeatable whenever you want":
    "Des minutes, pas des semaines - et reproductible quand vous le voulez",
  "Most AI products call one model and print whatever comes back. This one runs a panel — two models produce, two independent models attack the result, each from a different vendor — and then lets deterministic code, not the models, make the call.":
    "La plupart des produits d'IA appellent un seul modèle et impriment ce qui revient. Celui-ci fait travailler un collège — deux modèles produisent le résultat, deux modèles indépendants l'attaquent, chacun d'un éditeur différent — puis laisse trancher du code déterministe, pas les modèles.",
  "Multi-VENDOR chain with failover - a 429 is provider-wide, so the backup must be another vendor":
    "Chaîne multi-ÉDITEURS avec bascule - un 429 touche tout le fournisseur, la solution de secours doit donc venir d'un autre éditeur",
  "NIS2 / CRA / AI Act":
    "NIS2 / CRA / AI Act",
  "NIS2 — Germany":
    "NIS2 — Allemagne",
  "Never breaks the neighbours":
    "Ne perturbe jamais les voisins",
  "No shared failure domain":
    "Aucun domaine de panne commun",
  "Nobody walks in":
    "Personne n'entre par hasard",
  "Not legal advice - and every deck says so":
    "Ne constitue pas un conseil juridique - et chaque présentation le rappelle",
  "Nothing is asserted that cannot be evidenced":
    "Rien n'est affirmé qui ne puisse être prouvé",
  "Nothing of yours is touched":
    "Rien de ce qui vous appartient n'est touché",
  "OTP delivered via <b>Gmail API over HTTPS</b> (droplet blocks SMTP ports)":
    "Code à usage unique transmis via l'<b>API Gmail en HTTPS</b> (le serveur bloque les ports SMTP)",
  "Observability":
    "Observabilité",
  "One gate shared by the bots AND the web app - they can never disagree":
    "Un contrôle d'accès unique partagé par les bots ET l'application web - ils ne peuvent jamais diverger",
  "One input. Zero flags.":
    "Une seule saisie. Aucun paramètre.",
  "One verdict.":
    "Un seul verdict.",
  "Open the app":
    "Ouvrir l'application",
  "Outside services":
    "Services externes",
  "Ownership gate: a discovered domain is a CANDIDATE, never proof":
    "Contrôle de propriété\u00a0: un domaine découvert est un CANDIDAT, jamais une preuve",
  "PATCHWATCH":
    "PATCHWATCH",
  "PROXY GUARD":
    "GARDE PROXY",
  "Paid facets: <code>has_vuln</code>, <code>vuln:CVE</code>, <code>tag:ics</code>, <code>ssl.jarm</code>":
    "Facettes payantes\u00a0: <code>has_vuln</code>, <code>vuln:CVE</code>, <code>tag:ics</code>, <code>ssl.jarm</code>",
  "Per-run cost ledger in SQLite - true lifetime spend, survives log retention":
    "Registre des coûts par exécution en SQLite - dépense cumulée réelle, indépendante de la rétention des journaux",
  "Plain English for everyone; under the hood for the engineer. Click a box in the map above to jump here.":
    "En clair pour tout le monde\u00a0; sous le capot pour les ingénieurs. Cliquez sur un bloc de la carte ci-dessus pour arriver ici.",
  "Questions are DETERMINISTIC, not LLM-written - auditable, free, never invents a domain":
    "Les questions sont DÉTERMINISTES, non rédigées par un LLM - auditables, gratuites, jamais un domaine inventé",
  "React cabinet: Assess / Compliance / Assistant / History":
    "Espace React\u00a0: Analyse / Conformité / Assistant / Historique",
  "Request an assessment":
    "Demander une analyse",
  "Roughly half a cent of inference per assessment, recorded in a ledger that survives redeploys — not estimated, counted. The panel costs a fraction of the analyst hour it replaces.":
    "Environ un demi-centime d'inférence par analyse, consigné dans un registre qui survit aux redéploiements — non pas estimé, mais compté. Le collège coûte une fraction de l'heure d'analyste qu'il remplace.",
  "SALES":
    "COMMERCIAL",
  "SCOPE GUARDS":
    "CONTRÔLE PÉRIMÈTRE",
  "SHODAN":
    "SHODAN",
  "SPACES":
    "SPACES",
  "STAGING TWIN":
    "JUMEAU STAGING",
  "Safety nets":
    "Filets de sécurité",
  "Scanned before ship":
    "Analysé avant livraison",
  "Scope blow-out guard - it refuses to build decks from an unverified estate":
    "Garde-fou contre l'explosion du périmètre - il refuse de générer des présentations à partir d'un parc non vérifié",
  "Secrets never in git":
    "Jamais de secrets dans git",
  "Secure-by-design, in plain terms.":
    "La sécurité dès la conception, en termes simples.",
  "See it ":
    "Voir en ",
  "Shared auth module: constant-time compare, lockout, 10-min codes":
    "Module d'authentification partagé\u00a0: comparaison à temps constant, verrouillage, codes valables 10 min",
  "Shipping is one command":
    "La livraison tient en une commande",
  "Shodan (paid)":
    "Shodan (payant)",
  "Shodan - what's exposed":
    "Shodan - ce qui est exposé",
  "Speed comes from the order, not the hardware":
    "La vitesse vient de l'ordre, pas du matériel",
  "Stop tour":
    "Arrêter la visite",
  "Swipe the map sideways to explore →":
    "Faites glisser la carte latéralement pour explorer →",
  "Tagged safe-points and <code>--rollback</code> to any known-good state":
    "Points de restauration étiquetés et <code>--rollback</code> vers n'importe quel état sain connu",
  "Telegram / one name":
    "Telegram / un seul nom",
  "The AI writes it - you get five artifacts":
    "L'IA rédige - vous recevez cinq livrables",
  "The LLM can FLAG, but a finding is only dropped when deterministic ownership data agrees":
    "Le LLM peut SIGNALER, mais un constat n'est écarté que si les données déterministes de propriété le confirment",
  "The auditor is never the author":
    "L'auditeur n'est jamais l'auteur",
  "The board asks what it would actually cost. Nobody knows.":
    "Le conseil demande ce que cela coûterait réellement. Personne ne le sait.",
  "The chain order is set by measurement on the real workload, not by benchmarks — model rankings invert between a toy prompt and a 13,000-character one. Every call is sized so it can finish inside the time it was given.":
    "L'ordre de la chaîne est fixé par la mesure sur la charge réelle, pas par des benchmarks — le classement des modèles s'inverse entre une invite jouet et une invite de 13\u00a0000 caractères. Chaque appel est dimensionné pour tenir dans le temps qui lui est accordé.",
  "The chat loops - watch the four .pptx files land.":
    "La conversation tourne en boucle - regardez arriver les quatre fichiers .pptx.",
  "The clocks are ":
    "Les compteurs sont ",
  "The decks land <b>first</b>. Then the engine tells you what it could not resolve - which related domains are yours, your netblocks if you sit behind a CDN, anything in the report that isn't yours - you answer, and it re-scopes and rebuilds.":
    "Les présentations arrivent <b>d'abord</b>. Le moteur vous indique ensuite ce qu'il n'a pas pu établir - quels domaines apparentés vous appartiennent, vos blocs d'adresses si vous êtes derrière un CDN, tout ce qui, dans le rapport, n'est pas à vous - vous répondez, et il redéfinit le périmètre et régénère tout.",
  "The engine + auto-discovery":
    "Le moteur + la découverte automatique",
  "The model infers sector/size/product/AI profile and STATES it - you confirm and it rebuilds":
    "Le modèle déduit le secteur, la taille, les produits et le profil IA, et l'ÉNONCE - vous confirmez et il régénère",
  "The model that writes a finding is never the model that checks it, and the checker must be from a different vendor. A model reviewing its own work agrees with itself.":
    "Le modèle qui rédige un constat n'est jamais celui qui le vérifie, et le vérificateur doit venir d'un autre éditeur. Un modèle qui relit son propre travail se donne raison.",
  "The question is not whether something of yours is exposed.":
    "La question n'est pas de savoir si quelque chose vous appartenant est exposé.",
  "The regulatory clock, on one slide.":
    "Le calendrier réglementaire, sur une seule diapositive.",
  "The release gate is deterministic. A model cannot block a good change because it hit a rate limit, and an agreeable model cannot wave a broken one through. When all four dissent against a green gate, the run halts for a human — because that has twice meant a check was lying.":
    "La porte de mise en production est déterministe. Un modèle ne peut pas bloquer une bonne modification parce qu'il a atteint une limite de débit, et un modèle complaisant ne peut pas en laisser passer une mauvaise. Lorsque les quatre s'opposent à une porte au vert, l'exécution s'arrête et appelle un humain — car cela a déjà signifié deux fois qu'un contrôle mentait.",
  "The run is owned by the SERVER - lock your phone, it keeps going":
    "L'exécution appartient au SERVEUR - verrouillez votre téléphone, elle continue",
  "The same one input, pointed at regulation. It grades the company against the three horizontal EU digital laws and writes <b>three regime decks, a roadmap deck and an animated report</b> - applicability, duties, gaps, deadlines and the maximum fine.":
    "La même unique saisie, appliquée à la réglementation. Il évalue l'entreprise au regard des trois textes numériques horizontaux de l'UE et rédige <b>trois présentations par régime, une feuille de route et un rapport animé</b> - applicabilité, obligations, écarts, échéances et sanction maximale.",
  "The whole ":
    "Toute la ",
  "This is the entire product - texting a bot. The chat below plays the real flow: log in, ask, get four decks.":
    "C'est tout le produit - écrire à un bot. La conversation ci-dessous rejoue le déroulement réel\u00a0: se connecter, demander, recevoir quatre présentations.",
  "Trivy (deps+image), CodeQL SAST, ruff, pytest - every change checked before it reaches the server.":
    "Trivy (dépendances et image), CodeQL SAST, ruff, pytest - chaque modification est contrôlée avant d'atteindre le serveur.",
  "Two front doors, one input":
    "Deux portes d'entrée, une seule saisie",
  "Two produce. Two attack. Code decides. A human is asked when they all disagree.":
    "Deux produisent. Deux attaquent. Le code décide. Un humain est sollicité quand tous sont en désaccord.",
  "Type a company name - in <b>Telegram</b>, or in the <b>herkos.net web app</b>. Same engine, same decks. Two bots live on the server: the <b>assessment bot</b> runs the scan, <b>cassandra</b> answers questions about the findings.":
    "Saisissez un nom d'entreprise - dans <b>Telegram</b> ou dans l'<b>application web herkos.net</b>. Même moteur, mêmes présentations. Deux bots vivent sur le serveur\u00a0: le <b>bot d'analyse</b> exécute la recherche, <b>cassandra</b> répond aux questions sur les constats.",
  "Under the hood - for the engineer":
    "Sous le capot - pour les ingénieurs",
  "Verified. You're in.":
    "Vérifié. Vous êtes connecté.",
  "WEB APP":
    "APPLICATION WEB",
  "Weeks between the question and the answer":
    "Des semaines entre la question et la réponse",
  "What you cannot see is ":
    "Ce que vous ne voyez pas est ",
  "What you get here":
    "Ce que vous obtenez ici",
  "Where it earns its place":
    "Là où cela prend tout son sens",
  "You and bots":
    "Vous et les bots",
  "You need an approved <b>company or partner email</b>, the shared password, <b>and</b> a one-time code emailed to that inbox. Knowing the password isn't enough - you must own the mailbox.":
    "Il vous faut une <b>adresse e-mail d'entreprise ou de partenaire</b> agréée, le mot de passe partagé <b>et</b> un code à usage unique envoyé à cette boîte. Connaître le mot de passe ne suffit pas - vous devez posséder la boîte.",
  "You never type an IP, a network or a certificate. The robot resolves the target's ":
    "Vous ne saisissez jamais d'adresse IP, de réseau ni de certificat. Le robot détermine lui-même ",
  "Your answers are the ONE sanctioned way scope changes after a run":
    "Vos réponses sont le SEUL moyen autorisé de modifier le périmètre après une exécution",
  "Your whole internet-facing estate, discovered from public data":
    "L'intégralité de votre parc exposé sur Internet, découvert à partir de données publiques",
  "ZERO-TRUST":
    "ZERO TRUST",
  "Zero-trust login (2FA)":
    "Connexion zero trust (2FA)",
  "[auto] 9 ASNs / 41 domains / internal-CA VW-CA-PROC-09 / sweeping Shodan...":
    "[auto] 9 ASN / 41 domaines / CA interne VW-CA-PROC-09 / balayage Shodan...",
  "already public":
    "déjà public",
  "already running":
    "déjà lancés",
  "assessment bot":
    "bot d'analyse",
  "auto-discovery":
    "découverte automatique",
  "backups":
    "sauvegardes",
  "bgpview/RIPE/crt.sh":
    "bgpview/RIPE/crt.sh",
  "bot / online":
    "bot / en ligne",
  "build/scan/ship":
    "build / scan / livraison",
  "built, rebooted, checked":
    "construit, redémarré, testé",
  "cassandra":
    "cassandra",
  "config cannot break":
    "config qui ne casse pas",
  "herkos.net cabinet":
    "espace herkos.net",
  "deliver, then refine":
    "livrer, puis affiner",
  "dive":
    "approfondie",
  "down":
    "de bout en bout",
  "email+pw+code":
    "email+pw+code",
  "entire":
    "toute",
  "events.log to <code>promtail</code> to Loki to Grafana (<code>herkos.net/observe</code>)":
    "events.log vers <code>promtail</code> vers Loki vers Grafana (<code>herkos.net/observe</code>)",
  "every run, priced":
    "chaque exécution, chiffrée",
  "herkos.net/observe":
    "herkos.net/observe",
  "live":
    "direct",
  "machine":
    "machine",
  "multi-vendor chain":
    "chaîne multi-éditeurs",
  "ownership, not guesswork":
    "propriété, pas suppositions",
  "paid / 30+ filters":
    "payant / plus de 30 filtres",
  "portfolio ALE EUR 11M-29M":
    "portefeuille ALE 11-29 M EUR",
  "recon to decks":
    "de la reconnaissance aux présentations",
  "research assistant":
    "assistant de recherche",
  "self-patch /3d":
    "auto-mise à jour / 3 j",
  "the assessor":
    "l'analyste",
  "until high-risk obligations apply · 2 Aug 2026":
    "avant l'application des obligations à haut risque · 2 août 2026",
  "until incident & vulnerability reporting · 11 Sep 2026":
    "avant la notification des incidents et des vulnérabilités · 11 septembre 2026",
  "until the BSI registration grace period ends · 31 Jul 2026":
    "avant la fin du délai de grâce d'enregistrement auprès du BSI · 31 juillet 2026",
  "value the fix buys back":
    "valeur récupérée par la correction",
  "zero-trust login":
    "connexion zero trust",
  "“How accurate is it?”":
    "«\u00a0Quelle est sa fiabilité\u00a0?\u00a0»",
  "“Is this legal?”":
    "«\u00a0Est-ce légal\u00a0?\u00a0»",
  "“What do we have to provide?”":
    "«\u00a0Que devons-nous fournir\u00a0?\u00a0»",
  "€10m / 2% of turnover":
    "€10m / 2% du chiffre d'affaires",
  "€15m / 2.5% of turnover":
    "€15m / 2.5% du chiffre d'affaires",
  "€35m / 7% of turnover":
    "€35m / 7% du chiffre d'affaires",
};
