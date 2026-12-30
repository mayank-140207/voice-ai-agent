import sys, json, pathlib
from langgraph.types import Command
import db
from agent import build

OK = lambda place, slot="": f"Cooling problem, near {place}. {slot}"
# visit_id, key presses, speech
DAY = [(1,["1"],OK("SBI Bank")), (2,["2"],""), (3,["3"],OK("Hanuman Mandir","4 to 6 pm please")),
 (4,["1"],"Machine chal nahi rahi, landmark City Mall ke paas"), (5,[None],""),
 (6,["7","1"],OK("Bus Stand")), (7,["2"],""), (8,["1"],OK("Post Office")),
 (9,["1"],"Actually, I will not be home"), (10,["1"],OK("Water Tank")),
 # waiting list runs last, so it fills only free capacity
 (11,["1"],OK("Metro Gate")), (12,["1"],OK("Park")), (13,[None],""), (14,["1"],OK("Clock Tower"))]

# case no: (visit_id, keys, speech)
CASES = {1:(4,["7","7","7"],""), 2:(4,[None],""), 3:(4,["1"],"Actually, I will not be home"),
 4:(4,["1"],"Fan is noisy, near Park. Come sometime after lunch, maybe"),
 5:(4,["3"],"Not cooling, near Park. I want 9 to 11"),
 6:(4,["1"],"There is a burning smell from the appliance"),
 7:(4,["1"],"Not cooling, near Park. How much will the repair cost?"),
 8:(4,["1"],"Do not call me again")}

def run(graph, vid, keys, says, thread):
    cfg = {"configurable": {"thread_id": thread}, "run_name": f"visit-{thread}"}
    out = graph.invoke({"visit_id": vid, "keys": keys, "says": says}, cfg)
    return cfg, out

if __name__ == "__main__":
    graph = build()
    if sys.argv[1:] == ["cases"]:
        rows = ["| Case | Action | Reason |", "|---|---|---|"]
        for n, (vid, keys, says) in CASES.items():
            db.reset()
            run(graph, vid, keys, says, f"case-{n}")
            logs = list(db.mongo.decisions.find().sort("at"))
            rows.append(f"| {n} | {logs[-1]['action']} | {logs[-1]['reason']} |")
        pathlib.Path("RESULTS.md").write_text("\n".join(rows) + "\n")
        print("\n".join(rows))
    else:
        db.reset()
        pending = []
        for vid, keys, says in DAY:
            cfg, out = run(graph, vid, keys, says, f"day-{vid}")
            if "__interrupt__" in out:
                pending.append(cfg)
        print("\nSCHEDULE")
        for row in db.pg.execute(pathlib.Path("queries.sql").read_text()):
            print(" ", row)
        print("\nSENT TO HUMAN")
        for doc in db.mongo.decisions.find({"sent_to_human": True}, {"_id": 0, "at": 0}):
            print(" ", json.dumps(doc))
        print("\nSAVED DOCUMENT:", db.mongo.extractions.find_one({}, {"_id": 0}))
        if "--review" in sys.argv:
            for cfg in pending:
                note = input(f"{cfg['run_name']} resolution note: ")
                graph.invoke(Command(resume=note), cfg)
