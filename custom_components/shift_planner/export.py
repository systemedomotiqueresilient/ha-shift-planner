"""PDF / CSV rendering of the monthly report, file export and download view."""

from __future__ import annotations

import csv
from datetime import date
import io
from pathlib import Path

from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.util import dt as dt_util, slugify

from .const import DAY_WORK, DOMAIN, VERSION
from .coordinator import ShiftPlannerCoordinator
from .model import format_minutes
from .pdf import A4, SimplePdf
from .report import MonthReport, async_build_report

LABELS = {
    "fr": {
        "title": "Relevé d'heures",
        "months": "janvier février mars avril mai juin juillet août septembre "
        "octobre novembre décembre",
        "weekdays": "lun. mar. mer. jeu. ven. sam. dim.",
        "cols": ["Date", "Jour", "Poste", "Horaires", "Pause", "Travail", "Nuit", "Dim.", "Férié"],
        "holiday": "Férié",
        "total": "Total du mois",
        "weeks": "Semaines (semaines complètes, y compris les jours hors du mois)",
        "week": "Semaine",
        "from": "du",
        "beyond": "au-delà de 35 h",
        "partial": "à cheval sur le mois",
        "summary": "Récapitulatif",
        "worked": "Heures effectives",
        "days_worked": "Jours travaillés",
        "night": "Heures de nuit (21 h – 6 h)",
        "sunday": "Heures le dimanche",
        "holiday_worked": "Heures un jour férié",
        "holidays_off": "Jours fériés chômés",
        "absences": "Absences et repos",
        "note": "Document indicatif établi à partir du planning saisi dans Home Assistant. "
        "Les règles de nuit, d'heures supplémentaires et de majorations dépendent "
        "de la convention collective.",
        "generated": "Généré le",
        "none": "aucune",
    },
    "en": {
        "title": "Hours statement",
        "months": "January February March April May June July August September "
        "October November December",
        "weekdays": "Mon Tue Wed Thu Fri Sat Sun",
        "cols": ["Date", "Day", "Shift", "Hours", "Break", "Worked", "Night", "Sun.", "Holid."],
        "holiday": "Holiday",
        "total": "Month total",
        "weeks": "Weeks (full weeks, including days outside the month)",
        "week": "Week",
        "from": "from",
        "beyond": "beyond 35 h",
        "partial": "overlaps the month",
        "summary": "Summary",
        "worked": "Effective hours",
        "days_worked": "Days worked",
        "night": "Night hours (9 pm – 6 am)",
        "sunday": "Sunday hours",
        "holiday_worked": "Public holiday hours",
        "holidays_off": "Public holidays off",
        "absences": "Absences and rest days",
        "note": "Indicative document built from the planning entered in Home Assistant. "
        "Night work, overtime and premiums depend on the applicable agreement.",
        "generated": "Generated on",
        "none": "none",
    },
}


def labels(language: str) -> dict:
    """Return the labels for a language (French or English)."""
    return LABELS["fr" if language.lower().startswith("fr") else "en"]


def _h(minutes: int) -> str:
    return format_minutes(minutes) if minutes else ""


def month_name(lab: dict, month: int) -> str:
    """Return the month name."""
    return lab["months"].split()[month - 1]


