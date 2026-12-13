"""Daad Watch — Somalia flood intelligence reference pipeline.

Four stages, each an independent module:

  sources      registry of every input the deployed system reads
  hydro_sim    synthetic twin of the Juba/Shabelle gauges (stands in for the
               SWALIM archive, which is not reachable from this build environment)
  stage_lstm   probabilistic river-stage forecaster (LSTM encoder-decoder,
               quantile loss) — the Google-Flood-Hub-style core
  sar_unet     Sentinel-1 flood-extent segmentation (U-Net; swap for a
               TerraMind / Prithvi-EO fine-tune in production)
  inundation   HAND-based stage→extent library, calibrated against SAR masks,
               and population / IDP / facility exposure with uncertainty
  triggers     anticipatory-action trigger logic
"""
__version__ = "0.1.0-demo"
