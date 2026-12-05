"""Independent synthetic administrative clinic, with its own database and OpenAPI contract."""

import sqlite3
from datetime import date
from uuid import UUID

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel


class Slot(BaseModel):
    start: str
    status: str
    internal_note: str


class Availability(BaseModel):
    slots: list[Slot]


def application(database, challenge, widget_base):
    app = FastAPI(title="Administrative appointment desk", version="1")
    with sqlite3.connect(database) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS availability(
            day TEXT, start TEXT, status TEXT, internal_note TEXT, PRIMARY KEY(day, start))""")
        db.executemany(
            "INSERT OR IGNORE INTO availability VALUES (?,?,?,?)",
            [
                ("2026-12-14", "09:15", "tentative", "fixture-private"),
                ("2026-12-14", "14:30", "confirmed", "fixture-private"),
                ("2026-12-15", "11:45", "confirmed", "fixture-private"),
            ],
        )

    @app.get("/.well-known/botmerge", include_in_schema=False, response_class=PlainTextResponse)
    def proof():
        return challenge

    @app.get("/robots.txt", include_in_schema=False, response_class=PlainTextResponse)
    def robots():
        return "User-agent: *\nDisallow: /appointments"

    @app.get("/", include_in_schema=False, response_class=HTMLResponse)
    def home(bot: UUID | None = None):
        embed = (
            f'<script defer src="{widget_base}/embed.js" data-bot="{bot}"></script>' if bot else ""
        )
        return f"""<html><head><title>Appointment desk</title></head><body><main>
        <p>Visitors can check appointment slots for a selected date.</p>
        <p>Tentative slots await confirmation. Only confirmed slots have been released by the desk.</p>
        <a href="/hours">Opening hours</a></main>{embed}</body></html>"""

    @app.get("/hours", include_in_schema=False, response_class=HTMLResponse)
    def hours():
        return "<main><p>The reception desk opens at eight on weekdays.</p></main>"

    @app.get("/appointments", operation_id="availability", summary="List appointment slots by date")
    def availability(day: date) -> Availability:
        with sqlite3.connect(database) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                "SELECT start,status,internal_note FROM availability WHERE day=? ORDER BY start",
                (day.isoformat(),),
            ).fetchall()
        return Availability(slots=[Slot(**dict(row)) for row in rows])

    @app.post("/appointments", operation_id="book", summary="Book an appointment")
    def book():
        raise HTTPException(405, "This synthetic fixture does not accept bookings")

    return app