def render_pdf(report: MonthReport, language: str) -> bytes:
    """Render the report as a PDF."""
    lab = labels(language)
    weekdays = lab["weekdays"].split()
    title = f"{lab['title']} — {report.title} — {month_name(lab, report.month)} {report.year}"
    pdf = SimplePdf(title)
    width, height = A4
    left, right = 40, width - 40
    y = height - 50

    pdf.text(left, y, lab["title"], size=16, bold=True)
    pdf.text(
        right, y, f"{month_name(lab, report.month).capitalize()} {report.year}", 14, True, "right"
    )
    y -= 18
    pdf.text(left, y, report.title, size=11)
    pdf.text(
        right,
        y,
        f"{lab['generated']} {dt_util.now().strftime('%d/%m/%Y %H:%M')} · Shift Planner {VERSION}",
        size=7,
        align="right",
        gray=0.4,
    )
    y -= 22

    cols = [
        left,
        left + 50,
        left + 82,
        left + 200,
        left + 275,
        left + 320,
        left + 370,
        left + 415,
        left + 460,
    ]
    right_aligned = {4, 5, 6, 7, 8}
    col_right = [None, None, None, None, left + 312, left + 362, left + 407, left + 452, right - 2]

    def header(y: float) -> float:
        pdf.box(left, y - 4, right - left, 15, (0.16, 0.32, 0.55))
        for i, name in enumerate(lab["cols"]):
            if i in right_aligned:
                pdf.text(col_right[i], y, name, 8, True, "right", gray=1)
            else:
                pdf.text(cols[i] + 3, y, name, 8, True, gray=1)
        return y - 15

    y = header(y)
    for d in report.days:
        if y < 60:
            pdf.new_page()
            y = header(height - 50)
        if d.day.weekday() >= 5 or d.holiday:
            pdf.box(left, y - 4, right - left, 13, (0.94, 0.94, 0.96))
        shift = d.model or (f"{lab['holiday']} : {d.holiday}" if d.holiday else "")
        if d.model and d.holiday:
            shift = f"{d.model} ({lab['holiday']})"
        hours = f"{d.start} – {d.end}" if d.start else ""
        values = [
            d.day.strftime("%d/%m"),
            weekdays[d.day.weekday()],
            shift[:28],
            hours,
            _h(d.pause) if d.day_type == DAY_WORK else "",
            _h(d.worked),
            _h(d.night),
            _h(d.sunday),
            _h(d.holiday_worked),
        ]
        for i, value in enumerate(values):
            bold = i == 5
            gray = 0.45 if d.day_type not in (DAY_WORK,) and i == 2 else 0.0
            if i in right_aligned:
                pdf.text(col_right[i], y, value, 8.5, bold, "right", gray)
            else:
                pdf.text(cols[i] + 3, y, value, 8.5, bold, gray=gray)
        pdf.line(left, y - 4, right, y - 4, 0.3, 0.85)
        y -= 13

    pdf.box(left, y - 5, right - left, 15, (0.88, 0.91, 0.96))
    pdf.text(cols[0] + 3, y, lab["total"], 9, True)
    for i, attr in ((5, "worked"), (6, "night"), (7, "sunday"), (8, "holiday_worked")):
        pdf.text(col_right[i], y, _h(report.total(attr)) or "0h", 9, True, "right")
    y -= 30

    def ensure(space: float) -> None:
        nonlocal y
        if y < space:
            pdf.new_page()
            y = height - 50

    # Summary
    ensure(150)
    pdf.text(left, y, lab["summary"], 11, True)
    y -= 16
    absences = ", ".join(f"{k} : {v}" for k, v in sorted(report.absences.items())) or lab["none"]
    rows = [
        (lab["worked"], format_minutes(report.total("worked"))),
        (lab["days_worked"], str(report.days_worked)),
        (lab["night"], format_minutes(report.total("night"))),
        (lab["sunday"], format_minutes(report.total("sunday"))),
        (lab["holiday_worked"], format_minutes(report.total("holiday_worked"))),
        (lab["holidays_off"], str(report.holidays_off)),
        (lab["absences"], absences),
    ]
    for name, value in rows:
        pdf.text(left + 4, y, name, 9)
        pdf.text(left + 190, y, value, 9, True)
        y -= 13
    y -= 12

    # Weeks
    ensure(40 + 13 * len(report.weeks))
    pdf.text(left, y, lab["weeks"], 11, True)
    y -= 16
    for w in report.weeks:
        label = f"{lab['week']} {w.week:02d} ({lab['from']} {w.monday.strftime('%d/%m')})"
        pdf.text(left + 4, y, label, 9)
        pdf.text(left + 190, y, format_minutes(w.worked), 9, True)
        extra = f"{lab['beyond']} : {format_minutes(w.beyond_35h)}" if w.beyond_35h else ""
        if w.partial:
            extra = f"{extra} · {lab['partial']}" if extra else lab["partial"]
        pdf.text(left + 250, y, extra, 8, gray=0.35)
        y -= 13
    y -= 14
    ensure(40)
    for chunk in _wrap(lab["note"], 120):
        pdf.text(left, y, chunk, 7, gray=0.4)
        y -= 9
    return pdf.output()


def _wrap(text: str, width: int) -> list[str]:
    lines, current = [], ""
    for word in text.split():
        if len(current) + len(word) + 1 > width:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        lines.append(current)
    return lines


