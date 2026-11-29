"""命令行入口：python -m app.tools <command>。

    py -3.12 -m app.tools place "西湖"
    py -3.12 -m app.tools route "上海" "杭州" driving
    py -3.12 -m app.tools attractions "杭州" "西湖"
    py -3.12 -m app.tools dining "杭州" "本帮菜"
    py -3.12 -m app.tools accommodations "杭州" "西湖"
"""

from __future__ import annotations

import argparse

from pydantic import BaseModel

from .place import lookup_place
from .poi import search_accommodations, search_attractions, search_dining
from .route import lookup_route


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="python -m app.tools",
        description="Tavily 地点查询 + 高德路线查询 + 分类搜索 + 景点推荐。",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    place = sub.add_parser("place", help="地点查询")
    place.add_argument("name", help="城市或景点名称，例如：西湖。")

    route = sub.add_parser("route", help="路线查询")
    route.add_argument("origin", help="起点名称或 经度,纬度。")
    route.add_argument("destination", help="终点名称或 经度,纬度。")
    route.add_argument(
        "mode",
        nargs="?",
        default="driving",
        choices=["driving", "bus"],
        help="driving 或 bus，默认 driving。",
    )

    for name, help_text in (
        ("attractions", "景点搜索"),
        ("dining", "餐饮搜索"),
        ("accommodations", "住宿搜索"),
    ):
        search = sub.add_parser(name, help=help_text)
        search.add_argument("city", help="城市名称，例如：杭州。")
        search.add_argument("keyword", nargs="?", default=None, help="可选关键词。")
        search.add_argument("--limit", type=int, default=10, help="条数上限，默认 10。")

    args = parser.parse_args()
    try:
        if args.command == "place":
            info: BaseModel = lookup_place(args.name)
        elif args.command == "route":
            info = lookup_route(args.origin, args.destination, args.mode)
        elif args.command == "attractions":
            info = search_attractions(args.city, args.keyword, args.limit)
        elif args.command == "dining":
            info = search_dining(args.city, args.keyword, args.limit)
        else:
            info = search_accommodations(args.city, args.keyword, args.limit)
    except Exception as exc:
        parser.exit(2, f"{exc}\n")
    print(info.model_dump_json(indent=2))
