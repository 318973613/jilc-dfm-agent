"""Scoped adapter for the legacy CLI, whose source is outside the fix package.

Only the dfm-agent fix subparser is extended. The tier context exists for the
single _fix_board call; direct Python API calls default to all tiers.
"""

import argparse
import sys
from contextvars import ContextVar
from functools import wraps

_active_tier = ContextVar("fix_tier", default="all")


def resolve_tier(tier):
    tier = _active_tier.get() if tier is None else tier
    if tier not in ("all", "limit"):
        raise ValueError("tier must be all or limit")
    return tier


def install_cli_options():
    original = argparse.ArgumentParser.parse_args
    if getattr(original, "_dfm_fix_options", False):
        return

    @wraps(original)
    def parse_args(parser, *args, **kwargs):
        if parser.prog == "python -m dfm_agent":
            for action in parser._actions:
                if not isinstance(action, argparse._SubParsersAction) or "fix" not in action.choices:
                    continue
                fix = action.choices["fix"]
                if "--tier" not in fix._option_string_actions:
                    fix.add_argument(
                        "--tier",
                        choices=["all", "limit"],
                        default="all",
                        help="修复档位；limit 仅修 below_limit，保留推荐级项",
                    )
                cli = sys.modules.get("dfm_agent.cli")
                handler = getattr(cli, "_fix_board", None)
                if handler and not getattr(handler, "_dfm_fix_options", False):

                    @wraps(handler)
                    def fix_board(board, options, _handler=handler):
                        token = _active_tier.set(getattr(options, "tier", "all"))
                        try:
                            return _handler(board, options)
                        finally:
                            _active_tier.reset(token)

                    fix_board._dfm_fix_options = True
                    cli._fix_board = fix_board
        return original(parser, *args, **kwargs)

    parse_args._dfm_fix_options = True
    argparse.ArgumentParser.parse_args = parse_args
