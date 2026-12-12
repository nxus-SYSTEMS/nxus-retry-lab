"""Command-line interface for an owned local retry lab."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from uuid import uuid4

from .contracts import (
    ContractError, EnvironmentError, EnvironmentTimeout, ProtectionMode, RunSpec,
    validate_project_name,
)


class InputError(ValueError):
    """A command line does not meet the lab contract."""


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise InputError(message)


def _parser() -> Parser:
    parser = Parser(prog="retry-lab", description="Observe real message redelivery in a local lab.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("start", "run", "compare", "compare-brokers", "reset"):
        command = commands.add_parser(name)
        command.add_argument("--project", required=True)
        if name == "start":
            command.add_argument("--profile", choices=["broker-comparison"])
        if name == "compare-brokers":
            command.add_argument("--scenario", choices=("inventory", "scheduling"), default="inventory")
            command.add_argument("--output", type=Path, required=True)
        if name in ("run", "compare"):
            command.add_argument("--scenario", choices=["inventory", "scheduling"], required=True)
            command.add_argument("--output", type=Path, required=True)
        if name == "run":
            command.add_argument("--mode", type=ProtectionMode, choices=list(ProtectionMode), required=True)
            command.add_argument("--fault", choices=["postcommit-preack"], default="postcommit-preack")
        if name == "reset":
            command.add_argument("--confirm", required=True)
    report = commands.add_parser("report")
    report.add_argument("--input", type=Path, required=True)
    return parser


def _progress(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _scope(scope) -> None:
    _progress(f"Removing owned project {scope.project} with {len(scope.containers)} containers, "
              f"{len(scope.networks)} networks and {len(scope.volumes)} volumes.")
    for kind in ("containers", "networks", "volumes"):
        names = getattr(scope, kind)
        if names:
            _progress(f"{kind.capitalize()}: {', '.join(names)}")


def main(argv: list[str] | None = None) -> int:
    try:
        args = _parser().parse_args(argv)
        root = Path.cwd()
        if args.command == "report":
            from .trace import read_comparison

            outcome = read_comparison(args.input)
        elif args.command == "start":
            validate_project_name(args.project)
            _progress(f"Checking local ownership and readiness for {args.project}.")
            from .environment import LabEnvironment

            manager = LabEnvironment(root)
            if args.profile:
                lab = manager.start(args.project, profile=args.profile)
            else:
                lab = manager.start(args.project)
            outcome = {"status": "ready", "project": lab.project, "summary": lab.public_summary()}
            if args.profile:
                outcome["profile"] = args.profile
        elif args.command == "reset":
            if args.project != args.confirm:
                raise EnvironmentError("Reset requires an exact project-name confirmation.")
            validate_project_name(args.project)
            _progress(f"Checking local ownership before resetting {args.project}.")
            from .environment import LabEnvironment

            scope = LabEnvironment(root).reset(args.project, args.confirm, on_scope=_scope)
            outcome = {"status": "removed", "project": scope.project}
        elif args.command == "compare-brokers":
            subject = " on" if args.scenario == "inventory" else " scheduling on"
            _progress(f"Comparing RabbitMQ and JetStream{subject} the owned local lab.")
            from .runner import run_broker_comparison

            scenario_options = {"scenario": args.scenario} if args.scenario == "scheduling" else {}
            outcome = run_broker_comparison(args.project, args.output, root=root, progress=_progress, **scenario_options)
        elif args.command == "compare":
            _progress("Comparing two runs against the owned local lab.")
            from .runner import run_comparison

            outcome = run_comparison(args.project, args.scenario, args.output, root=root)
        else:
            _progress("Starting a run against the owned local lab.")
            from .runner import run_to_output

            spec = RunSpec(args.project, uuid4().hex, args.scenario, args.mode, args.fault)
            outcome = run_to_output(spec, args.output, root=root)
        print(json.dumps(outcome, indent=2, sort_keys=True))
        return {"failed": 1, "incomplete": 2}.get(outcome.get("status"), 0)
    except EnvironmentTimeout as error:
        _progress(str(error))
        return 2
    except (InputError, ContractError, EnvironmentError, ValueError) as error:
        _progress(str(error))
        return 1
    except OSError:
        _progress("A local project or output operation could not be completed.")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
