"""SWALIM river stations and the upstream rainfall sampling points used as
model forcing. Coordinates are the gauge towns (WGS84). Thresholds are NOT
hard-coded here: they are read live from the public FRRIMS page by
fetch_swalim() and stored with the observation.

Upstream points sit in the contributing catchments inside Ethiopia and
Somalia. The Shabelle rises in the Bale/Arsi highlands and the Juba is
formed by the Genale, Dawa and Weyb (also Ethiopian highlands)."""

STATIONS = {
    # key            river       lat     lon     name on FRRIMS
    "dollow":      dict(river="Jubba",    lat=4.165, lon=42.075, frrims="Dollow"),
    "luuq":        dict(river="Jubba",    lat=3.805, lon=42.545, frrims="Luuq"),
    "bardheere":   dict(river="Jubba",    lat=2.345, lon=42.285, frrims="Bardheere"),
    "bualle":      dict(river="Jubba",    lat=1.085, lon=42.580, frrims="Bualle"),
    "belet_weyne": dict(river="Shabelle", lat=4.740, lon=45.205, frrims="Belet Weyne"),
    "deefow":      dict(river="Shabelle", lat=4.320, lon=45.420, frrims="Deefow"),
    "bulo_burti":  dict(river="Shabelle", lat=3.855, lon=45.570, frrims="Bulo Burti"),
    "jowhar":      dict(river="Shabelle", lat=2.775, lon=45.500, frrims="Jowhar"),
}

# Upstream rainfall sampling points (lat, lon, label). Ordered roughly from
# the headwaters down, so lag structure is learnable by the LSTM.
UPSTREAM = {
    "Shabelle": [
        (7.60, 39.50, "Arsi highlands (Shabelle headwaters)"),
        (6.90, 40.40, "Bale – Wabe Shebele upper"),
        (6.20, 41.60, "Gode plateau"),
        (5.60, 43.00, "Kelafo / Mustahil"),
        (5.00, 44.40, "Ferfer border reach"),
        (4.74, 45.20, "Belet Weyne local"),
    ],
    "Jubba": [
        (6.40, 39.40, "Genale headwaters (Bale)"),
        (5.60, 38.60, "Dawa headwaters (Sidama/Borena)"),
        (4.90, 40.40, "Negele – Genale middle"),
        (4.30, 41.50, "Dawa–Genale confluence"),
        (4.16, 42.07, "Dollow local"),
        (3.00, 42.40, "Luuq–Bardheere reach"),
    ],
}
