"""Adding an API key in one gesture: what to paste, activation, the check at saving, the state of each row."""

import pytest
from test_web import PASSWORD, auth, csrf

from art_frames import providers
from art_frames.network import FetchError
from art_frames.providers import keys, pexels, unsplash
from art_frames.web import create_app

KEY = "AbCdEf0123456789-secret_KEY"


@pytest.fixture
def client(tmp_path):
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    app.test_client_ = app.test_client()
    return app, app.test_client_


def sources(app):
    return app.extensions["configs"].load().art.sources


def save(client, **fields):
    data = {"csrf": csrf(client), "sources": fields.pop("sources", ["met"]), **fields}
    return client.post("/household/museums", headers=auth(), follow_redirects=True, data=data)


@pytest.fixture
def server(monkeypatch):
    """What the provider answers to the check: "ok", an HTTP status, or "down". Records the requests."""
    state = {"answer": "ok", "calls": []}

    def get_json(url, *, hosts, headers=None):
        state["calls"].append((url, headers))
        if state["answer"] == "down":
            raise FetchError("offline")
        if state["answer"] != "ok":
            raise FetchError("refused", status=state["answer"])
        return {"results": [], "photos": [], "total_pages": 0}
    for module in (unsplash, pexels):
        monkeypatch.setattr(module, "get_json", get_json)
    return state


def test_each_provider_says_what_to_paste(client):
    page = client[1].get("/household", headers=auth()).text
    assert "Paste the Access Key (not the Secret key)" in page
    assert "Paste the API key of your Pexels account" in page
    french = client[1].get("/household", headers={**auth(), "Accept-Language": "fr"}).text
    assert "Collez l&#39;Access Key (pas la Secret key)" in french or "Collez l'Access Key (pas la Secret key)" in french
    assert "Collez la clé API de votre compte Pexels" in french
    assert unsplash.KEY_URL in page and pexels.KEY_URL in page


def test_a_valid_key_turns_the_provider_on_and_is_checked_with_one_image(client, server):
    app, http = client
    response = save(http, key_unsplash=KEY)
    assert "key valid ✓" in response.text and keys.get("unsplash") == KEY
    assert "unsplash" in sources(app)
    (url, headers), = server["calls"]
    assert "per_page=1" in url and headers == {"Authorization": f"Client-ID {KEY}"}
    assert 'value="unsplash" checked' in response.text and '<span class="badge success">Active</span>' in response.text


def test_a_refused_key_is_not_saved_and_the_provider_stays_off(client, server):
    app, http = client
    server["answer"] = 401
    response = save(http, key_unsplash=KEY)
    assert response.status_code == 400
    assert "Key refused by Unsplash: check that it is the Access Key" in response.text
    assert '<span class="badge destructive">Key refused</span>' in response.text and KEY not in response.text
    assert not keys.has("unsplash") and "unsplash" not in sources(app)
    assert 'value="unsplash" checked' not in response.text


def test_a_network_failure_saves_the_key_unverified(client, server):
    app, http = client
    server["answer"] = "down"
    response = save(http, key_unsplash=KEY)
    assert "Unsplash: key not verified" in response.text and keys.get("unsplash") == KEY
    assert "unsplash" in sources(app)


def test_a_rate_limit_is_not_a_refusal(client, server):
    server["answer"] = 429
    save(client[1], key_pexels=KEY)
    assert keys.get("pexels") == KEY


def test_removing_the_key_turns_the_provider_off(client, server):
    app, http = client
    save(http, key_unsplash=KEY)
    response = save(http, sources=["met", "unsplash"], remove_unsplash="1")
    assert not keys.has("unsplash") and "unsplash" not in sources(app)
    assert "Key needed" in response.text


def test_without_a_key_the_row_says_a_key_is_needed(client):
    page = client[1].get("/household", headers=auth()).text
    assert "Key needed" in page
    french = client[1].get("/household", headers={**auth(), "Accept-Language": "fr"}).text
    assert "Clé nécessaire" in french


def test_the_check_is_generic(server):
    assert providers.check_key("unsplash", KEY) == "valid"
    server["answer"] = 403
    assert providers.check_key("pexels", KEY) == "refused"
    server["answer"] = "down"
    assert providers.check_key("pexels", KEY) == "unverified"


def answer(client, source="unsplash"):
    return client[1].post(f"/household/museums/{source}/test", headers=auth(), data={"csrf": csrf(client[1])}).get_json()


def fourk(*_args, **_kwargs):
    return [{"width": 3840, "height": 2160}], None


def test_each_row_has_a_test_button_and_there_is_a_test_all(client):
    page = client[1].get("/household", headers=auth()).text
    assert page.count("data-provider-test=") == len(providers.ADAPTERS) and "data-provider-test-all" in page


