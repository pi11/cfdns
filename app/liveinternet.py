"""Register a website with LiveInternet using Anti-Captcha image recognition."""

from __future__ import annotations

import asyncio
import base64
from html.parser import HTMLParser

import httpx

LIVEINTERNET_ADD_URL = "https://www.liveinternet.ru/add"
ANTICAPTCHA_URL = "https://api.anti-captcha.com"


class RegistrationError(Exception):
    pass


class _RandomInputParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.value: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "input":
            fields = dict(attrs)
            if fields.get("name") == "random":
                self.value = fields.get("value")


def random_form_value(html: str) -> str:
    parser = _RandomInputParser()
    parser.feed(html)
    if not parser.value:
        raise RegistrationError("LiveInternet registration form is unavailable.")
    return parser.value


def anticaptcha_result(response: httpx.Response) -> dict:
    response.raise_for_status()
    try:
        result = response.json()
    except ValueError as exc:
        raise RegistrationError("Anti-Captcha returned an invalid response.") from exc
    if not isinstance(result, dict):
        raise RegistrationError("Anti-Captcha returned an invalid response.")
    return result


async def solve_image_captcha(client: httpx.AsyncClient, image: bytes, api_key: str) -> str:
    response = await client.post(
        f"{ANTICAPTCHA_URL}/createTask",
        json={
            "clientKey": api_key,
            "task": {
                "type": "ImageToTextTask",
                "body": base64.b64encode(image).decode("ascii"),
                "numeric": 1,
            },
        },
    )
    result = anticaptcha_result(response)
    if result.get("errorId"):
        detail = result.get("errorDescription") or result.get("errorCode")
        raise RegistrationError(f"Anti-Captcha: {detail}")
    task_id = result.get("taskId")
    if not task_id:
        raise RegistrationError("Anti-Captcha did not return a task ID.")
    for _ in range(30):
        await asyncio.sleep(3)
        response = await client.post(
            f"{ANTICAPTCHA_URL}/getTaskResult",
            json={"clientKey": api_key, "taskId": task_id},
        )
        result = anticaptcha_result(response)
        if result.get("errorId"):
            raise RegistrationError(
                f"Anti-Captcha: {result.get('errorDescription') or result.get('errorCode')}"
            )
        if result.get("status") == "ready":
            answer = result.get("solution", {}).get("text")
            if not answer:
                raise RegistrationError("Anti-Captcha returned an empty answer.")
            return answer
        if result.get("status") != "processing":
            raise RegistrationError("Anti-Captcha returned an unknown task status.")
    raise RegistrationError("Anti-Captcha timed out.")


async def register_site(
    hostname: str, email: str, password: str, anticaptcha_key: str, proxy: str | None = None
) -> None:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
        )
    }
    try:
        async with httpx.AsyncClient(
            headers=headers, proxy=proxy, timeout=30, follow_redirects=True
        ) as client:
            for attempt in range(2):
                form = await client.get(LIVEINTERNET_ADD_URL)
                form.raise_for_status()
                random_value = random_form_value(form.text)
                captcha = await client.get(
                    "http://captcha.li.ru/image", params={"id": random_value, "lang": "dig"}
                )
                captcha.raise_for_status()
                answer = await solve_image_captcha(client, captcha.content, anticaptcha_key)
                response = await client.post(
                    LIVEINTERNET_ADD_URL,
                    data={
                        "url": f"https://{hostname}",
                        "email": email,
                        "password": password,
                        "check": password,
                        "rules": "agreed",
                        "www": "",
                        "type": "site",
                        "random": random_value,
                        "captcha_id": random_value,
                        "captcha": answer,
                        "aliases": "",
                        "name": hostname,
                        "lang": "ru",
                        "group": "",
                        "private": "",
                    },
                )
                response.raise_for_status()
                body = response.text.lower()
                if "успешно зарегистрирован" in body or "is successfully registered" in body:
                    return
                if "сайт с таким адресом уже зарегистрирован" in body:
                    raise RegistrationError("This site is already registered at LiveInternet.")
                if "ошибка: неверный код с картинки" in body:
                    if attempt == 0:
                        continue
                    raise RegistrationError("LiveInternet rejected the captcha answer twice.")
                raise RegistrationError(
                    "LiveInternet did not confirm registration. Please retry later."
                )
    except httpx.HTTPError as exc:
        raise RegistrationError(
            f"LiveInternet or Anti-Captcha request failed ({type(exc).__name__})."
        ) from exc
