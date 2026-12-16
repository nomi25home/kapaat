import csv
import io
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from ..deps import CurrentUser, Db
from ..models import FieldDef, Item
from ..services.queries import item_query
from ..services.serialize import item_snapshot

router = APIRouter(prefix="/api/export", tags=["export"])

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
DETAIL_COLUMNS = [
    "manufacturer",
    "model",
    "serial",
    "vendor",
    "purchase_date",
    "purchase_price",
    "value",
    "warranty_expires",
    "insured",
]
COLUMN_SETS = {
    "all": [
        "id", "name", "category", "qty", "bin", "room", "zone", "tags", "checked_out", "status", "notes",
        *DETAIL_COLUMNS, "sold_price", "sold_to",
    ],
    # For an insurer or a claim: what it is, what it cost, and where it is.
    "insurance": [
        "id", "name", "manufacturer", "model", "serial", "qty", "purchase_date", "purchase_price", "value",
        "insured", "room", "zone", "bin", "category",
    ],
}  # fmt: skip


def safe_cell(value: object) -> object:
    if isinstance(value, str) and value.startswith(FORMULA_PREFIXES):
        return "'" + value
    return value


@router.get("/items.csv")
def export_items(
    db: Db,
    user: CurrentUser,
    include_retired: bool = False,
    columns: Literal["all", "insurance"] = "all",
) -> StreamingResponse:
    stmt = item_query().order_by(Item.id)
    if not include_retired:
        stmt = stmt.where(Item.status == "active")
    buf = io.StringIO()
    extra = (
        []
        if columns == "insurance"
        else [
            f"field: {f.name}" for f in db.scalars(select(FieldDef).order_by(FieldDef.position, FieldDef.id))
        ]
    )
    writer = csv.DictWriter(buf, fieldnames=COLUMN_SETS[columns] + extra, extrasaction="ignore")
    writer.writeheader()
    for item in db.scalars(stmt).unique():
        row = item_snapshot(item)
        row["tags"] = ", ".join(row["tags"])
        row.update({f"field: {name}": value for name, value in row.pop("custom").items()})
        writer.writerow({k: safe_cell(v) for k, v in row.items()})
    stamp = datetime.now(UTC).strftime("%Y%m%d")
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="kapaat-{"items" if columns == "all" else columns}-{stamp}.csv"'
        },
    )
