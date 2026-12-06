"""Conduct a blinded manual export/checklist session and retain event-level decisions."""
import argparse
import csv
import hashlib
import json
import time
from pathlib import Path

from phase0.replay import BENCH, DEV, RUNNER, catalog, digest, read, snapshot


def required(prompt):
    while True:
        answer = input(prompt+" > ").strip()
        if answer:
            return answer


def rotation_schedule(paths, rotation):
    order = sorted(paths, key=lambda tid:hashlib.sha256(("phase9-study/"+tid).encode()).digest())
    methods = ("manual", "fixed", "hosted")
    return [(tid, methods[(i+rotation)%3]) for i, tid in enumerate(order)]


def write_worksheet(output, paths, schedule, participant):
    """Facilitator-only assignments. Observation fields stay blank until a clerk acts."""
    columns = ("participant", "position", "condition", "thread", "event", "observed", "scope", "evidence",
               "action", "figures", "disposition", "edits", "retries", "fallback", "follow_ups",
               "active_seconds", "simulated_wait_seconds", "administrative_seconds")
    with output.open("x", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        for position, (tid, condition) in enumerate(schedule, 1):
            for event in read(paths[tid])["events"]:
                writer.writerow(dict(participant=participant, position=position, condition=condition,
                                     thread=tid, event=event["seq"]))


def session(thread, rows, out, participant, condition):
    for seq, event in enumerate(thread["events"], 1):
        wait_start = time.monotonic()
        input("Press Enter when ready to release the next message. ")
        release_wait = round(time.monotonic()-wait_start,3)
        prefix = snapshot(thread, rows, seq)
        start = time.monotonic()
        print(json.dumps(prefix, indent=2, ensure_ascii=False))
        answer = {field:required(question) for field,question in (
            ("scope","Which invoice, line and issue categories apply?"),
            ("evidence","Which exact source versions did you inspect?"),
            ("action","What should happen next, who owns it, and why?"),
            ("figures","Record applicable quantities, amounts, balance and reminders, or none"),
            ("disposition","What is completed, open or awaiting evidence?"),
            ("interventions","Record searches, edits, retries, approvals and follow-ups, or none"))}
        elapsed = round(time.monotonic()-start,3)
        out.write(json.dumps(dict(participant=participant,condition=condition,thread=thread["thread_id"],
            event=seq,message=event["message_id"],release_wait_seconds=release_wait,active_seconds=elapsed,**answer))+"\n")
        out.flush()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite",choices=("development","benchmark"))
    parser.add_argument("participant",help="Anonymous participant code")
    parser.add_argument("output",type=Path)
    parser.add_argument("--rotation",type=int,choices=range(3),help="Assign one of three clerk rotations")
    parser.add_argument("--worksheet",action="store_true",help="Prepare a blank facilitator CSV for all three methods")
    parser.add_argument("threads",nargs="*",help="Facilitator-assigned unseen threads in counterbalanced order")
    args = parser.parse_args()
    root = DEV if args.suite=="development" else BENCH
    folder = DEV if root==DEV else RUNNER
    manifest=read(root/"manifest.json")
    for name, expected in manifest["files" if folder==DEV else "inputs"].items():
        if digest(root/name)!=expected:
            parser.error("Input integrity check failed")
    paths = {p.stem:p for p in (folder/"threads").glob("*.json")}
    schedule = None
    if args.rotation is not None:
        if args.threads or folder==DEV:
            parser.error("Rotation applies to the full benchmark")
        # Each clerk sees a thread once. Across three clerks it receives each method.
        schedule = rotation_schedule(paths, args.rotation)
        args.threads = [tid for tid,method in schedule if method=="manual"]
    if args.worksheet:
        if schedule is None:
            parser.error("Choose a benchmark rotation for the worksheet")
        write_worksheet(args.output, paths, schedule, args.participant)
        return
    if not args.threads:
        parser.error("Choose a rotation or provide distinct thread IDs")
    if len(set(args.threads))!=len(args.threads) or not set(args.threads)<=paths.keys():
        parser.error("Provide distinct available thread IDs")
    rows=catalog(folder)
    with args.output.open("x",encoding="utf8") as out:
        out.write(json.dumps(dict(suite=args.suite,method="manual",participant=args.participant,
                                  order=args.threads,cross_method_schedule=schedule,manifest=digest(root/"manifest.json")))+"\n")
        out.flush()
        for tid in args.threads:
            session(read(paths[tid]),rows,out,args.participant,"manual")


if __name__=="__main__":
    main()
