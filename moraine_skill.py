"""Discover versioned official SDK skills and bounded reference material."""
import argparse
import json
from pathlib import Path
import re
import sys

from moraine_version import VERSION
from moraine_release import ALLOWED, read_file

ROOT = Path(__file__).resolve().parent
MANIFEST = "skills/moraine/manifest.json"
SKILL = "skills/moraine/SKILL.md"
MAX_REFERENCE = 180000
ID = re.compile(r"[a-z][a-z0-9-]{0,63}\Z")


def specification(root=ROOT):
    data = json.loads(read_file(root, MANIFEST, 32768))
    if (not isinstance(data, dict) or data.get("format") != 1 or data.get("id") != "moraine" or
            data.get("skill") != SKILL or not isinstance(data.get("topics"), list) or
            not isinstance(data.get("commands"), list) or not isinstance(data.get("checks"), dict)):
        raise ValueError("invalid SDK skill manifest")
    topics = data["topics"]
    if not 1 <= len(topics) <= 32:
        raise ValueError("invalid SDK skill topic count")
    ids = set()
    for topic in topics:
        if (not isinstance(topic, dict) or not isinstance(topic.get("id"), str) or
                not ID.fullmatch(topic["id"]) or topic["id"] in ids or
                not isinstance(topic.get("path"), str) or topic["path"] not in ALLOWED or
                Path(topic["path"]).suffix not in (".md", ".zh", ".mor") or
                not isinstance(topic.get("terms"), list) or len(topic["terms"]) > 60 or not all(isinstance(t, str) and
                1 <= len(t) <= 60 for t in topic["terms"]) or type(topic.get("default")) is not bool):
            raise ValueError("invalid SDK skill topic")
        ids.add(topic["id"])
    commands = data["commands"]
    if not 1 <= len(commands) <= 32:
        raise ValueError("invalid SDK skill command count")
    ids = set()
    for command in commands:
        if (not isinstance(command, dict) or not isinstance(command.get("id"), str) or
                not ID.fullmatch(command["id"]) or command["id"] in ids or
                command.get("effect") not in ("read", "write", "execute") or
                not isinstance(command.get("description"), str) or len(command["description"])>300 or
                not isinstance(command.get("argv"), list) or not 1 <= len(command["argv"]) <= 20 or
                not all(isinstance(a, str) and 1 <= len(a) <= 150 for a in command["argv"])):
            raise ValueError("invalid SDK skill command")
        ids.add(command["id"])
    if set(data["checks"]) != {"chinese", "native"} or not all(
            isinstance(value, str) and value in ids for value in data["checks"].values()):
        raise ValueError("unknown SDK skill check")
    for key, command_id in data["checks"].items():
        check=next(cmd for cmd in commands if cmd["id"]==command_id)
        if check["effect"]!="read":
            raise ValueError("SDK skill checks must be read-only: "+key)
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(prog="moraine skill", description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    listing = actions.add_parser("list")
    listing.add_argument("--json", action="store_true")
    show = actions.add_parser("show")
    show.add_argument("--json", action="store_true")
    read = actions.add_parser("read", help="read a bounded passage from an official topic")
    read.add_argument("topic")
    read.add_argument("--start", type=int, default=1)
    read.add_argument("--lines", type=int, default=120)
    args = parser.parse_args(argv)
    try:
        data = specification()
        if args.action == "list":
            result = {"sdkVersion": VERSION, "skills": [{"id": data["id"], "name": data["name"]}]}
            print(json.dumps(result, ensure_ascii=False) if args.json else f"{data['id']} · {data['name']} · SDK {VERSION}")
        elif args.action == "show":
            skill = read_file(ROOT, SKILL, 32768).decode("utf-8")
            if args.json:
                print(json.dumps({**data, "sdkVersion": VERSION, "content": skill}, ensure_ascii=False))
            else:
                print(f"Moraine SDK {VERSION}\n\n{skill}\n主题：")
                for topic in data["topics"]:
                    print(f"{topic['id']} · {topic['path']}")
        else:
            if args.start < 1 or not 1 <= args.lines <= 300:
                raise ValueError("start must be >= 1; lines must be 1..300")
            topic = next((t for t in data["topics"] if t["id"] == args.topic), None)
            if not topic:
                raise ValueError("unknown official SDK skill topic; use moraine skill show")
            lines = read_file(ROOT, topic["path"], MAX_REFERENCE).decode("utf-8").splitlines()
            if args.start > len(lines):
                raise ValueError("start exceeds topic length")
            end = min(len(lines), args.start + args.lines - 1)
            print(f"SDK {VERSION} · {topic['path']} · {args.start}-{end}/{len(lines)}")
            for number, line in enumerate(lines[args.start - 1:end], args.start):
                print(f"{number}: {line}")
        return 0
    except (OSError, UnicodeError, ValueError, TypeError, KeyError) as error:
        print(f"moraine skill: {error}", file=sys.stderr)
        return 1
