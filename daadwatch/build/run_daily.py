"""Daily orchestrator. Run: cd daadwatch && PYTHONPATH=src python3 build/run_daily.py
Steps are independent scripts; a failure in one is logged and the page is still
rebuilt from the last good outputs of that step."""
import subprocess, sys, pathlib, datetime as dt, time, json
ROOT = pathlib.Path(__file__).resolve().parents[1]
# flash runs right after fabdem (its only dependency) and BEFORE ingest: its few small
# Open-Meteo requests must go out before ingest's 30-year archive pulls use up the free quota.
STEPS = [("fabdem", "build/10_fabdem.py"), ("flash", "build/12_flash.py"),
         ("ingest", "build/01_ingest.py"), ("swalim_archive", "build/05_swalim_archive.py"),
         ("swalim_geonode", "build/08_swalim_geonode.py"), ("stage_model", "build/07_stage_model.py"), ("sar", "build/02b_sar.py"),
         ("exposure", "build/03_exposure.py"), ("season", "build/11_season.py"),
         ("app_data", "build/09_app_data.py"), ("dashboard", "build/04_dashboard.py")]
LIMIT = {"sar": 900, "flash": 900}   # seconds; others 1800
log = {"started": dt.datetime.now(dt.timezone.utc).isoformat(), "steps": {}}
for name, script in STEPS:
    t0 = time.time()
    try:
        r = subprocess.run([sys.executable, script], cwd=ROOT, capture_output=True, text=True, env={**__import__("os").environ, "PYTHONPATH": "src"}, timeout=LIMIT.get(name, 1800))
    except subprocess.TimeoutExpired as ex:   # a stuck source must not hold the whole build; files written so far are kept
        out = lambda b: b.decode(errors="replace") if isinstance(b, bytes) else (b or "")
        r = subprocess.CompletedProcess(script, 1, out(ex.stdout), out(ex.stderr) + f"\nstopped after {LIMIT.get(name, 1800)} s")
    ok = r.returncode == 0
    log["steps"][name] = dict(ok=ok, seconds=round(time.time() - t0), tail=(r.stdout + r.stderr)[-1500:])
    print(f"{'OK ' if ok else 'FAIL'} {name:15s} {round(time.time()-t0)}s", flush=True)
    print("    " + (r.stdout + r.stderr)[-1200:].strip().replace("\n", "\n    "), flush=True)
log["finished"] = dt.datetime.now(dt.timezone.utc).isoformat()
(ROOT / "out/run_log.json").write_text(json.dumps(log, indent=1))
print("page:", ROOT / "out/daadwatch.html", "ok" if log["steps"]["dashboard"]["ok"] else "NOT rebuilt", "| app data", "ok" if log["steps"]["app_data"]["ok"] else "NOT rebuilt")