def test_test_says_a_key_is_needed_without_asking(client, server):
    assert answer(client)["state"] == "key_needed" and server["calls"] == []


def test_test_ok_with_the_time(client, server, monkeypatch):
    save(client[1], key_unsplash=KEY)
    monkeypatch.setattr(unsplash, "search", fourk)
    result = answer(client)
    assert result["state"] == "ok" and "Unsplash: OK," in result["text"]


def test_test_refused_key_and_other_states(client, server, monkeypatch):
    save(client[1], key_unsplash=KEY)
    server["answer"] = 401
    assert answer(client)["state"] == "refused"
    server["answer"] = "ok"

    def failing(status):
        def search(*_a, **_k):
            raise FetchError("x", status=status)
        return search
    monkeypatch.setattr(unsplash, "search", failing(429))
    assert answer(client)["state"] == "blocked"
    monkeypatch.setattr(unsplash, "search", failing(None))
    assert answer(client)["state"] == "unreachable"


def found(*sizes):
    def search(*_args, **_kwargs):
        return [{"width": width, "height": height} for width, height in sizes], None
    return search


@pytest.mark.parametrize("sizes, state, english, french", [
    ([(1686, 1194), (3400, 2603)], "no_4k", "no 4K image found", "aucune image 4K"),
    ([(1686, 1194), (3840, 2160)], "ok", "OK,", "OK,"),
    ([(None, None), (None, None)], "size_unknown", "image size not given by the search",
     "taille des images non communiquée"),
    ([(1686, 1194), (None, None)], "size_unknown", "image size not given by the search",
     "taille des images non communiquée"),
    ([], "nothing_found", "nothing found for this test", "rien trouvé pour ce test"),
])
def test_no_4k_is_said_only_when_every_size_is_known_and_too_small(client, monkeypatch, sizes, state, english, french):
    monkeypatch.setattr(providers.met, "search", found(*sizes))
    result = answer(client, "met")
    assert result["state"] == state and english in result["text"], result
    translated = client[1].post("/household/museums/met/test", headers={**auth(), "Accept-Language": "fr"},
                                data={"csrf": csrf(client[1])}).get_json()
    assert french in translated["text"], translated


@pytest.mark.parametrize("source, word", [("met", "landscape"), ("nasa", "launch"), ("bhl", "birds")])
def test_each_provider_is_asked_a_word_that_suits_it_and_for_all_sizes(monkeypatch, source, word):
    asked = []

    def search(criteria, cursor=None):
        asked.append(criteria)
        return [], None
    monkeypatch.setattr(providers.ADAPTERS[source], "search", search)
    monkeypatch.setattr(providers, "needs_key", lambda _source: False)
    providers.test(source)
    (criteria,) = asked
    # ``uhd`` would empty the answer of the museums without 4K images: their sizes must come back to be judged.
    assert criteria.query == word and criteria.sizes and not criteria.uhd


def test_test_slow_and_keyless_provider(client, monkeypatch):
    monkeypatch.setattr(providers.met, "search", fourk)
    ticks = iter([0, 6.5])
    assert providers.test("met", clock=lambda: next(ticks))["state"] == "slow"
    ticks = iter([0, 5.9])  # under 6 s is still fine
    assert providers.test("met", clock=lambda: next(ticks))["state"] == "ok"
    ticks = iter([0, 6.0])  # exactly 6 s is not above the limit
    assert providers.test("met", clock=lambda: next(ticks))["state"] == "ok"
    monkeypatch.setattr(providers.met, "search", lambda *_a, **_k: (_ for _ in ()).throw(FetchError("x", status=403)))
    assert answer(client, "met")["state"] == "blocked"
    monkeypatch.setattr(providers.met, "search", fourk)
    real = providers.test
    ticks = iter([0, 0.8])
    monkeypatch.setattr(providers, "test", lambda source: real(source, clock=lambda: next(ticks)))
    ok = client[1].post("/household/museums/met/test", headers={**auth(), "Accept-Language": "fr"},
                        data={"csrf": csrf(client[1])}).get_json()
    assert ok["state"] == "ok" and "0,8 s" in ok["text"], ok
    monkeypatch.setattr(providers, "test", real)
    monkeypatch.setattr(providers.met, "search", lambda *_a, **_k: (_ for _ in ()).throw(FetchError("x", status=403)))
    french = client[1].post("/household/museums/met/test", headers={**auth(), "Accept-Language": "fr"},
                            data={"csrf": csrf(client[1])}).get_json()
    assert "protection anti-robot" in french["text"]
