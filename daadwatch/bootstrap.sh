#!/usr/bin/env bash
# One-time setup in a fresh workspace: dependencies + the WorldPop grid.
set -e
cd "$(dirname "$0")"
python3 -c "import torch" 2>/dev/null || pip install --break-system-packages -q torch --index-url https://download.pytorch.org/whl/cpu
python3 -c "import rasterio, skimage, shapely, openpyxl, matplotlib, sklearn, requests" 2>/dev/null || pip install --break-system-packages -q rasterio scikit-image shapely openpyxl matplotlib scikit-learn requests
mkdir -p data out app/data
if [ ! -s data/som_ppp_2020_UNadj.tif ]; then
  curl -sS -L --retry 3 --max-time 900 -o data/som_ppp_2020_UNadj.tif "https://data.worldpop.org/GIS/Population/Global_2000_2020/2020/SOM/som_ppp_2020_UNadj.tif"
fi
echo "bootstrap ok"
