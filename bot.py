"""Watches stwdo.de for new rooms, opens them and pre-fills the application.
You tick the spam check, check the form and press submit yourself.

Setup:  pip install playwright
        playwright install chromium
Run:    python stwdo_room_helper.py
"""
import json
import pathlib
import re
import sys
import time

from playwright.sync_api import sync_playwright

# Fill in your own details.
PROFILE = {
    r"Vorname|First name": "Aashutosh",
    r"Nachname|Last name|Surname": "Neupane",
    r"E-?Mail": "",
    r"Mobiltelefon|Mobile phone": "+49 15908068385",       # e.g. +49 1579 123456
    r"Geburtsdatum|Date of birth": "09.02.2003",      # DD.MM.YYYY
    r"Anmerkungen": "",                     # optional message
    r"Jahr \(Year\)": "2026",                   # e.g. 2027
    r"Wie viele Semester": "8",              # a number
    r"Maximale Gesamtmiete": "",            # a number, at least the room's rent
    r"Telefonnummer": "+49 15908068385",
}
# Dropdowns: type the option as the form shows it.
CHOICES = {
    r"Anrede": "",
    r"Staatsangeh": "",
    r"^Semester": "Wintersemester",
    r"Hochschule": "TU-Dortmund",
}
WHEELCHAIR = ""      # "Ja" or "Nein"
CITY = "Dortmund"
MAX_RENT = 400       # rent must be below this, in euros
CHECK_EVERY = 300    # seconds; please don't go much lower
BASE = "https://www.stwdo.de"
PAGES = ["/wohnen/", "/wohnen/aktuelle-wohnangebote"]
SEEN = pathlib.Path("seen_rooms.json")


def find_rooms(page):
    rooms = set()
    for path in PAGES:
        page.goto(BASE + path, wait_until="domcontentloaded")
        rooms.update(re.findall(r"/freie-zimmer/\d+", page.content()))
    return rooms


def shown_rent(text):
    flat = re.search(r"Die Wohnung(.*?)(?:Lage|$)", text, re.S)
    prices = re.findall(r"(\d[\d.]*(?:,\d+)?)\s*€", flat.group(1)) if flat else []
    values = [float(v.replace(".", "").replace(",", ".")) for v in prices]
    return max(values) if values else None


def matches(text):
    """True or False, or None if the page could not be read."""
    city = re.search(r"\b\d{5}\s+(\w+)", text)
    rent = shown_rent(text)
    if city and city.group(1) != CITY:
        return False
    if not city or rent is None:
        return None
    return rent < MAX_RENT


def by_key(form, key):
    """Finds a field by its internal name, which is part of the element id."""
    return form.locator(f'[id*="_{key}_"]').first


def fill_required(form):
    """Date of birth, year and semester, located by internal name."""
    try:
        by_key(form, "startOfSemester").click(timeout=3000)
        form.locator(".ant-select-item-option").filter(
            has_text=CHOICES[r"^Semester"]).first.click(timeout=3000)
    except Exception:
        print("  Choose the semester by hand.")
    for label, key in ((r"Geburtsdatum|Date of birth", "$$_date_of_birth_$$"),
                       (r"Jahr \(Year\)", "year")):
        try:
            box = by_key(form, key)
            box.fill(PROFILE[label], timeout=3000)
            box.press("Tab")
        except Exception:
            print("  Fill this one by hand:", label)


def fill_form(page):
    rent = shown_rent(page.inner_text("main"))
    print("\a  In the browser: tick the spam check. The rest follows.")
    # The button stays disabled until you have ticked the spam check.
    page.locator("#application-load-btn:enabled").click(timeout=0)
    form = page.frame_locator("#application-form-iframe")
    form.get_by_text("Geburtsdatum").first.wait_for(timeout=60000)
    values = dict(PROFILE)
    if rent is not None:
        # Round up if the rent has cents.
        values[r"Maximale Gesamtmiete"] = str(int(-(-rent // 1)))
    for label, value in values.items():
        if not value or "Jahr" in label:
            continue
        try:
            form.get_by_label(re.compile(label, re.I)).first.fill(value, timeout=3000)
        except Exception:
            print("  Fill this one by hand:", label)
    for label, value in CHOICES.items():
        if not value or label == r"^Semester":
            continue
        try:
            form.get_by_label(re.compile(label, re.I)).first.click(timeout=3000)
            form.locator(".ant-select-item-option").filter(has_text=value).first.click(timeout=3000)
        except Exception:
            print("  Choose this one by hand:", label)
    if WHEELCHAIR:
        try:
            form.get_by_label(re.compile("^" + WHEELCHAIR)).check(timeout=3000)
        except Exception:
            print("  Answer the wheelchair question by hand.")
    fill_required(form)
    # Read these two statements on the form before you submit.
    for key in ("stwdo_immatrikulation", "stwdo_datenschutzhinweis_bestaetigt"):
        try:
            by_key(form, key).check(timeout=3000)
        except Exception:
            print("  Tick this box by hand:", key)
    input("  Check everything, submit, then press Enter... ")


def main():
    seen = set(json.loads(SEEN.read_text())) if SEEN.exists() else set()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page = browser.new_page()
        if len(sys.argv) > 1:  # test mode: open one room, ignore the filters
            page.goto(sys.argv[1], wait_until="domcontentloaded")
            fill_form(page)
            return
        while True:
            try:
                rooms = find_rooms(page)
                print(time.strftime("%H:%M"), len(rooms), "rooms listed")
                for room in sorted(rooms - seen):
                    page.goto(BASE + room, wait_until="domcontentloaded")
                    result = matches(page.inner_text("main"))
                    if result:
                        print("\aNEW ROOM:", BASE + room)
                        fill_form(page)
                    elif result is None:
                        print("\aCould not read this one, check it yourself:", BASE + room)
                    else:
                        print("Skipped (not Dortmund, or rent not below the limit):", room)
                    seen.add(room)
                    SEEN.write_text(json.dumps(sorted(seen)))
            except Exception as error:
                print("Problem, will retry:", error)
            print("Waiting. Next check in", CHECK_EVERY // 60, "minutes.")
            time.sleep(CHECK_EVERY)


if __name__ == "__main__":
    main()