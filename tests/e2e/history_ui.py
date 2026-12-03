"""Test historii rozmów w przeglądarce (po `history_api.py first`, na tych samych kontach).

  pip install playwright && playwright install chromium
  python3 tests/e2e/history_ui.py

Zmienne: E2E_BASE_URL (domyślnie http://localhost:3000), E2E_PASSWORD, E2E_STUDENT, E2E_ADMIN.
Zadaje jedno pytanie na koncie studenta, więc zostawia nową rozmowę w testowanej instancji.
"""
import os
import sys

from playwright.sync_api import expect, sync_playwright

URL = os.environ.get("E2E_BASE_URL", "http://localhost:3000")
PASSWORD = os.environ.get("E2E_PASSWORD", "test1234")
STUDENT = os.environ.get("E2E_STUDENT", "student@example.com")
ADMIN = os.environ.get("E2E_ADMIN", "admin@example.com")
FIRST_QUESTION = "Ile punktów ECTS można uzyskać za semestr?"


def login(page, email):
    page.get_by_placeholder("E-mail").fill(email)
    page.get_by_placeholder("Hasło").fill(PASSWORD)
    page.get_by_role("button", name="Zaloguj").click()


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1200, "height": 800})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        history, log = page.get_by_label("Historia rozmów"), page.get_by_role("log")

        page.goto(URL)
        login(page, STUDENT)
        expect(history.get_by_role("button", name=FIRST_QUESTION).first).to_be_visible()
        count = history.locator("li").count()
        print("PASS history loads after login")

        page.get_by_role("button", name="Nowa rozmowa").click()
        page.get_by_label("Pytanie").fill("Pytanie z testu przeglądarkowego")
        page.get_by_role("button", name="Zapytaj").click()
        expect(log.locator("article")).to_have_count(2)
        expect(history.locator("li")).to_have_count(count + 1)
        expect(history.locator("li").first).to_contain_text("Pytanie z testu przeglądarkowego")
        print("PASS new conversation appears first in the list")

        page.reload()
        expect(history.locator("li")).to_have_count(count + 1)
        history.get_by_role("button", name=FIRST_QUESTION).first.click()
        expect(log.locator("article")).to_have_count(4)
        log.locator("summary").first.click()
        expect(log.locator("blockquote").first).to_be_visible()
        print("PASS conversation with sources opens after page reload")

        page.get_by_role("button", name="Nowa rozmowa").click()
        expect(log.locator("article")).to_have_count(0)
        print("PASS 'Nowa rozmowa' clears the thread")

        page.get_by_role("button", name="Wyloguj").click()
        login(page, ADMIN)
        expect(history.get_by_role("button", name=FIRST_QUESTION)).to_have_count(0)
        print("PASS another account does not see the student's conversations")

        page.get_by_role("button", name="Wyloguj").click()
        login(page, STUDENT)
        expect(history.locator("li")).to_have_count(count + 1)
        print("PASS history is back after logging in again")

        page.set_viewport_size({"width": 390, "height": 844})
        history.get_by_role("button", name=FIRST_QUESTION).first.click()
        expect(log.locator("article")).to_have_count(4)
        width = page.evaluate("document.documentElement.scrollWidth")
        assert width <= 390, f"poziomy scroll na telefonie: {width}px"
        print("PASS phone width, no horizontal scroll")
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        sys.exit(f"FAIL {error}")
