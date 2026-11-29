"""Monthly report, PDF/CSV export and download view."""

from __future__ import annotations

from datetime import date
from http import HTTPStatus

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.setup import async_setup_component
import pytest

from custom_components.shift_planner.const import DOMAIN
from custom_components.shift_planner.export import render_csv, render_pdf
from custom_components.shift_planner.pdf import SimplePdf, text_width
from custom_components.shift_planner.report import async_build_report

NOW = "2026-12-01 08:00:00+01:00"


async def _fill_november(hass: HomeAssistant, entry) -> None:
    async def apply(model, dates):
        await hass.services.async_call(
            DOMAIN,
            "apply_model",
            {"config_entry_id": entry.entry_id, "model": model, "dates": dates},
            blocking=True,
        )

    # Week 45 (Mon 2 -> Fri 6): 5 day shifts of 7h30 = 37h30
    await apply("J", [f"2026-11-0{d}" for d in range(2, 7)])
    # Sat 7 night 21:30 -> Sun 8 07:00, 30 min break (duration)
    await apply("Nuit", ["2026-11-07"])
    await apply("RTT", ["2026-11-09"])
    await apply("RTT", ["2026-11-10"])
    await apply("Repos", ["2026-11-12"])


@pytest.mark.freeze_time(NOW)
async def test_report_figures(hass: HomeAssistant, planner) -> None:
    await _fill_november(hass, planner)
    report = await async_build_report(planner.runtime_data, 2026, 11)
    assert len(report.days) == 30
    assert report.days_worked == 6
    assert report.total("worked") == 5 * 450 + 540
    night = report.days[6]
    assert night.day == date(2026, 11, 7)
    assert (night.start, night.end) == ("21:30", "07:00")
    # 9h30 on site, 30 min break prorated: night window covers 21:30-06:00 (8h30)
    assert night.night == round(510 * 540 / 570)
    assert night.sunday == round(420 * 540 / 570)  # 00:00 -> 07:00 is Sunday
    assert report.absences == {"RTT": 2, "Repos": 1}
    week45 = next(w for w in report.weeks if w.week == 45)
    assert week45.worked == 5 * 450 + 540
    assert week45.beyond_35h == 5 * 450 + 540 - 35 * 60
    assert next(w for w in report.weeks if w.week == 44).partial

    pdf = render_pdf(report, "fr")
    assert pdf.startswith(b"%PDF-1.4") and pdf.rstrip().endswith(b"%%EOF")
    csv = render_csv(report, "fr").decode("utf-8-sig")
    assert "2026-11-07;work;Nuit;;21:30;07:00;30;540" in csv
    assert render_pdf(report, "en").startswith(b"%PDF")


@pytest.mark.freeze_time(NOW)
async def test_holiday_hours(hass: HomeAssistant, holiday_planner) -> None:
    await hass.services.async_call(
        DOMAIN,
        "apply_model",
        {"config_entry_id": holiday_planner.entry_id, "model": "J", "dates": ["2026-12-25"]},
        blocking=True,
    )
    report = await async_build_report(holiday_planner.runtime_data, 2026, 12)
    xmas = report.days[24]
    assert xmas.holiday == "Noël" and xmas.holiday_worked == 450
    assert report.holidays_off == 0


@pytest.mark.freeze_time(NOW)
async def test_export_service(hass: HomeAssistant, planner, tmp_path) -> None:
    await _fill_november(hass, planner)
    hass.config.allowlist_external_dirs = {str(tmp_path)}
    folder = tmp_path / "releves"
    result = await hass.services.async_call(
        DOMAIN,
        "export_month",
        {"config_entry_id": planner.entry_id, "folder": str(folder), "formats": ["pdf", "csv"]},
        blocking=True,
        return_response=True,
    )
    # Default = previous month (November, since we are on 1 December)
    assert result["pdf"].endswith("releve_alex_2026-11.pdf")
    assert (folder / "releve_alex_2026-11.csv").exists()
    assert result["worked"] == "46h30"
    assert result["days_worked"] == 6

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "export_month",
            {"config_entry_id": planner.entry_id, "folder": "/etc"},
            blocking=True,
            return_response=True,
        )


@pytest.mark.freeze_time(NOW)
async def test_download_view(hass: HomeAssistant, planner, hass_client) -> None:
    assert await async_setup_component(hass, "http", {})
    from custom_components.shift_planner.export import ShiftPlannerExportView

    hass.http.register_view(ShiftPlannerExportView())
    client = await hass_client()
    base = f"/api/shift_planner/export/{planner.entry_id}"
    resp = await client.get(f"{base}/2026-11.pdf")
    assert resp.status == HTTPStatus.OK
    assert resp.headers["Content-Type"] == "application/pdf"
    assert (await resp.read()).startswith(b"%PDF")
    resp = await client.get(f"{base}/2026-11.csv")
    assert resp.status == HTTPStatus.OK
    for bad in ("2026-13.pdf", "2026-11.doc", "nope"):
        assert (await client.get(f"{base}/{bad}")).status == HTTPStatus.NOT_FOUND


def test_pdf_writer_pages() -> None:
    pdf = SimplePdf("Test (é)")
    pdf.text(10, 10, "Été \\ (ok)", align="center")
    pdf.text(100, 10, "MW", bold=True, align="right")
    pdf.new_page()
    pdf.line(0, 0, 10, 10)
    out = pdf.output()
    assert b"/Count 2" in out
    assert text_width("iii", 10) < text_width("MMM", 10)


async def test_export_is_admin_only(hass: HomeAssistant, planner, hass_read_only_user) -> None:
    from homeassistant.core import Context
    from homeassistant.exceptions import Unauthorized

    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            "export_month",
            {"config_entry_id": planner.entry_id},
            blocking=True,
            return_response=True,
            context=Context(user_id=hass_read_only_user.id),
        )
