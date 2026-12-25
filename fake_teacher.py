"""Stands in for teacher.py, which needs PyTorch and a big download. It repeats what it was asked."""

import json
import sys
import time

for line in sys.stdin:
    request = json.loads(line)
    replies = [{"done": True}]
    if "examples" in request:
        about = json.dumps({"__metadata__": request["about"]}).encode()
        for percent in range(0, 65, 5):
            print(json.dumps({"progress": percent}), flush=True)
        if request["examples"][0][0] == "slow":
            time.sleep(60)
        with open(request["file"], "wb") as file:
            file.write(len(about).to_bytes(8, "little") + about)
    else:
        said = request["messages"][-1]["content"]
        if said == "crash":
            sys.exit(1)
        if said == "problem":
            replies = [{"problem": "It broke.", "hint": "Fix it."}]
        else:
            replies = [{"piece": f"{len(request['messages'])} "}, {"piece": said}, *replies]
    for reply in replies:
        print(json.dumps(reply), flush=True)
