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

void GCS_MAVLINK::load_signing_key(void)
{
    struct SigningKey key;
    if (!signing_key_load(key)) {
        return;
    }
    bool all_zero = (key.timestamp == 0);
    if (all_zero) {
        _channel_status.signing = nullptr;
        _channel_status.signing_streams = nullptr;
    } else {
        _channel_status.signing = &signing;
    }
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


def test_a_firmware_that_always_checks_signatures_is_detected(tmp_path):
    """The before-a-key predicate must be able to come out false, or it measures nothing."""
    always = AP_UNCONDITIONAL.replace(
        """    if (all_zero) {
        _channel_status.signing = nullptr;
        _channel_status.signing_streams = nullptr;
    } else {
        _channel_status.signing = &signing;
    }""",
        "    _channel_status.signing = &signing;")
    r = diff.analyse_ardupilot(_ap_tree(tmp_path, always))
    assert r["accepts_everything_before_a_key_exists"] is False


def test_the_before_a_key_predicate_reads_the_loader_not_the_whole_file(tmp_path):
    r = diff.analyse_ardupilot(_ap_tree(tmp_path, AP_UNCONDITIONAL))
    assert r["accepts_everything_before_a_key_exists"] is True


PX4_SIGN = """
static const uint32_t unsigned_messages[] = {
	MAVLINK_MSG_ID_HEARTBEAT,
	MAVLINK_MSG_ID_RADIO_STATUS
};

static const uint32_t unsigned_traffic_messages[] = {
	MAVLINK_MSG_ID_ADSB_VEHICLE,
	MAVLINK_MSG_ID_COLLISION
};

MavlinkSignControl::SetupSigningResult MavlinkSignControl::check_for_signing(const mavlink_message_t *msg)
{
	if (msg->msgid != MAVLINK_MSG_ID_SETUP_SIGNING) {
		return NOT_SETUP_SIGNING;
	}
	if (new_key_blank) {
		bool msg_is_signed = (msg->incompat_flags & MAVLINK_IFLAG_SIGNED);
		if (!msg_is_signed) {
			return BLANK_KEY_REJECTED;
		}
		return SIGNING_DISABLED;
	}
	memcpy(_mavlink_signing.secret_key, setup_signing.secret_key, MAVLINK_SECRET_KEY_LENGTH);
	_is_signing_initialized = true;
	return KEY_ACCEPTED;
}

bool MavlinkSignControl::accept_unsigned(uint32_t message_id, bool traffic_link)
{
	if (!_is_signing_initialized) {
		return true;
	}
	for (unsigned i = 0; i < 2; i++) {
		if (unsigned_messages[i] == message_id) {
			return true;
		}
	}
	return false;
}
"""

PX4_DISPATCH = """
void Mavlink::handle_message(mavlink_message_t *msg)
{
	if (msg->msgid != MAVLINK_MSG_ID_SETUP_SIGNING) {
		return;
	}
	if (vehicle_status.arming_state == vehicle_status_s::ARMING_STATE_ARMED) {
		return;
	}
	// SETUP_SIGNING must never be forwarded (MAVLink spec requirement): not forwarded
	_sign_control.check_for_signing(msg);
}
"""


def _px4_tree(tmp_path: Path, sign: str, dispatch: str) -> Path:
    p = tmp_path / "src/modules/mavlink"
    p.mkdir(parents=True)
    (p / "mavlink_sign_control.cpp").write_text(sign)
    (p / "mavlink_main.cpp").write_text(dispatch)
    return tmp_path


def test_px4_policy_has_no_channel_term(tmp_path):
    r = diff.analyse_px4(_px4_tree(tmp_path, PX4_SIGN, PX4_DISPATCH))
    assert r["exemption_is_per_channel"] is False
    assert r["unsigned_allow_list"] == ["HEARTBEAT", "RADIO_STATUS"]
    assert r["unsigned_allow_list_traffic_links"] == ["ADSB_VEHICLE", "COLLISION"]


def test_px4_blank_key_path_is_distinguished_from_the_replacement_path(tmp_path):
    r = diff.analyse_px4(_px4_tree(tmp_path, PX4_SIGN, PX4_DISPATCH))
    assert r["blank_key_requires_signed_message"] is True
    assert r["key_replacement_checks_signed_flag_locally"] is False


def test_px4_armed_check_must_be_in_the_setup_signing_branch(tmp_path):
    """An ARMING_STATE_ARMED anywhere else in a 4000-line file does not count."""
    elsewhere = ("void unrelated() { if (s.arming_state == vehicle_status_s::"
                 "ARMING_STATE_ARMED) { return; } }\n"
                 "void Mavlink::handle_message(mavlink_message_t *msg) {\n"
                 "\tif (msg->msgid != MAVLINK_MSG_ID_SETUP_SIGNING) { return; }\n"
                 "\t_sign_control.check_for_signing(msg);\n}\n")
    r = diff.analyse_px4(_px4_tree(tmp_path, PX4_SIGN, elsewhere))
    assert r["setup_signing_checks_armed"] is False
    r2 = diff.analyse_px4(_px4_tree(tmp_path / "b", PX4_SIGN, PX4_DISPATCH))
    assert r2["setup_signing_checks_armed"] is True
