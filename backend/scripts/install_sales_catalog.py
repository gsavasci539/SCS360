"""Preview or explicitly install the SCS360 initial sales catalog."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

if TYPE_CHECKING:
    from app.application.schemas.saas import PlanWrite


def sales_catalog() -> tuple[PlanWrite, ...]:
    from app.application.schemas.saas import PlanWrite

    tiers = (
        ("BASLANGIC", "Başlangıç", 1, 100, 225, "1990.00", "19900.00"),
        ("KAMPUS", "Kampüs", 3, 350, 800, "3990.00", "39900.00"),
        ("KURUMSAL", "Kurumsal", 8, 1000, 2300, "7990.00", "79900.00"),
    )
    return tuple(
        PlanWrite(
            code=f"SCS360-{code}-{period}",
            name=name,
            branch_limit=branches,
            student_limit=students,
            user_limit=users,
            price=Decimal(total),
            currency="TRY",
            period_months=months,
            is_active=True,
        )
        for code, name, branches, students, users, monthly, annual in tiers
        for period, months, total in (("MONTHLY", 1, monthly), ("ANNUAL", 12, annual))
    )


class SalesCatalogConflict(ValueError):
    """An existing code belongs to a different plan."""


async def install_sales_catalog(db: AsyncSession) -> dict[str, int]:
    from app.domain.entities.saas import SubscriptionPlan

    expected = {plan.code: plan.model_dump() for plan in sales_catalog()}
    async with db.begin():
        rows = await db.scalars(select(SubscriptionPlan).where(SubscriptionPlan.code.in_(expected)))
        existing = {row.code: row for row in rows}
        conflicts = [
            code
            for code, row in existing.items()
            if any(getattr(row, key) != value for key, value in expected[code].items())
        ]
        if conflicts:
            raise SalesCatalogConflict(", ".join(sorted(conflicts)))

        new_plans = [
            SubscriptionPlan(**values) for code, values in expected.items() if code not in existing
        ]
        db.add_all(new_plans)
    return {"created": len(new_plans), "unchanged": len(existing)}


async def install_configured_catalog() -> dict[str, int]:
    from app.core.database import AsyncSessionLocal, engine

    try:
        async with AsyncSessionLocal() as db:
            return await install_sales_catalog(db)
    finally:
        await engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Write to the explicit DATABASE_URL.")
    args = parser.parse_args()
    if not args.apply:
        print(json.dumps([plan.model_dump(mode="json") for plan in sales_catalog()], indent=2))
        return 0
    if not os.environ.get("DATABASE_URL", "").strip():
        parser.error("--apply requires DATABASE_URL to be set explicitly in the process environment.")
    try:
        result = asyncio.run(install_configured_catalog())
    except SalesCatalogConflict as error:
        print(f"Catalog unchanged. Existing code has different values: {error}", file=sys.stderr)
        return 1
    except (SQLAlchemyError, OSError, ValueError):
        print("Catalog installation failed. Check the database configuration and schema.", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    sys.exit(main())
