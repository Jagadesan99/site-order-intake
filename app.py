"""One store, three construction sites, and a CSV handoff to procurement."""
from collections import Counter
from contextlib import contextmanager
import csv
import io
import json
from pathlib import Path
import sqlite3
from typing import Literal

from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from matching import Catalog, ROOT


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    message: str = Field(min_length=1, max_length=1600)


class Reservation(Draft):
    reference: str = Field(pattern="^[A-Z][A-Z0-9-]{2,24}$")
    site: Literal["East Yard", "Hill Road", "Lake View"]
    selections: list[str] = Field(min_length=1, max_length=12)


@contextmanager
def session(path, write=False):
    db = sqlite3.connect(path)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
    finally:
        db.close()


def parse(catalog, text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not 1 <= len(lines) <= 12 or any(len(line) > 140 for line in lines):
        raise HTTPException(422, "Use 1 to 12 lines with at most 140 characters each.")
    return [catalog.parse(line) for line in lines]


def requested(catalog, order):
    lines = parse(catalog, order.message)
    if len(lines) != len(order.selections):
        raise HTTPException(422, "Select one catalog item for every line.")
    totals = Counter()
    for row, sku in zip(lines, order.selections):
        if sku not in row["options"]:
            raise HTTPException(422, "Selection does not match the requested item or unit.")
        totals[sku] += row["quantity"]
    return totals


def create_app(folder=Path("state")):
    folder.mkdir(exist_ok=True, parents=True)
    path = folder / "stock.db"
    catalog = Catalog()
    with session(path, write=True) as db:
        db.execute("CREATE TABLE IF NOT EXISTS stock(sku TEXT PRIMARY KEY, units INTEGER CHECK(units>=0))")
        db.execute("""CREATE TABLE IF NOT EXISTS reservations(
            ref TEXT PRIMARY KEY, payload TEXT, quantities TEXT,
            created TEXT DEFAULT CURRENT_TIMESTAMP, released TEXT)""")
        db.executemany("INSERT OR IGNORE INTO stock VALUES (?,?)",
                       [(sku, int(v["stock"])) for sku, v in catalog.products.items()])
    app = FastAPI(title="Site order intake")

    @app.get("/")
    def home():
        return FileResponse(ROOT / "index.html")

    @app.post("/preview")
    def preview(draft: Draft):
        lines = parse(catalog, draft.message)
        with session(path) as db:
            available = dict(db.execute("SELECT sku,units FROM stock"))
        products = {k: dict(name=v["name"], available=available[k], unit=v["unit"])
                    for k, v in catalog.products.items()}
        return {"lines": lines, "products": products}

    @app.post("/reservations")
    def reserve(order: Reservation):
        totals = requested(catalog, order)
        payload = order.model_dump_json()
        with session(path, write=True) as db:
            saved = db.execute("SELECT payload,released FROM reservations WHERE ref=?",
                               (order.reference,)).fetchone()
            if saved:
                if saved != (payload, None):
                    raise HTTPException(409, "Reference already used. Check the original or use a new ID.")
                return {"reference": order.reference, "duplicate": True}
            for sku, quantity in totals.items():
                update = db.execute("UPDATE stock SET units=units-? WHERE sku=? AND units>=?",
                                    (quantity, sku, quantity))
                if update.rowcount != 1:
                    raise HTTPException(409, f"Insufficient stock for {sku}. Refresh and review.")
            db.execute("INSERT INTO reservations(ref,payload,quantities) VALUES (?,?,?)",
                       (order.reference, payload, json.dumps(totals)))
        return {"reference": order.reference, "duplicate": False}

    @app.get("/reservations")
    def history():
        with session(path) as db:
            return [dict(reference=ref, site=json.loads(raw)["site"], created=created,
                         released=released, quantities=json.loads(totals))
                    for ref, raw, totals, created, released in db.execute(
                        "SELECT * FROM reservations ORDER BY rowid DESC")]

    @app.post("/reservations/{reference}/release")
    def release(reference: str):
        with session(path, write=True) as db:
            row = db.execute("SELECT quantities,released FROM reservations WHERE ref=?",
                             (reference,)).fetchone()
            if not row:
                raise HTTPException(404, "Unknown reference")
            if row[1]:
                return {"restored": False}
            for sku, count in json.loads(row[0]).items():
                db.execute("UPDATE stock SET units=units+? WHERE sku=?", (count, sku))
            db.execute("UPDATE reservations SET released=CURRENT_TIMESTAMP WHERE ref=?", (reference,))
            return {"restored": True}

    @app.get("/export/{reference}")
    def export(reference: str):
        with session(path) as db:
            row = db.execute("SELECT payload,quantities FROM reservations WHERE ref=? AND released IS NULL",
                             (reference,)).fetchone()
        if not row:
            raise HTTPException(404, "No active reservation")
        # Only validated reference, known site and catalog fields leave the application.
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["reference", "site", "sku", "quantity", "unit"])
        for sku, count in json.loads(row[1]).items():
            writer.writerow([reference, json.loads(row[0])["site"], sku, count,
                             catalog.products[sku]["unit"]])
        return Response(output.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{reference}.csv"'})

    return app
