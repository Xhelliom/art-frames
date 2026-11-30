"""Art Frames' own wake that lands in TV mode: one Art Mode request, never another power key.

A TV that was in standby, off or not answering before the wake signal or key, and then reads "power on,
Art Mode off", is the wake landing in TV mode, not someone watching. A TV that was on, or whose state was
unknown, before the wake is left alone.
"""

import logging

import pytest
from test_controller import at, setup
from test_presence_power import bursts
from test_screen_power import make

from art_frames.config import Config
from art_frames.television import Television, WakeError
from art_frames.web import wake_check


def art_mode_requests(fake, *, works=True, fails=False):
    """Give the fake TV's art channel set_artmode. When it works, the TV reads Art Mode from then on."""
    fake.art_calls = []
    remote = fake.remote

    def with_switch(**kwargs):
        connection = remote(**kwargs)
        art = connection.art

        def art_channel(**options):
            channel = art(**options)

            def set_artmode(value):
                fake.art_calls.append(value)
                if fails:
                    raise OSError("no reply")
                if works:
                    fake.states = [("on", "on")]
            channel.set_artmode = set_artmode
            return channel
        connection.art = art_channel
        return connection
    return with_switch


def rig(tmp_path, monkeypatch, states, **switch):
    device, fake, clock, _ = make(tmp_path, monkeypatch, states)
    monkeypatch.setattr(device, "remote", art_mode_requests(fake, **switch))
    sent = bursts(device, monkeypatch)
    return device, fake, clock, sent


def wake(device):
    return Television.wake(device)  # make() replaces wake with a fake; this is the real one


# Presence wake.


