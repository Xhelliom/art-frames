"""The scheduled wake that lands in TV mode: one Art Mode request, never another power key.

Only the scheduled wake's first try switches. A TV that was in standby, off, or not answering on two
reads before the wake packet, and then reads "power on, Art Mode off", is the wake landing in TV mode,
not someone watching. A TV that was on, or whose state was unknown, before the wake is left alone. The
presence wake and the owner's buttons leave TV mode alone.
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


def wake(device, **options):
    return Television.wake(device, **options)  # make() replaces wake with a fake; this is the real one


def scheduled(device):
    return wake(device, switch_tv_mode=True)


# Presence wake and the owner's buttons: hands off.


def test_a_presence_wake_signal_that_lands_in_tv_mode_is_left_alone(tmp_path, monkeypatch):
    device, fake, _, sent = rig(tmp_path, monkeypatch, [None, ("on", "off")])
    assert device.presence_wake().result == "tv-mode"
    assert fake.art_calls == [] and not fake.keys and len(sent) == 1


def test_a_presence_key_that_lands_in_tv_mode_is_left_alone(tmp_path, monkeypatch):
    device, fake, _, sent = rig(tmp_path, monkeypatch, [("standby", "on"), ("standby", "on"), ("on", "off")])
    assert device.presence_wake().result == "tv-mode"
    assert fake.keys == [("click", "KEY_POWER")] and fake.art_calls == [] and not sent


def test_turn_screen_on_with_the_wake_signal_leaves_tv_mode_alone(tmp_path, monkeypatch):
    device, fake, _, _ = rig(tmp_path, monkeypatch, [None, None, ("on", "off")])
    monkeypatch.setattr(device, "wake", lambda **options: Television.wake(device, **options))
    assert device.screen_on().result == "watching"
    assert fake.art_calls == [] and not fake.keys


def test_turn_on_now_leaves_tv_mode_alone(tmp_path, monkeypatch):
    device, fake, _, _ = rig(tmp_path, monkeypatch, [("standby", "off"), ("on", "off")])
    assert wake(device) is False  # Controller.wake_screen calls wake() with no options
    assert fake.art_calls == []


# Scheduled wake: Television.wake(switch_tv_mode=True).


def test_a_scheduled_wake_from_standby_that_lands_in_tv_mode_is_switched_once(tmp_path, monkeypatch):
    device, fake, _, sent = rig(tmp_path, monkeypatch, [("standby", "off"), ("on", "off")])
    assert scheduled(device) is True
    assert fake.art_calls == [True] and not fake.keys and len(sent) == 1
    assert "switched" in device.phases


def test_a_failed_art_mode_request_raises_tv_mode_and_sends_no_key(tmp_path, monkeypatch):
    device, fake, _, _ = rig(tmp_path, monkeypatch, [None, None, ("on", "off")], fails=True)
    with pytest.raises(WakeError, match="tv-mode"):
        scheduled(device)
    assert fake.art_calls == [True] and not fake.keys


def test_a_switch_that_does_not_take_raises_tv_mode(tmp_path, monkeypatch):
    device, fake, _, _ = rig(tmp_path, monkeypatch, [None, None, ("on", "off")], works=False)
    with pytest.raises(WakeError, match="tv-mode"):
        scheduled(device)
    assert fake.art_calls == [True] and not fake.keys


def test_one_missed_reply_before_the_wake_is_not_off(tmp_path, monkeypatch):
    # A watched TV with a network blip: no answer once, then TV mode. No packet and no switch.
    device, fake, _, sent = rig(tmp_path, monkeypatch, [None, ("on", "off")])
    assert scheduled(device) is False
    assert fake.art_calls == [] and not sent and not fake.keys


def test_no_answer_then_standby_before_the_wake_counts_as_off(tmp_path, monkeypatch):
    device, fake, _, sent = rig(tmp_path, monkeypatch, [None, ("standby", "off"), ("on", "off")])
    assert scheduled(device) is True
    assert fake.art_calls == [True] and not fake.keys and len(sent) == 1


def test_no_answer_then_an_unknown_state_before_the_wake_is_not_off(tmp_path, monkeypatch):
    device, fake, _, _ = rig(tmp_path, monkeypatch, [None, ("on", ""), ("on", "off")])
    assert scheduled(device) is False
    assert fake.art_calls == [] and not fake.keys


def test_a_tv_someone_watches_before_the_wake_is_left_alone(tmp_path, monkeypatch):
    device, fake, _, sent = rig(tmp_path, monkeypatch, [("on", "off")])
    assert scheduled(device) is False
    assert fake.art_calls == [] and not sent and not fake.keys


def test_an_unknown_state_before_the_wake_is_left_alone(tmp_path, monkeypatch):
    # It answers with power on and no Art Mode reply: unknown, not off. Then TV mode: someone may watch.
    device, fake, _, _ = rig(tmp_path, monkeypatch, [("on", ""), ("on", "off")])
    assert scheduled(device) is False
    assert fake.art_calls == [] and not fake.keys


def test_a_scheduled_wake_that_reaches_art_mode_by_itself_gets_no_request(tmp_path, monkeypatch):
    # The boot race: the first reading after the packet is TV mode, the next is Art Mode.
    device, fake, _, _ = rig(tmp_path, monkeypatch, [("standby", "off"), ("on", "off"), ("on", "on")])
    assert scheduled(device) is True
    assert fake.art_calls == [] and "switched" not in device.phases


def test_a_slow_start_with_unclear_replies_then_tv_mode_gets_one_request(tmp_path, monkeypatch):
    # No answer twice, then answers without a clear state through the checks, then TV mode.
    states = [None, None, *[("on", "")] * 9, ("on", "off")]
    device, fake, _, _ = rig(tmp_path, monkeypatch, states)
    assert scheduled(device) is True
    assert fake.art_calls == [True] and not fake.keys


def test_a_tv_that_turns_back_to_standby_gets_no_request(tmp_path, monkeypatch):
    device, fake, _, _ = rig(tmp_path, monkeypatch, [("standby", "off"), ("on", "off"), ("standby", "on")])
    with pytest.raises(WakeError, match="not-confirmed"):
        scheduled(device)
    assert fake.art_calls == []


def test_an_unknown_state_after_the_wake_never_forces_art_mode(tmp_path, monkeypatch):
    device, fake, _, _ = rig(tmp_path, monkeypatch, [("standby", "off"), ("on", "off"), ("on", "")])
    with pytest.raises(WakeError, match="not-confirmed"):
        scheduled(device)
    assert fake.art_calls == []


# The scheduled wake's result text and Health row.


def test_a_wake_that_ends_in_tv_mode_has_its_own_text_and_no_retry(configs, library, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    controller, screen = setup(configs, library, monkeypatch)

    def lands_in_tv_mode(*, checks=6, switch_tv_mode=False):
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
    assert ours["title"] == "Last turn-on at 7:00 AM ended in TV mode, not Art Mode"
    assert "press the power button on the TV's remote once" in ours["detail"]
    assert theirs["title"] == "Last turn-on was skipped because someone was watching TV"


def test_a_switched_wake_says_so(configs, library, monkeypatch):
    controller, screen = setup(configs, library, monkeypatch)
    screen.phases = {}
    original = screen.wake

    def switched(*, checks=6, switch_tv_mode=False):
        screen.phases["switched"] = 1.0
        return original(checks=checks)
    screen.wake = switched
    controller.tick(at("07:00"))
    assert library.state("wake_result") == "Wake confirmed at 07:00 after a switch from TV mode"



def test_only_the_first_scheduled_try_switches(configs, library, monkeypatch):
    controller, screen = setup(configs, library, monkeypatch)
    calls = []

    def missed(*, checks=6, switch_tv_mode=False):
        calls.append((checks, switch_tv_mode))
        raise WakeError("not-confirmed")
    screen.wake = missed
    controller.wake_if_due(at("07:00"))
    controller.wake_if_due(at("07:01"))  # the retry: one burst, a short check, no switch
    assert calls == [(6, True), (1, False)]
