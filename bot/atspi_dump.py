"""Dump the AT-SPI tree of WeChat (or list all accessible apps).

    python3 /opt/bot/atspi_dump.py --apps
    python3 /opt/bot/atspi_dump.py                # whole WeChat tree
    python3 /opt/bot/atspi_dump.py --visible --depth 30 --text
"""

from __future__ import annotations

import argparse
import sys

sys.path.insert(0, "/opt/bot")
import wxlinux as wx  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--apps", action="store_true", help="only list apps on the AT-SPI bus")
    p.add_argument("--depth", type=int, default=60)
    p.add_argument("--max-nodes", type=int, default=20000)
    p.add_argument("--visible", action="store_true", help="skip nodes not in the 'showing' state")
    p.add_argument("--text", action="store_true", help="also print Text-interface content")
    p.add_argument("--states", action="store_true")
    args = p.parse_args()

    if args.apps:
        for app in wx.list_apps():
            print(f"{app.name!r} pid={app.acc.get_process_id()} children={app.acc.get_child_count()}")
        return 0

    app = wx.find_app()
    count = 0
    for n in wx.walk(app, max_depth=args.depth, max_nodes=args.max_nodes, visible_only=args.visible):
        count += 1
        line = "  " * n.depth + str(n)
        if args.text:
            t = n.text()
            if t and t != n.name:
                line += f" text={t[:80]!r}"
        if args.states:
            line += " {" + ",".join(n.states()) + "}"
        print(line)
    print(f"# {count} nodes", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