def test_a_key_from_standby_that_lands_in_tv_mode_is_switched_to_art_mode_once(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    device, fake, _, sent = rig(tmp_path, monkeypatch, [("standby", "on"), ("standby", "on"), ("on", "off")])
    result = device.presence_wake()
    assert result.result == "confirmed" and result.method == "power key"
    assert fake.keys == [("click", "KEY_POWER")] and not sent  # the one key, never another
    assert fake.art_calls == [True]
    assert "asking it once to switch to Art Mode" in caplog.text
    assert "The TV switched to Art Mode after Art Frames' wake landed in TV mode" in caplog.text


def test_a_wake_signal_that_lands_in_tv_mode_is_switched_to_art_mode_once(tmp_path, monkeypatch):
    device, fake, _, sent = rig(tmp_path, monkeypatch, [None, ("on", "off")])
    result = device.presence_wake()
    assert result.result == "confirmed" and result.method == "wake signal"
    assert fake.art_calls == [True] and not fake.keys and len(sent) == 1


def test_a_failed_art_mode_request_is_logged_and_sends_no_power_key(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    device, fake, _, sent = rig(tmp_path, monkeypatch, [None, ("on", "off")], fails=True)
    result = device.presence_wake()
    assert result.result == "tv-mode"
    assert fake.art_calls == [True] and not fake.keys and len(sent) == 1
    assert "The Art Mode request after Art Frames' wake failed (OSError)" in caplog.text
    assert "Art Frames' wake left the TV in TV mode: the switch to Art Mode did not take" in caplog.text
    assert "AA:BB" not in caplog.text and "aabb" not in caplog.text.lower()


def test_a_tv_that_reaches_art_mode_by_itself_gets_no_request(tmp_path, monkeypatch):
    # The boot race: the first reading after the signal is TV mode, the next is Art Mode.
    device, fake, _, _ = rig(tmp_path, monkeypatch, [None, ("on", "off"), ("on", "on")])
    assert device.presence_wake().result == "confirmed"
    assert fake.art_calls == [] and not fake.keys


def test_a_stopped_wake_sends_no_art_mode_request(tmp_path, monkeypatch):
    device, fake, _, _ = rig(tmp_path, monkeypatch, [None, ("on", "off")])
    stops = iter([False] + [True] * 10)  # sensor control changes after the burst
    assert device.presence_wake(stop=lambda: next(stops)).result == "tv-mode"
    assert fake.art_calls == [] and not fake.keys


def test_a_tv_that_turns_back_to_standby_gets_no_request(tmp_path, monkeypatch):
    device, fake, _, _ = rig(tmp_path, monkeypatch, [None, ("on", "off"), ("standby", "on")])
    assert device.presence_wake().result == "not-confirmed"
    assert fake.art_calls == [] and not fake.keys


def test_an_unknown_state_after_the_wake_never_forces_art_mode(tmp_path, monkeypatch):
    device, fake, _, _ = rig(tmp_path, monkeypatch, [None, ("on", "off"), ("on", "")])
    assert device.presence_wake().result == "not-confirmed"
    assert fake.art_calls == [] and not fake.keys


# Scheduled wake (Television.wake).


def test_a_scheduled_wake_from_standby_that_lands_in_tv_mode_is_switched_once(tmp_path, monkeypatch):
    device, fake, _, sent = rig(tmp_path, monkeypatch, [("standby", "off"), ("on", "off")])
    assert wake(device) is True
    assert fake.art_calls == [True] and not fake.keys and len(sent) == 1
    assert "switched" in device.phases


def test_a_scheduled_wake_from_no_answer_that_stays_in_tv_mode_says_so(tmp_path, monkeypatch):
    device, fake, _, _ = rig(tmp_path, monkeypatch, [None, ("on", "off")], works=False)
    with pytest.raises(WakeError, match="tv-mode"):
        wake(device)
    assert fake.art_calls == [True] and not fake.keys


def test_a_tv_someone_watches_before_the_wake_is_left_alone(tmp_path, monkeypatch):
    device, fake, _, sent = rig(tmp_path, monkeypatch, [("on", "off")])
    assert wake(device) is False
    assert fake.art_calls == [] and not sent and not fake.keys


def test_an_unknown_state_before_the_wake_is_left_alone(tmp_path, monkeypatch):
    # It answers with power on and no Art Mode reply: unknown, not off. Then TV mode: someone may watch.
    device, fake, _, _ = rig(tmp_path, monkeypatch, [("on", ""), ("on", "off")])
    assert wake(device) is False
    assert fake.art_calls == [] and not fake.keys


def test_a_scheduled_wake_that_reaches_art_mode_by_itself_gets_no_request(tmp_path, monkeypatch):
    device, fake, _, _ = rig(tmp_path, monkeypatch, [("standby", "off"), ("on", "off"), ("on", "on")])
    assert wake(device) is True
    assert fake.art_calls == [] and "switched" not in device.phases


# The scheduled wake's result text and Health row.


def test_a_wake_that_ends_in_tv_mode_has_its_own_text_and_no_retry(configs, library, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    controller, screen = setup(configs, library, monkeypatch)

    def lands_in_tv_mode(*, checks=6):
        screen.wakes += 1
        screen.playing = True
        raise WakeError("tv-mode")
    screen.wake = lands_in_tv_mode
    controller.tick(at("07:00"))
    text = library.state("wake_result")
    assert text == "Wake ended in TV mode at 07:00: the TV came on in TV mode and did not switch to Art Mode"
    assert "programme" not in text and text in caplog.text
    assert library.state("wake_missed:" + configs.load().tv.identity) is None  # no retry: no second wake
    controller.tick(at("07:05"))
    assert screen.wakes == 1 and screen.publications == []


def test_the_health_row_tells_tv_mode_from_a_programme():
    cfg = Config.model_validate({"tv": {"ip": "192.168.1.50", "mac": "AA:BB:CC:DD:EE:FF"},
                                 "wake": {"enabled": True, "at": "07:00"}})
    ours = wake_check("Wake ended in TV mode at 07:00: the TV came on in TV mode and did not switch to Art Mode", cfg)
    theirs = wake_check("Wake skipped because a TV programme was in progress", cfg)
    assert ours["title"] == "Last turn-on ended in TV mode, not Art Mode"
    assert "asked it once to switch" in ours["detail"]
    assert theirs["title"] == "Last turn-on was skipped because someone was watching TV"


def test_a_switched_wake_says_so(configs, library, monkeypatch):
    controller, screen = setup(configs, library, monkeypatch)
    screen.phases = {}
    original = screen.wake

    def switched(*, checks=6):
        screen.phases["switched"] = 1.0
        return original(checks=checks)
    screen.wake = switched
    controller.tick(at("07:00"))
    assert library.state("wake_result") == "Wake confirmed at 07:00 after a switch from TV mode"

