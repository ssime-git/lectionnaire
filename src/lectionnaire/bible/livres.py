"""Les livres bibliques : sigles AELF, fichiers du dépôt et noms."""

TRADUCTIONS = {"segond1910": "Segond 1910", "crampon1923": "Crampon 1923"}

# sigle AELF sans espace → (fichier, code USFM, noms en toutes lettres)
LIVRES: dict[str, tuple[str, str, str]] = {
    "Gn": ("genese", "GEN", "Genèse"), "Ex": ("exode", "EXO", "Exode"),
    "Lv": ("levitique", "LEV", "Lévitique"), "Nb": ("nombres", "NUM", "Nombres"),
    "Dt": ("deuteronome", "DEU", "Deutéronome"), "Jos": ("josue", "JOS", "Josué"),
    "Jg": ("juges", "JDG", "Juges"), "Rt": ("ruth", "RUT", "Ruth"),
    "1S": ("samuel1", "1SA", "1 Samuel"), "2S": ("samuel2", "2SA", "2 Samuel"),
    "1R": ("rois1", "1KI", "1 Rois"), "2R": ("rois2", "2KI", "2 Rois"),
    "1Ch": ("chroniques1", "1CH", "1 Chroniques"), "2Ch": ("chroniques2", "2CH", "2 Chroniques"),
    "Esd": ("esdras", "EZR", "Esdras"), "Ne": ("nehemie", "NEH", "Néhémie"),
    "Est": ("esther", "EST", "Esther"), "Jb": ("job", "JOB", "Job"),
    "Ps": ("psaumes", "PSA", "Psaume"), "Pr": ("proverbes", "PRO", "Proverbes"),
    "Qo": ("ecclesiaste", "ECC", "Ecclésiaste"), "Ct": ("cantique", "SNG", "Cantique"),
    "Is": ("esaie", "ISA", "Ésaïe|Isaïe"), "Jr": ("jeremie", "JER", "Jérémie"),
    "Lm": ("lamentations", "LAM", "Lamentations"), "Ez": ("ezechiel", "EZK", "Ézéchiel"),
    "Dn": ("daniel", "DAN", "Daniel"), "Os": ("osee", "HOS", "Osée"),
    "Jl": ("joel", "JOL", "Joël"), "Am": ("amos", "AMO", "Amos"),
    "Ab": ("abdias", "OBA", "Abdias"), "Jon": ("jonas", "JON", "Jonas"),
    "Mi": ("michee", "MIC", "Michée"), "Na": ("nahum", "NAM", "Nahum"),
    "Ha": ("habacuc", "HAB", "Habacuc"), "So": ("sophonie", "ZEP", "Sophonie"),
    "Ag": ("aggee", "HAG", "Aggée"), "Za": ("zacharie", "ZEC", "Zacharie"),
    "Ml": ("malachie", "MAL", "Malachie"), "Mt": ("matthieu", "MAT", "Matthieu"),
    "Mc": ("marc", "MRK", "Marc"), "Lc": ("luc", "LUK", "Luc"), "Jn": ("jean", "JHN", "Jean"),
    "Ac": ("actes", "ACT", "Actes"), "Rm": ("romains", "ROM", "Romains"),
    "1Co": ("corinthiens1", "1CO", "1 Corinthiens"), "2Co": ("corinthiens2", "2CO", "2 Corinthiens"),
    "Ga": ("galates", "GAL", "Galates"), "Ep": ("ephesiens", "EPH", "Éphésiens"),
    "Ph": ("philippiens", "PHP", "Philippiens"), "Col": ("colossiens", "COL", "Colossiens"),
    "1Th": ("thessaloniciens1", "1TH", "1 Thessaloniciens"),
    "2Th": ("thessaloniciens2", "2TH", "2 Thessaloniciens"),
    "1Tm": ("timothee1", "1TI", "1 Timothée"), "2Tm": ("timothee2", "2TI", "2 Timothée"),
    "Tt": ("tite", "TIT", "Tite"), "Phm": ("philemon", "PHM", "Philémon"),
    "He": ("hebreux", "HEB", "Hébreux"), "Jc": ("jacques", "JAS", "Jacques"),
    "1P": ("pierre1", "1PE", "1 Pierre"), "2P": ("pierre2", "2PE", "2 Pierre"),
    "1Jn": ("jean1", "1JN", "1 Jean"), "2Jn": ("jean2", "2JN", "2 Jean"),
    "3Jn": ("jean3", "3JN", "3 Jean"), "Jude": ("jude", "JUD", "Jude"),
    "Ap": ("apocalypse", "REV", "Apocalypse"),
}

# Absents de Segond : Crampon 1923.
DEUTEROS = {
    "Tb": ("tobie", "Tobie"), "Jdt": ("judith", "Judith"), "Sg": ("sagesse", "Sagesse"),
    "Si": ("siracide", "Siracide"), "Ba": ("baruch", "Baruch"),
    "1M": ("maccabees1", "1 Maccabées"), "2M": ("maccabees2", "2 Maccabées"),
}

UN_SEUL_CHAPITRE = {"Phm", "2Jn", "3Jn", "Jude", "Ab"}
