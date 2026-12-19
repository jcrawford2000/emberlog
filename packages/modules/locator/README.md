# Emberlog locator

Works out where a dispatch most likely is when the county geocoder couldn't place its
address, usually because speech recognition misheard the street ("Isart Rd" for Dysart Rd).
The plan and the measurements behind it are in draft PR
https://github.com/jcrawford2000/emberlog/pull/73 (with the test tools, kept off `main`).

A wrong pin is worse than no pin, so it only picks when one real address clearly stands out:

1. Lists real addresses near the dispatched units that sound like what was heard
   (Census streets, checked against the county geocoder; fire stations; where each unit
   has worked before).
2. Rules pick one only if it clearly stands out.
3. If the sound match is only fair, the model (Qwen3.5 4B through Ollama) must pick the
   same one. If it doesn't, or can't be asked, there is no pick.

Stdlib only. Runs on Tortuga, next to the transcriber and Ollama.

## Modes

- **trial** (default): every decision is appended to `decisions.jsonl` in the data folder,
  and nothing is sent.
- **live**: a pick is also sent with `PUT /api/v1/incidents/{id}/location`, which marks the
  incident `inferred`, using the API's write key from `LOCATOR_API_KEY`. Turn this on only after 50 fresh trial picks have been confirmed by ear
  and at least 45 are right (plan step 6).

Each line of `decisions.jsonl` has the incident, the `reason` (`rules`, `rules_and_model`,
`no_unit_location`, `no_candidates`, `no_clear_pick`, `model_disagreed`, `model_unavailable`),
the `pick`, what the model chose, the top candidates and, in live mode, the API's answer.
An incident in the file is never decided again, also after a restart.

## Files

| Where | What |
|---|---|
| `LOCATOR_DATA_DIR` (default `/mnt/data/emberlog/locator`) | `streets.json`, `unit_areas.json` (built below), `geocoder_cache.json`, `decisions.jsonl` |
| `transcriber/regions/phoenix-regional/` | `fire_stations.json`, `locator_instructions.md` (region data, in git) |

Build the street and unit data (street data is about 20 MB and stays out of git). Download
the Census TIGER/Line ADDRFEAT files for Maricopa (04013) and Pinal (04021) and unzip them:

```bash
python3 -m emberlog_locator.build_reference \
  --streets tl_2025_04013_addrfeat.shp tl_2025_04021_addrfeat.shp \
  --api "$LOCATOR_API_URL" --days 30 --out /mnt/data/emberlog/locator
```

Unit areas are learned only from incidents the geocoder placed, never from inferred ones.
Rebuild them now and then; stations and streets change rarely.

## Run

```bash
cp .env.example ~/.config/emberlog/locator.env   # then set LOCATOR_API_URL
cp deploy/emberlog-locator.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now emberlog-locator
journalctl --user -u emberlog-locator -f
```

If the API, Ollama or the county geocoder is down, the locator retries or skips: nothing else
in Emberlog waits on it. After a restart or a dropped connection it goes back over the last
`LOCATOR_SWEEP_HOURS` (default 2) for incidents it missed.

## Tests

```bash
python3 -m unittest discover -s tests -t .
```

- Never put examples from the location test set in `locator_instructions.md`: the model
  would be handed answers.
- Changing the rules or thresholds in `candidates.py` changes what was measured. Re-score
  against the confirmed answers before such a change goes live.
