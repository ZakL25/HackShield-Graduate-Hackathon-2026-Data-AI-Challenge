"""Hand-annotated, synthetic French declarations for the new audio test."""

# The references were entered independently of the extraction rules and ASR.
# None of these sentences or amounts comes from the 200-case reserved corpus.
CASES = (
    (
        "J’ai eu un accrochage le 7 janvier 2024. La portière arrière droite est rayée. Je déclare 742 euros.",
        "2024-01-07",
        "742.00",
        "arrière droit",
    ),
    (
        "La collision a eu lieu le 12 mars 2025. Le pare-chocs avant gauche est fendu. J’estime les dégâts à 1350 euros.",
        "2025-03-12",
        "1350.00",
        "avant gauche",
    ),
    (
        "Mon accident date du 24 avril 2024. La tôle du côté droit est enfoncée. Mon estimation est de 980 euros.",
        "2024-04-24",
        "980.00",
        "droite",
    ),
    (
        "Le 3 juin 2025, j’ai percuté un poteau. Le pare-chocs arrière présente un impact. Je chiffre les dommages à 2650 euros.",
        "2025-06-03",
        "2650.00",
        "arrière",
    ),
    (
        "Lors du sinistre du 19 juillet 2024, la portière gauche est restée cabossée. Je déclare un montant de 2100 euros.",
        "2024-07-19",
        "2100.00",
        "gauche",
    ),
    (
        "L’impact s’est produit le 2 août 2025. L’aile avant droite est abîmée. J’évalue la réparation à 575 euros.",
        "2025-08-02",
        "575.00",
        "avant droit",
    ),
    (
        "J’ai heurté un muret le 11 septembre 2025. Il y a une bosse à l’arrière gauche. Je déclare 1840 euros.",
        "2025-09-11",
        "1840.00",
        "arrière gauche",
    ),
    (
        "Notre accident est survenu le 28 octobre 2024. L’avant du véhicule est endommagé. Mon chiffrage est de 3190 euros.",
        "2024-10-28",
        "3190.00",
        "avant",
    ),
    (
        "Le choc date du 9 novembre 2025. Il a touché le côté gauche. Selon mon estimation, les réparations coûteront 492 euros.",
        "2025-11-09",
        "492.00",
        "gauche",
    ),
    (
        "L’accrochage a eu lieu le 17 décembre 2024. Le feu arrière droit est cassé. J’annonce un montant de 880 euros.",
        "2024-12-17",
        "880.00",
        "arrière droit",
    ),
    (
        "Le 14 février 2025, une collision a rayé le côté droit. Je l’estime à 1125 euros et cinquante centimes.",
        "2025-02-14",
        "1125.50",
        "droite",
    ),
    (
        "L’accident est arrivé le 1er mai 2024. L’aile avant gauche est enfoncée. Je demande 1690 euros.",
        "2024-05-01",
        "1690.00",
        "avant gauche",
    ),
    (
        "Le garage a émis le devis le 18 juin 2025. Le choc s’est produit le 15 juin 2025. La zone abîmée est l’arrière. Mon estimation est de 740 euros.",
        "2025-06-15",
        "740.00",
        "arrière",
    ),
    (
        "Une rayure est visible sur la portière avant droite. Le sinistre s’est produit le 26 janvier 2025. Le devis indique 950 euros. Je déclare pour les réparations 1050 euros.",
        "2025-01-26",
        "1050.00",
        "avant droit",
    ),
    (
        "J’ai eu un accident le 21 mars 2024. La vitre arrière gauche est fissurée. J’estime le montant à 635 euros et vingt centimes.",
        "2024-03-21",
        "635.20",
        "arrière gauche",
    ),
    (
        "La collision remonte au 16 avril 2025. J’ai une rayure sur le flanc droit. Je chiffre les dégâts à huit cent quatre-vingt-dix euros.",
        "2025-04-16",
        "890.00",
        "droite",
    ),
    (
        "Le sinistre a eu lieu le 6 juillet 2025. La partie avant est touchée. Mon estimation s’élève à 2400 euros.",
        "2025-07-06",
        "2400.00",
        "avant",
    ),
    (
        "Après le choc du 29 août 2024, le panneau arrière est déformé. Je déclare sept cent trente euros.",
        "2024-08-29",
        "730.00",
        "arrière",
    ),
    (
        "Le devis est daté du 8 décembre 2024. L’acompte s’élève à 320 euros. Je n’ai précisé aucune zone.",
        None,
        None,
        None,
    ),
    (
        "Le montant déclaré est environ 1500 euros. Le choc pourrait être arrière ou avant. Je ne connais pas la date.",
        None,
        None,
        None,
    ),
    (
        "Le contrat commence le 10 mars 2025. Le plafond de remboursement est de 3000 euros. La photo montre la gauche du véhicule.",
        None,
        None,
        None,
    ),
    (
        "Le choc ne date pas du 8 avril 2024. Il n’a pas touché l’avant. Je ne déclare pas 890 euros.",
        None,
        None,
        None,
    ),
    (
        "Mon estimation est de 820 euros. Le devis est de 910 euros. Le choc est peut-être à l’arrière.",
        None,
        "820.00",
        None,
    ),
    (
        "L’accident a eu lieu le 23 septembre 2024. Je ne connais pas le montant. Je ne vois aucun dommage à gauche.",
        "2024-09-23",
        None,
        None,
    ),
)
