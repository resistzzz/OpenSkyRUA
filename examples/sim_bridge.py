#!/usr/bin/env python3
"""Run the built-in simulator as an external bridge process.

This doubles as a reference implementation of the bridge protocol and lets you
exercise the external-process path without any hardware::

    rualite run "Pick up the red cube and place it in the drop zone." \
        --provider demo --robot-cmd "python examples/sim_bridge.py" --live

Protocol lines go to stdout; this script prints nothing else there.
"""

from __future__ import annotations

import argparse
import json
import sys

from rua_lite.adapters import SimAdapter
from rua_lite.sim import get_scene


def main() -> int:
    parser = argparse.ArgumentParser(description="OpenSkyRUA simulator bridge (JSONL protocol)")
    parser.add_argument("--scene", default="tabletop", help="built-in scene name or path to a world JSON file")
    parser.add_argument("--no-render", action="store_true", help="do not include camera images in observations")
    args = parser.parse_args()

    robot = SimAdapter(get_scene(args.scene), render=not args.no_render)
    try:
        for line in sys.stdin:
            if not line.strip():
                continue
            request_id = None
            try:
                request = json.loads(line)
                if not isinstance(request, dict):
                    raise ValueError("request must be a JSON object")
                request_id = request.get("id")
                method = request.get("method")
                params = request.get("params") or {}
                if method == "describe":
                    result = robot.describe().to_dict()
                elif method == "observe":
                    result = robot.observe().to_dict()
                elif method == "act":
                    command = params.get("command")
                    arguments = params.get("args") or {}
                    if not isinstance(command, str) or not isinstance(arguments, dict):
                        raise ValueError("act params need a command string and an args object")
                    result = robot.act(command, arguments).to_dict()
                elif method == "close":
                    print(json.dumps({"id": request_id, "result": {"closed": True}}), flush=True)
                    break
                else:
                    raise ValueError(f"unknown method: {method!r}")
                response = {"id": request_id, "result": result}
            except Exception as exc:  # report failures in-band, never on stdout protocol lines
                response = {"id": request_id, "error": f"{type(exc).__name__}: {exc}"}
            print(json.dumps(response, ensure_ascii=False), flush=True)
    except KeyboardInterrupt:
        return 130
    finally:
        robot.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
