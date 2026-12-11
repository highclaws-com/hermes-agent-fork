"""The profile .env's password-manager sessions are scrubbed from model-facing text, even with
``security.redact_secrets`` off, and a rewritten .env is picked up without a restart."""
import os


def test_password_manager_sessions_are_scrubbed_and_reloaded(tmp_path, monkeypatch):
    from agent.redact import redact_sensitive_text

    home = tmp_path / ".hermes"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    env = home / ".env"
    env.write_text("BW_SESSION=bw-session-value\nOP_SERVICE_ACCOUNT_TOKEN=op-token-value\nOTHER=kept\n")

    text = redact_sensitive_text("bw-session-value op-token-value kept")
    assert "bw-session-value" not in text and "op-token-value" not in text and "kept" in text

    env.write_text("BW_SESSION=rotated-session\n")
    os.utime(env, ns=(1, 1))
    assert "rotated-session" not in redact_sensitive_text("rotated-session")
    assert redact_sensitive_text("bw-session-value") == "bw-session-value"
