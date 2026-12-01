"""Tests for credential redaction."""

from __future__ import annotations

from mcp_vyos.redaction import REDACTED, redact_credentials, redact_text


def test_redact_nested_config_keys():
    config = {
        "interfaces": {
            "wireguard": {
                "wg0": {
                    "private-key": "SECRETPRIV",
                    "public-key": "PUBLICOK",
                    "peer": {"p1": {"preshared-key": "PSK", "public-key": "PEERPUB"}},
                }
            }
        },
        "service": {"https": {"api": {"keys": {"id": {"X": {"key": "APIKEY"}}}}}},
    }
    red = redact_credentials(config)

    wg = red["interfaces"]["wireguard"]["wg0"]
    assert wg["private-key"] == REDACTED
    assert wg["public-key"] == "PUBLICOK"
    assert wg["peer"]["p1"]["preshared-key"] == REDACTED
    assert wg["peer"]["p1"]["public-key"] == "PEERPUB"
    assert red["service"]["https"]["api"]["keys"]["id"]["X"]["key"] == REDACTED
    # Original is not mutated.
    assert config["interfaces"]["wireguard"]["wg0"]["private-key"] == "SECRETPRIV"


def test_redact_set_command_lines():
    text = (
        "set service https api keys id ID key 'PLAINTEXTKEY'\n"
        "set interfaces wireguard wg0 private-key 'xZ123'\n"
        "set vpn ipsec site-to-site peer P authentication pre-shared-secret 'topsecret'\n"
        "set system login user vyos authentication public-keys k type 'ssh-ed25519'\n"
        "set interfaces ethernet eth0 address '192.0.2.1/24'\n"
    )
    red = redact_text(text)

    assert "PLAINTEXTKEY" not in red
    assert "xZ123" not in red
    assert "topsecret" not in red
    # public-keys ... type is not a secret and must survive.
    assert "ssh-ed25519" in red
    # Non-secret values survive.
    assert "192.0.2.1/24" in red


def test_redact_pem_private_key():
    text = (
        "-----BEGIN PRIVATE KEY-----\nMIIBVAIBADAN\n-----END PRIVATE KEY-----\n"
    )
    red = redact_text(text)
    assert "MIIBVAIBADAN" not in red
    assert "BEGIN PRIVATE KEY" in red
