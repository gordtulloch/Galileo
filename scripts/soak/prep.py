# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Build an isolated copy of the Galileo configuration for the soak test."""
import json
import os
import shutil
import sqlite3
import sys
from pathlib import Path

from settings import HOST, INDI, OBSERVATORY, PHD2, REPO, RUN

REAL = Path(os.environ["APPDATA"]) / "Galileo"
DATA = RUN / "appdata" / "Galileo"

if RUN.exists():
    shutil.rmtree(RUN)
for d in (DATA, RUN / "tmp", RUN / "repo", RUN / "incoming", RUN / "synth", RUN / "out"):
    d.mkdir(parents=True, exist_ok=True)

for name in ("plugins", "skyshot", "cache", "vstarget"):
    if (REAL / name).exists():
        shutil.copytree(REAL / name, DATA / name)

src = sqlite3.connect(f"file:{REAL.as_posix()}/galileo.db?mode=ro", uri=True)
db = sqlite3.connect(DATA / "galileo.db")
src.backup(db)
src.close()

q = db.execute
found = q("select id from observatories where name=?", (OBSERVATORY,)).fetchone()
if found is None:
    sys.exit(f"No observatory called {OBSERVATORY!r} in your configuration. See README.md.")
OBS_ID = found[0]
# Keep only the simulator observatory, so that nothing real can be connected or commanded.
others = [r[0] for r in q("select id from piers where observatory_id != ?", (OBS_ID,))]
for table in ("device_configs", "optical_tubes", "autofocus_settings", "solver_settings"):
    for pier_id in others:
        q(f"delete from {table} where pier_id=?", (pier_id,))
q("delete from piers where observatory_id != ?", (OBS_ID,))
q("delete from observatories where id != ?", (OBS_ID,))
q("delete from link_peers")
q("delete from link_audit")
q("update solver_settings set nova_api_key=NULL")
for t in ("fitsfile", "fitssession", "Masters", "safety_events"):
    q(f'delete from "{t}"')


def put(ns, key, value):
    q("delete from app_settings where namespace=? and key=? and scope=''", (ns, key))
    q("insert into app_settings(namespace,key,scope,value,modified,rev,dirty,base_rev) values(?,?,'',?,0,0,0,0)",
      (ns, key, json.dumps(value)))


put("library", "repo", str(RUN / "repo") + "/")
put("library", "source", str(RUN / "incoming") + "/")
put("library", "temp_folder", str(RUN / "tmp"))
for k in ("bucket_url", "auth_file_path", "fits_viewer_path", "sftp_username", "sftp_key_path", "celestron_hostname"):
    put("library", k, "")
put("library", "refresh_on_startup", "False")
put("imaging", "upload_mode", "download")
put("connect_link", "bind_host", "127.0.0.1")
put("connect_link", "advertise", False)
put("connect_link", "port", 18765)
put("engine", "last_observatory", OBSERVATORY)
for scope in ("", str(OBS_ID), OBSERVATORY):
    q("delete from app_settings where namespace='safety' and key='stable_s' and scope=?", (scope,))
    q("insert into app_settings(namespace,key,scope,value,modified,rev,dirty,base_rev) values('safety','stable_s',?,'300.0',0,0,0,0)", (scope,))
db.commit()
db.close()

# Records that are easier to write through Galileo's own API.
os.environ["APPDATA"] = str(RUN / "appdata")
sys.path.insert(0, str(REPO))
from galileo import platform as gp  # noqa: E402

assert str(gp.get_data_dir()).startswith(str(RUN)), gp.get_data_dir()
from galileo.library.database import init_db  # noqa: E402

init_db()
from galileo import observatory as ob  # noqa: E402
from galileo.safety import WeatherSafetyRule  # noqa: E402

obs = ob.list_observatories()[0]
pier = ob.list_piers(obs)[0]
ob.save_device_config(pier, "guider", "PHD2", *PHD2, device_name="PHD2")
ob.save_safety_device_config(obs, "weather", "INDI", HOST, INDI[1], device_name="Weather Simulator")
ob.save_weather_safety_rule(obs, WeatherSafetyRule("wind_speed", label="Wind", unit="kph", safety_related=True,
                                                   operator=">=", threshold=30.0, action="stop"))
print("prepared", obs.name, pier.name, [o.name for o in ob.list_observatories()])
