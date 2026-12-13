"""Riverine towns covered by the exposure engine. Frames are ~28 x 32 km around
the town; `gauge` is the SWALIM station whose forecast applies (own gauge or the
nearest upstream one, with travel time estimated from the gauge archive)."""
TOWNS = {
    # Shabelle, upstream → downstream
    "belet_weyne": dict(name="Belet Weyne", river="Shabelle", bbox=[45.08, 4.58, 45.34, 4.90], gauge="belet_weyne", own_gauge=True, region="Hiraan", order=1),
    "bulo_burti":  dict(name="Bulo Burti",  river="Shabelle", bbox=[45.45, 3.72, 45.70, 3.98], gauge="bulo_burti",  own_gauge=True, region="Hiraan", order=2),
    "jalalaqsi":   dict(name="Jalalaqsi",   river="Shabelle", bbox=[45.50, 3.25, 45.76, 3.52], gauge="bulo_burti",  own_gauge=False, region="Hiraan", order=3),
    "mahaday":     dict(name="Mahaday",     river="Shabelle", bbox=[45.40, 2.85, 45.66, 3.12], gauge="jowhar",      own_gauge=False, region="Middle Shabelle", order=4),
    "jowhar":      dict(name="Jowhar",      river="Shabelle", bbox=[45.38, 2.65, 45.62, 2.92], gauge="jowhar",      own_gauge=True, region="Middle Shabelle", order=5),
    "balcad":      dict(name="Balcad",      river="Shabelle", bbox=[45.25, 2.24, 45.51, 2.50], gauge="jowhar",      own_gauge=False, region="Middle Shabelle", order=6),
    "afgooye":     dict(name="Afgooye",     river="Shabelle", bbox=[45.00, 2.02, 45.26, 2.28], gauge="jowhar",      own_gauge=False, region="Lower Shabelle", order=7),
    # Juba, upstream → downstream
    "dollow":      dict(name="Dollow",      river="Juba",     bbox=[41.95, 4.04, 42.21, 4.30], gauge="dollow",      own_gauge=True, region="Gedo", order=1),
    "luuq":        dict(name="Luuq",        river="Juba",     bbox=[42.42, 3.68, 42.68, 3.94], gauge="luuq",        own_gauge=True, region="Gedo", order=2),
    "bardheere":   dict(name="Bardheere",   river="Juba",     bbox=[42.16, 2.22, 42.42, 2.48], gauge="luuq",        own_gauge=False, region="Gedo", order=3),
    "jilib":       dict(name="Jilib",       river="Juba",     bbox=[42.65, 0.36, 42.91, 0.62], gauge="luuq",        own_gauge=False, region="Middle Juba", order=4),
    "jamaame":     dict(name="Jamaame",     river="Juba",     bbox=[42.62, -0.06, 42.88, 0.20], gauge="luuq",       own_gauge=False, region="Lower Juba", order=5),
}
# SWALIM GeoNode "potential higher grounds for evacuation" layers by town
HIGHER_GROUNDS = {
    "belet_weyne": "geonode:beletweyne_potential_suitable_higher_grounds_0_rlngr0f",
    "jowhar": "geonode:jowhar_potential_suitable_higher_grounds_for_",
    "luuq": "geonode:luuq_potentialsuitablehigherground_forevacuat",
    "bardheere": "geonode:baardheere_potential_highergroundssuitablefor",
    "dollow": "geonode:dollow_potentialsuitablehigherground_evacuati",
    "afgooye": "geonode:afgooye_potentialhigherground_forfloodevacuat",
}
# Flash-flood towns (no river gauge; rain-triggered watch on the town's own catchment)
FLASH_TOWNS = {
    "baidoa":   dict(name="Baidoa",   lat=3.114, lon=43.650, region="Bay"),
    "garowe":   dict(name="Garowe",   lat=8.406, lon=48.484, region="Nugaal"),
    "bossaso":  dict(name="Bossaso",  lat=11.284, lon=49.182, region="Bari"),
    "hargeisa": dict(name="Hargeisa", lat=9.562, lon=44.077, region="Woqooyi Galbeed"),
    "gaalkacyo": dict(name="Gaalkacyo", lat=6.770, lon=47.431, region="Mudug"),
}

# Travel time (days) from the town's gauge to the town, for towns without their own
# gauge. Anchored on gauge-to-gauge lags measured from the SWALIM archive by
# cross-correlating daily changes (Belet Weyne → Bulo Burti 5 d for ~170 km,
# r = 0.50; Dollow → Luuq 1 d for ~70 km, r = 0.54) and scaled by river distance.
# Negative = the town is upstream of its gauge. Estimates, shown as such.
TRAVEL_DAYS = {"jalalaqsi": 2, "mahaday": -1, "balcad": 2, "afgooye": 4, "bardheere": 3, "jilib": 8, "jamaame": 10}