def render_csv(report: MonthReport, language: str) -> bytes:
    """Render the report as CSV (minutes and h:mm, ';' separated for spreadsheets)."""
    lab = labels(language)
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(
        [
            "date",
            "day_type",
            "shift",
            "holiday",
            "start",
            "end",
            "break_min",
            "worked_min",
            "night_min",
            "sunday_min",
            "holiday_min",
            "worked",
        ]
    )
    for d in report.days:
        writer.writerow(
            [
                d.day.isoformat(),
                d.day_type,
                d.model or "",
                d.holiday or "",
                d.start or "",
                d.end or "",
                d.pause if d.day_type == DAY_WORK else 0,
                d.worked,
                d.night,
                d.sunday,
                d.holiday_worked,
                format_minutes(d.worked) if d.worked else "",
            ]
        )
    writer.writerow([])
    writer.writerow(
        [
            lab["total"],
            "",
            "",
            "",
            "",
            "",
            "",
            report.total("worked"),
            report.total("night"),
            report.total("sunday"),
            report.total("holiday_worked"),
            format_minutes(report.total("worked")),
        ]
    )
    return ("﻿" + buf.getvalue()).encode("utf-8")


def default_folder(hass: HomeAssistant) -> str:
    """Default export folder: <first media dir>/shift_planner (e.g. /media/shift_planner)."""
    media = next(iter(hass.config.media_dirs.values()), None) or hass.config.path("media")
    return str(Path(media) / "shift_planner")


def file_stem(report: MonthReport) -> str:
    """Base file name, e.g. releve_alex_2026-11."""
    return f"releve_{slugify(report.title)}_{report.year}-{report.month:02d}"


async def async_export_files(
    hass: HomeAssistant,
    coordinator: ShiftPlannerCoordinator,
    year: int,
    month: int,
    folder: str | None,
    formats: list[str],
) -> dict[str, str]:
    """Write the report files and return their paths."""
    folder = folder or default_folder(hass)
    if not await hass.async_add_executor_job(hass.config.is_allowed_path, folder):
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="folder_not_allowed",
            translation_placeholders={"folder": folder},
        )
    report = await async_build_report(coordinator, year, month)
    language = hass.config.language
    contents: dict[str, bytes] = {}
    if "pdf" in formats:
        contents["pdf"] = render_pdf(report, language)
    if "csv" in formats:
        contents["csv"] = render_csv(report, language)

    def _write() -> dict[str, str]:
        path = Path(folder)
        path.mkdir(parents=True, exist_ok=True)
        written = {}
        for ext, data in contents.items():
            target = path / f"{file_stem(report)}.{ext}"
            target.write_bytes(data)
            written[ext] = str(target)
        return written

    try:
        written = await hass.async_add_executor_job(_write)
    except OSError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="export_failed",
            translation_placeholders={"error": str(err)},
        ) from err
    return {
        **written,
        "worked": format_minutes(report.total("worked")),
        "worked_minutes": report.total("worked"),
        "days_worked": report.days_worked,
    }


class ShiftPlannerExportView(HomeAssistantView):
    """Download the report of a month: /api/shift_planner/export/<entry>/<yyyy>-<mm>.<ext>."""

    url = "/api/shift_planner/export/{entry_id}/{period}"
    name = "api:shift_planner:export"
    requires_auth = True

    async def get(self, request: web.Request, entry_id: str, period: str) -> web.Response:
        """Return the PDF or CSV."""
        hass: HomeAssistant = request.app["hass"]
        from .services import get_coordinator

        try:
            stem, ext = period.rsplit(".", 1)
            year, month = (int(p) for p in stem.split("-"))
            date(year, month, 1)
            if ext not in ("pdf", "csv"):
                raise ValueError
            coordinator = get_coordinator(hass, entry_id)
        except (ValueError, HomeAssistantError):
            return web.Response(status=404)
        report = await async_build_report(coordinator, year, month)
        if ext == "pdf":
            body, ctype = render_pdf(report, hass.config.language), "application/pdf"
        else:
            body, ctype = render_csv(report, hass.config.language), "text/csv"
        return web.Response(
            body=body,
            content_type=ctype,
            headers={"Content-Disposition": f'inline; filename="{file_stem(report)}.{ext}"'},
        )
