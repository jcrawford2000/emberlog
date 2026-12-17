"""
Compares ways of recovering failed locations against the confirmed answers.

    python locations/score.py --reference /mnt/data/emberlog/eval_location --models qwen3.5:4b qwen3:8b

A pick is right when it lands within MATCH_KM of the confirmed place. "unclear" counts
picks for dispatches whose place couldn't be made out by ear either: nobody knows if they
are right, so treat them as doubtful.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from candidates import Candidate, Finder, is_doubtful, rule_pick
from geo import Geocoder, distance_km
from model_pick import ask

HERE = Path(__file__).resolve().parent
MATCH_KM = 0.15


def is_right(pick: Candidate, answer: dict) -> bool:
    if answer["kind"] != "address":
        return False
    point = answer.get("point")
    if point and distance_km(tuple(point), (pick.lat, pick.lon)) <= MATCH_KM:
        return True
    same_text = pick.address.lower() == answer["address"].split(",")[0].strip().lower()
    # The middle of a long block can be further than MATCH_KM from the house itself.
    return same_text and (not point or distance_km(tuple(point), (pick.lat, pick.lon)) <= 1.0)


def outcome(pick: Candidate | None, answer: dict) -> str:
    if pick is None:
        return "no pick"
    if answer["kind"] != "address":
        return "unclear"
    return "right" if is_right(pick, answer) else "wrong"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument("--testset", type=Path, default=HERE / "testset.json")
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--models", nargs="*", default=[])
    parser.add_argument("--show-wrong", action="store_true")
    args = parser.parse_args()

    items = [i for i in json.loads(args.testset.read_text())["items"] if i["answer"]]
    geocoder = Geocoder(args.reference / "geocoder_cache.json")
    finder = Finder(args.reference, geocoder)
    with_stations = {i["id"]: finder.find(i) for i in items}
    history_only = {i["id"]: finder.find(i, use_stations=False) for i in items}
    geocoder.save()

    def rules(item, found):
        return rule_pick(found)

    def model_alone(model):
        return lambda item, found: ask(model, item, found).candidate

    def rules_then_model(model):
        return lambda item, found: rule_pick(found) or ask(model, item, found).candidate

    def model_confirms(model):
        def choose(item, found):
            pick = rule_pick(found)
            if pick and is_doubtful(pick) and ask(model, item, found).candidate != pick:
                return None
            return pick

        return choose

    setups = [("rules", rules, with_stations), ("rules, no station data", rules, history_only)]
    for model in args.models:
        setups += [
            (f"{model} alone", model_alone(model), with_stations),
            (f"rules, {model} confirms doubtful", model_confirms(model), with_stations),
            (f"rules, then {model}", rules_then_model(model), with_stations),
            (f"rules, then {model}, no station data", rules_then_model(model), history_only),
        ]

    placed = [i for i in items if i["answer"]["kind"] == "address"]
    listed = sum(any(is_right(c, i["answer"]) for c in with_stations[i["id"]]) for i in placed)
    print(f"{len(items)} answered, {len(placed)} with a known place, {listed} of those in our list\n")
    print(f"{'':48}{'right':>7}{'wrong':>7}{'unclear':>12}{'no pick':>9}")
    for name, choose, found in setups:
        counts, wrong = Counter(), []
        for item in items:
            pick = choose(item, found[item["id"]])
            result = outcome(pick, item["answer"])
            counts[result] += 1
            if result == "wrong":
                wrong.append((item["address"], pick.address, item["answer"].get("address", item["answer"]["kind"])))
        print(f"{name:48}{counts['right']:>7}{counts['wrong']:>7}{counts['unclear']:>12}{counts['no pick']:>9}")
        if args.show_wrong:
            for heard, picked, truth in wrong:
                print(f"    {heard} -> {picked}   (really {truth})")


if __name__ == "__main__":
    main()
