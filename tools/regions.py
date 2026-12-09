"""Training / validation / test regions (lon, lat of a 15.36 km window centre).

Scope: tropical moist forest frontiers (Amazon, Congo Basin, West Africa, Southeast Asia,
New Guinea, Central America). The model is NOT validated outside this biome.

Splits are by geography: every region belongs to exactly one split, and no two regions
of different splits share a window. The app's demo forest (Ponta do Abunã, -65.70, -9.25)
lies ~43 km from the "acre_am" TEST region and is not used for training.
"""

REGIONS = [
    # name,                lon,     lat,    split
    # --- Amazon ---
    ("rondonia_central",   -62.00, -10.00, "train"),
    ("mato_grosso_north",  -55.50, -11.80, "train"),
    ("para_altamira",      -52.00,  -3.50, "test"),
    ("manaus_east",        -59.70,  -2.90, "train"),
    ("acre_am",            -66.00,  -9.50, "test"),
    ("acre_rio_branco",    -67.80, -10.10, "train"),
    ("ucayali",            -74.50,  -8.50, "train"),
    ("madre_de_dios",      -69.50, -12.60, "test"),
    ("santa_cruz_bo",      -62.50, -16.50, "train"),
    ("caqueta_co",         -75.00,   1.00, "train"),
    ("paragominas",        -48.50,  -4.00, "val"),
    ("tapajos",            -56.50,  -6.00, "train"),
    ("aripuana",           -59.00,  -9.80, "val"),
    ("tefe_intact",        -64.50,  -4.50, "train"),
    ("napo_ec",            -77.00,  -0.80, "train"),
    ("xingu",              -53.50,  -9.00, "train"),
    ("novo_progresso",     -55.30,  -7.40, "train"),
    ("sao_felix",          -52.30,  -6.70, "train"),
    # --- Congo Basin & West Africa ---
    ("yangambi_drc",        24.50,   0.80, "train"),
    ("likouala_cg",         18.00,   2.00, "train"),
    ("east_cameroon",       13.50,   3.50, "test"),
    ("gabon_central",       11.50,   0.50, "train"),
    ("maniema_drc",         25.50,  -2.50, "train"),
    ("ituri_drc",           29.00,   1.00, "val"),
    ("equateur_drc",        20.50,  -1.00, "train"),
    ("sangha_cg",           15.80,   1.60, "train"),
    ("tai_ci",              -7.00,   6.00, "test"),
    ("ghana_west",          -2.30,   6.30, "train"),
    ("liberia",             -9.50,   6.80, "train"),
    # --- Southeast Asia & New Guinea ---
    ("central_kalimantan", 113.90,  -1.60, "train"),
    ("east_kalimantan",    117.00,   1.00, "test"),
    ("jambi",              102.20,  -1.50, "train"),
    ("riau",               100.90,   0.50, "val"),
    ("sabah",              116.50,   5.00, "train"),
    ("sarawak",            113.50,   2.50, "train"),
    ("merauke",            140.40,  -7.50, "train"),
    ("north_sumatra",       98.50,   3.00, "train"),
    ("mindanao",           125.00,   8.00, "train"),
    ("mondulkiri_kh",      107.00,  12.50, "train"),
    # --- Central America ---
    ("peten_gt",           -89.80,  17.50, "test"),
    ("bosawas_ni",         -84.50,  13.80, "val"),
    ("darien_pa",          -77.80,   8.00, "train"),
    ("lacandon_mx",        -91.20,  16.60, "train"),
]

# Labels: ESA WorldCover 2021 v200 (or 2020 v100 for 2020 scenes) at 10 m. Forest = class 10 "Tree cover" (canopy ≥ 10 %,
# trees ≥ 5 m, per ESA) plus class 95 "Mangroves". Everything else with data = not forest.
FOREST_CLASSES = (10, 95)
LABEL_YEAR = 2021                      # preferred
LABEL_YEARS = (2021, 2020)             # fallback when 2021 has no clear scene (labels follow the image year)
WINDOW_PX = 1024                       # 10.24 km at 10 m
IGNORE = 255
