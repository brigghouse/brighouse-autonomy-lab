"""The policy comparison reads source text, so its predicates have to be tested.

A regex over C++ that is never shown a counter-example is a guess. These tests give the
comparison small, hand-written acceptance callbacks whose policy is known, and check it
says what the policy is -- including the case the pull request creates, where the
exemption survives but is conditional.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import p5_policy_diff as diff  # noqa: E402

AP_UNCONDITIONAL = """
static const uint32_t accept_list[] = {
    MAVLINK_MSG_ID_RADIO_STATUS,
    MAVLINK_MSG_ID_RADIO
};

static bool accept_unsigned_callback(const mavlink_status_t *status, uint32_t msgId)
{
    if (status == mavlink_get_channel_status(MAVLINK_COMM_0)) {
        // always accept channel 0, assumed to be secure channel
        return true;
    }
    for (uint8_t i=0; i<ARRAY_SIZE(accept_list); i++) {
        if (accept_list[i] == msgId) {
            return true;
        }
    }
    return false;
}

void GCS_MAVLINK::handle_setup_signing(const mavlink_message_t &msg) const
{
    if (hal.util->get_soft_armed()) {
        return;
    }
    signing_key_save(key);
}
"""

AP_CONDITIONAL = AP_UNCONDITIONAL.replace(
    """    if (status == mavlink_get_channel_status(MAVLINK_COMM_0)) {
        // always accept channel 0, assumed to be secure channel
        return true;
    }""",
    """    if (status == mavlink_get_channel_status(MAVLINK_COMM_0)) {
        const GCS_MAVLINK *chan0 = gcs().chan(0);
        if (chan0 != nullptr && chan0->port_is_usb()) {
            return true;
        }
    }""")


def _ap_tree(tmp_path: Path, text: str) -> Path:
    p = tmp_path / "libraries/GCS_MAVLink"
    p.mkdir(parents=True)
    (p / "GCS_Signing.cpp").write_text(text)
    return tmp_path


def test_unconditional_channel0_exemption_is_detected(tmp_path):
    r = diff.analyse_ardupilot(_ap_tree(tmp_path, AP_UNCONDITIONAL))
    assert r["exemption_is_per_channel"] is True
    assert r["channel0_exempt_unconditionally"] is True
    assert r["channel0_exempt_only_when_usb"] is False


def test_conditional_channel0_exemption_is_detected(tmp_path):
    """With the pull request the exemption is still per-channel, but no longer blanket."""
    r = diff.analyse_ardupilot(_ap_tree(tmp_path, AP_CONDITIONAL))
    assert r["exemption_is_per_channel"] is True
    assert r["channel0_exempt_unconditionally"] is False
    assert r["channel0_exempt_only_when_usb"] is True


def test_the_allow_list_is_read_not_assumed(tmp_path):
    r = diff.analyse_ardupilot(_ap_tree(tmp_path, AP_UNCONDITIONAL))
    assert r["unsigned_allow_list"] == ["RADIO", "RADIO_STATUS"]


def test_a_setup_signing_handler_without_a_signed_check_is_detected(tmp_path):
    r = diff.analyse_ardupilot(_ap_tree(tmp_path, AP_UNCONDITIONAL))
    assert r["setup_signing_checks_signed_flag"] is False
    assert r["setup_signing_checks_armed"] is True


def test_a_setup_signing_handler_with_a_signed_check_is_detected(tmp_path):
    """The predicate must be able to come out the other way, or it measures nothing."""
    guarded = AP_UNCONDITIONAL.replace(
        "    signing_key_save(key);",
        "    if (!(msg.incompat_flags & MAVLINK_IFLAG_SIGNED)) { return; }\n"
        "    signing_key_save(key);")
    r = diff.analyse_ardupilot(_ap_tree(tmp_path, guarded))
    assert r["setup_signing_checks_signed_flag"] is True


def test_body_extraction_is_brace_balanced(tmp_path):
    body = diff.body(AP_UNCONDITIONAL, "accept_unsigned_callback(const mavlink_status_t")
    assert body.startswith("{") and body.endswith("}")
    assert body.count("{") == body.count("}")
    # the handler that follows must not leak into the callback's body
    assert "handle_setup_signing" not in body


def test_a_missing_function_is_an_error_not_a_false_negative(tmp_path):
    with pytest.raises(SystemExit):
        diff.body("int main() { return 0; }", "accept_unsigned_callback")


def test_the_committed_comparison_still_describes_the_sources():
    """Guard against the recorded result drifting from the script that produced it."""
    import json
    p = REPO / "results/p5-policy-diff/policy-diff.json"
    if not p.exists():
        pytest.skip("comparison not generated in this checkout")
    d = json.loads(p.read_text())
    assert d["ardupilot"]["exemption_is_per_channel"] is True
    assert d["px4"]["exemption_is_per_channel"] is False
    assert d["px4"]["blank_key_requires_signed_message"] is True
    assert "HEARTBEAT" in d["px4"]["unsigned_allow_list"]
