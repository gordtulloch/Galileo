# Soak test

Runs the real Galileo desktop for hours against INDI simulators and PHD2, driving every screen, sessions,
remote-control operations, safety stops and the Library. Results of past runs are in
[`docs/Soak Test.md`](../../docs/Soak%20Test.md). Windows only (it reads process resource counts through the Win32 API).

It is not part of `pytest`: it needs a display, a simulator server and hours to run.

## What it needs

- An INDI server running the simulators: CCD, guide camera, telescope, filter wheel, focuser, rotator, roll-off
  roof, light panel and weather.
- PHD2 on the same or another computer, using the simulator camera and mount, and calibrated.
- In your Galileo configuration, an Observatory with one Pier whose equipment is those simulators.

Run it from the project's virtual environment.

## Running it

```powershell
$env:SOAK_HOST = "my-indi-computer"      # default: localhost
python scripts/soak/preflight.py         # are the simulators and PHD2 there? (--stop-phd2 stops PHD2 first)
python scripts/soak/prep.py              # build a throw-away copy of your configuration
python scripts/soak/phdlisten.py         # optional, in a second terminal: log PHD2's events
python scripts/soak/harness.py 8         # hours; leave the Galileo window alone
```

Afterwards:

```powershell
python scripts/soak/stats.py             # sessions, resources, stalls, stop times, log messages
python scripts/soak/summ.py              # failed steps and notable events
python scripts/soak/verify.py            # image files written since the run began
```

For a short check, set `SOAK_ONLY` to the blocks to run once each, for example `tour,solve`, and give a duration
under 1 hour. The block names are in `scenario()` in `driver.py`. Run `prep.py` again before each run.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `SOAK_HOST` | `localhost` | Computer running INDI and PHD2 |
| `SOAK_INDI_PORT` | `7624` | INDI server port |
| `SOAK_PHD2_HOST`, `SOAK_PHD2_PORT` | `SOAK_HOST`, `4400` | PHD2, if elsewhere |
| `SOAK_OBSERVATORY`, `SOAK_PIER` | `INDI Test`, `INDI Pier` | The simulator Observatory and Pier |
| `SOAK_DIR` | `%TEMP%\\galileo-soak` | Where the throw-away configuration and results go |

## Safety of your own setup

`prep.py` copies your configuration and database into `SOAK_DIR` and removes every other Observatory, Pier,
Connect Link peer and Library record from the copy; your own are only read. Captured frames are built in memory and
discarded. The copy still contains your settings, so do not share it. `prep.py` deletes `SOAK_DIR\\run`, so copy
results you want to keep before the next run.

The harness sends commands to the devices on the simulator Pier: it slews, parks, opens and closes the roof and
raises the simulated wind. Do not point it at real equipment.
