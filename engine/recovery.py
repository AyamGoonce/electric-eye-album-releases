"""Inspect verified backend recovery generations and optionally repair CURRENT."""
import argparse
import json

from engine.checkpoint import recover_latest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint-root", required=True)
    parser.add_argument("--repair-current", action="store_true")
    args = parser.parse_args(argv)
    recovered = recover_latest(args.checkpoint_root,
                               repair_pointer=args.repair_current)
    if recovered is None:
        print(json.dumps({"status": "no_valid_generation"}, sort_keys=True))
        return 1
    print(json.dumps({"status": "recovered" if args.repair_current else "available",
                      "generation": recovered["generation"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
