"""Command line.

python -m voice_orchestrator.cli leads-import --tenant client-a --file leads.xlsx
"""

import argparse
import asyncio
import getpass
import json
import os
import sys
from pathlib import Path

from voice_orchestrator.connectors.lead_import import import_lead_file
from voice_orchestrator.connectors.tabular import LeadFileError
from voice_orchestrator.db import make_engine
from voice_orchestrator.settings import get_settings
from voice_orchestrator.tenants import PackNotFoundError, TenantNotFoundError
from voice_orchestrator.users import Role, create_user


async def _leads_import(tenant: str, filename: str, data: bytes, pack: str | None) -> int:
    settings = get_settings()
    engine = make_engine(settings.database_url)
    try:
        report = await import_lead_file(
            engine,
            tenants_dir=Path(settings.tenants_dir),
            packs_dir=Path(settings.packs_dir),
            tenant_id=tenant,
            filename=filename,
            data=data,
            pack_id=pack,
        )
    except (LeadFileError, TenantNotFoundError, PackNotFoundError) as exc:
        print(f"import failed: {exc}", file=sys.stderr)
        return 1
    finally:
        await engine.dispose()
    print(json.dumps(report.model_dump(mode="json"), indent=2))
    return 0


async def _user_create(email: str, name: str, role: Role, tenants: list[str], password: str) -> int:
    engine = make_engine(get_settings().database_url)
    try:
        uid = await create_user(
            engine, email=email, name=name, password=password, role=role, tenants=tenants
        )
    except ValueError as exc:
        print(f"user-create failed: {exc}", file=sys.stderr)
        return 1
    finally:
        await engine.dispose()
    print(f"user {email} ({role}) saved: {uid}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="voice_orchestrator.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    imp = sub.add_parser("leads-import", help="screen and import a .csv/.xlsx lead file")
    imp.add_argument("--tenant", required=True)
    imp.add_argument("--file", required=True, type=Path)
    imp.add_argument("--pack", default=None)
    usr = sub.add_parser("user-create", help="create or update a console user")
    usr.add_argument("--email", required=True)
    usr.add_argument("--name", required=True)
    usr.add_argument("--role", choices=["admin", "viewer"], default="admin")
    usr.add_argument("--tenants", default="", help="comma-separated tenant ids (viewers)")
    args = parser.parse_args(argv)
    if args.command == "user-create":
        # PASSWORD env var for scripts; otherwise prompt without echo.
        password = os.environ.get("PASSWORD") or getpass.getpass("Password (min 10 chars): ")
        tenants = [t.strip() for t in args.tenants.split(",") if t.strip()]
        return asyncio.run(_user_create(args.email, args.name, args.role, tenants, password))
    if args.command == "leads-import":
        path: Path = args.file
        return asyncio.run(_leads_import(args.tenant, path.name, path.read_bytes(), args.pack))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
