# Location recovery tests

Measures how well we can recover the location of a dispatch whose address the geocoder didn't
recognise. The plan built on the results is in `docs/LOCATION_RECOVERY.md`.

Stdlib only. `--reference` is a folder outside git, `/mnt/data/emberlog/eval_location` on
Tortuga, which holds the street, station and unit data, audio clips and lookup caches.
**The test set itself is not in git**: it pairs real addresses with medical complaints. A copy
of the answered one is in that folder.

| File | Role |
|---|---|
| `build_reference.py` | Builds the street, station and unit data from downloaded files |
| `build_testset.py` | Draws failed dispatches and their audio; `--refresh` redoes the suggestions only |
| `label_server.py`, `label.html` | Local page for confirming the true location by ear |
| `candidates.py`, `geo.py` | Finds real addresses that sound alike nearby, and the rules that pick one |
| `model_pick.py`, `instructions.md` | Asks a local Ollama model to pick |
| `score.py` | Compares the setups against the confirmed answers |

```bash
cd packages/eval
python locations/label_server.py --reference /mnt/data/emberlog/eval_location   # port 8766
python locations/score.py --reference /mnt/data/emberlog/eval_location --models qwen3.5:4b
python -m unittest discover -s locations
```

- Never put examples from the test set in `instructions.md`: the model would be given answers.
- Stop `label_server.py` before `--refresh`; it keeps its own copy of the test set.
- The answers are truth. Don't edit them to improve a number.
