"""Explicit, development-only demo ruleset seeding and verification command."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import create_database_engine, create_session_factory
from app.engines.evaluator import DEFAULT_RULES
from app.models import Ruleset
from app.models.base import utc_now

DEMO_RULESET_NAME = "voiceguard-demo"
DEMO_RULESET_MARKER = "voiceguard-demo-v1"
DEMO_RULE_IDS = tuple(rule.metadata.rule_id for rule in DEFAULT_RULES)
ALLOWED_ENVIRONMENTS = {"development", "dev", "test", "demo"}


@dataclass(frozen=True)
class SeedResult:
    ruleset_id: str
    version: int
    created: bool
    verified: bool


def seed_demo_ruleset(session: Session) -> SeedResult:
    marked = session.scalars(
        select(Ruleset).where(Ruleset.status == "published")
    ).all()
    for ruleset in marked:
        rules_json: Any = ruleset.rules_json or {}
        if isinstance(rules_json, dict) and rules_json.get("seed_marker") == DEMO_RULESET_MARKER:
            rules_list = tuple(rules_json.get("enabled_rule_ids", ()))
            return SeedResult(str(ruleset.id), ruleset.version, False, rules_list == DEMO_RULE_IDS)

    max_version = session.scalar(
        select(func.max(Ruleset.version)).where(Ruleset.name == DEMO_RULESET_NAME)
    ) or 0
    ruleset = Ruleset(
        name=DEMO_RULESET_NAME,
        version=max_version + 1,
        status="published",
        published_at=utc_now(),
        rules_json={
            "seed_marker": DEMO_RULESET_MARKER,
            "applicable_categories": [],
            "enabled_rule_ids": list(DEMO_RULE_IDS),
            "engine_policy": {},
        },
    )
    session.add(ruleset)
    session.commit()
    session.refresh(ruleset)
    return SeedResult(str(ruleset.id), ruleset.version, True, True)


def verify_demo_ruleset(session: Session) -> SeedResult | None:
    for ruleset in session.scalars(
        select(Ruleset).where(Ruleset.status == "published").order_by(Ruleset.version.desc())
    ).all():
        rules_json: Any = ruleset.rules_json or {}
        if isinstance(rules_json, dict) and rules_json.get("seed_marker") == DEMO_RULESET_MARKER:
            return SeedResult(
                str(ruleset.id),
                ruleset.version,
                False,
                tuple(rules_json.get("enabled_rule_ids", ())) == DEMO_RULE_IDS,
            )
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="verify an existing published demo ruleset without writing")
    args = parser.parse_args()
    settings = Settings()
    if settings.environment.casefold() not in ALLOWED_ENVIRONMENTS or not settings.demo_mode:
        parser.error("Demo ruleset seeding requires ENVIRONMENT=development|dev|test|demo and DEMO_MODE=true.")
    if not settings.database_url:
        parser.error("DATABASE_URL must be configured in the environment or .env file.")

    engine = create_database_engine(settings.database_url)
    try:
        factory = create_session_factory(engine)
        with factory() as session:
            if args.verify:
                result = verify_demo_ruleset(session)
                if result is None:
                    print("Demo ruleset not found.")
                    return 1
            else:
                result = seed_demo_ruleset(session)
            print(
                f"Demo ruleset {'verified' if args.verify else ('created' if result.created else 'already present')}: "
                f"id={result.ruleset_id} version={result.version} valid={result.verified}"
            )
            return 0 if result.verified else 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
