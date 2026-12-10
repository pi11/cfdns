import httpx
import pytest
from sqlalchemy import select

from app import liveinternet, routes
from app.auth import COOKIE_NAME, session_token
from app.config import get_settings
from app.database import get_db
from app.main import app
from app.models import Account, DNSRecord, LiveInternetRegistration, Zone
from app.security import TokenCipher


@pytest.mark.asyncio
async def test_liveinternet_registration_uses_captcha_and_confirms_success(monkeypatch) -> None:
    calls = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.path == "/add" and request.method == "GET":
            return httpx.Response(200, text='<input value="test-token" name="random">')
        if request.url.host == "captcha.li.ru":
            assert request.url.params["id"] == "test-token"
            return httpx.Response(200, content=b"image")
        if request.url.path == "/createTask":
            assert '"body":"aW1hZ2U="' in request.content.decode().replace(" ", "")
            return httpx.Response(200, json={"errorId": 0, "taskId": 12})
        if request.url.path == "/getTaskResult":
            return httpx.Response(
                200, json={"errorId": 0, "status": "ready", "solution": {"text": "1234"}}
            )
        if request.url.path == "/add" and request.method == "POST":
            assert b"captcha=1234" in request.content
            assert b"password=secret" in request.content
            assert b"url=https%3A%2F%2Fexample.com" in request.content
            return httpx.Response(200, text="Сайт успешно зарегистрирован")
        raise AssertionError(request.url)

    original_client = httpx.AsyncClient

    def client_factory(**kwargs):
        return original_client(transport=httpx.MockTransport(handle), **kwargs)

    async def no_sleep(_seconds):
        pass

    monkeypatch.setattr(liveinternet.httpx, "AsyncClient", client_factory)
    monkeypatch.setattr(liveinternet.asyncio, "sleep", no_sleep)
    await liveinternet.register_site("example.com", "owner@example.com", "secret", "api-key")
    assert len(calls) == 5


@pytest.mark.asyncio
async def test_liveinternet_button_hides_only_after_success(session, monkeypatch) -> None:
    settings = get_settings()
    account = Account(name="Main", encrypted_token="token")
    session.add(account)
    await session.flush()
    zone = Zone(account_id=account.id, cloudflare_id="zone", name="example.com")
    session.add(zone)
    await session.flush()
    records = [
        DNSRecord(
            zone_id=zone.id,
            cloudflare_id=f"record-{index}",
            record_type="A",
            name="example.com",
            content=f"192.0.2.{index}",
        )
        for index in (1, 2)
    ]
    session.add_all(records)
    await session.commit()

    async def override_db():
        yield session

    app.dependency_overrides[get_db] = override_db
    cookies = {COOKIE_NAME: session_token(settings.admin_password, settings.encryption_key)}
    calls = []

    async def fake_register(hostname, email, password, key, proxy=None):
        calls.append((hostname, email, password, key, proxy))
        if len(calls) == 1:
            raise liveinternet.RegistrationError("Captcha rejected")

    monkeypatch.setattr(routes.liveinternet, "register_site", fake_register)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test", cookies=cookies
        ) as client:
            initial = await client.get("/?q=example.com")
            assert initial.text.count("LI Reg") == 2
            saved = await client.post(
                "/settings/liveinternet",
                data={"email": "owner@example.com", "anticaptcha_key": "api-key"},
            )
            assert saved.status_code == 303
            failed = await client.post(f"/records/{records[0].id}/liveinternet-register")
            assert failed.status_code == 303
            assert "Captcha+rejected" in failed.headers["location"]
            after_failure = await client.get("/?q=example.com")
            assert after_failure.text.count("LI Reg") == 2
            success = await client.post(f"/records/{records[0].id}/liveinternet-register")
            assert success.status_code == 303
            after_success = await client.get("/?q=example.com")
            assert "LI Reg" not in after_success.text
            repeat = await client.post(f"/records/{records[1].id}/liveinternet-register")
            assert repeat.status_code == 303
    finally:
        app.dependency_overrides.clear()

    assert calls == [
        ("example.com", "owner@example.com", "123123", "api-key", None),
        ("example.com", "owner@example.com", "123123", "api-key", None),
    ]
    registrations = list(await session.scalars(select(LiveInternetRegistration)))
    assert [row.hostname for row in registrations] == ["example.com"]
    stored = await routes.load_app_settings(session)
    assert stored.encrypted_anticaptcha_key != "api-key"
    decrypted_key = TokenCipher(settings.encryption_key).decrypt(stored.encrypted_anticaptcha_key)
    assert decrypted_key == "api-key"
