"""Secret detection: kinds, lines, placeholders, and the value never leaking."""

from __future__ import annotations

from pathlib import Path

import pytest

from codemap.core.scanner import analyze_file, detect_secrets, discover, scan

# Fake values assembled at runtime so this test file itself does not contain literal secrets.
FAKE = {
    "aws_access_key": "AKIA" + "Q7ZT3XW9RB2LMN4P",
    "github_token": "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8",
    "slack_token": "xoxb-" + "123456789012-abcdefABCDEF",
    "google_api_key": "AIza" + "SyA1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q",
    "stripe_key": "sk_live_" + "4eC39HqLyjWDarjtT1zdp7dc",
    "jwt": "eyJ" + "hbGciOiJIUzI1NiJ9" + ".eyJ" + "zdWIiOiIxMjM0NTY3ODkwIn0" + "." + "dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U",
}
GENERIC_VALUE = "q8Zr" + "Lw2Kp9Vx4Mn7"
PRIVATE_KEY_HEADER = "-----BEGIN " + "RSA PRIVATE KEY-----"


def _all_values() -> list[str]:
    return [*FAKE.values(), GENERIC_VALUE, PRIVATE_KEY_HEADER.split()[-1]]


@pytest.mark.parametrize("kind", sorted(FAKE))
def test_token_kinds(kind):
    text = f"line one\nvalue = '{FAKE[kind]}'\n"
    findings = detect_secrets(text, "conf/settings.py")
    assert (2, kind) in {(f.line, f.kind) for f in findings}
    assert all(f.rel_path == "conf/settings.py" for f in findings)


def test_private_key():
    text = f"x\n\n{PRIVATE_KEY_HEADER}\nMIIEow\n-----END RSA PRIVATE KEY-----\n"
    assert [(f.line, f.kind) for f in detect_secrets(text, "k.txt")] == [(3, "private_key")]


@pytest.mark.parametrize(
    "line",
    [
        f'API_KEY = "{GENERIC_VALUE}"',
        f"db_password: '{GENERIC_VALUE}'",
        f'"client_secret": "{GENERIC_VALUE}"',
        f'const authToken = "{GENERIC_VALUE}";',
        f'$passwd = "{GENERIC_VALUE}";',
    ],
)
def test_generic_api_key(line):
    findings = detect_secrets(line + "\n", "a.txt")
    assert [(f.line, f.kind) for f in findings] == [(1, "generic_api_key")]


@pytest.mark.parametrize(
    "line",
    [
        'API_KEY = ""',
        'API_KEY = "xxxxxxxxxxxx"',
        'password = "changeme123"',
        'api_key = "your_api_key_here"',
        'token = "<insert-token>"',
        'secret = "${SECRET_FROM_ENV}"',
        'password = os.environ["DB_PASSWORD"]',
        'token = get_token()',
        'if password == "something_long"',
        'aws = "AKIAIOSFODNN7EXAMPLE"',
        'token_url = "https://example.org/oauth/token"',
        "password = 'short'",
    ],
)
def test_placeholders_and_non_secrets_ignored(line):
    assert detect_secrets(line + "\n", "a.py") == []


def test_one_finding_per_kind_and_line_sorted():
    text = f"a = '{FAKE['aws_access_key']}' b = '{FAKE['aws_access_key']}'\nnothing\n{PRIVATE_KEY_HEADER}\n"
    findings = detect_secrets(text, "x")
    assert [(f.line, f.kind) for f in findings] == [(1, "aws_access_key"), (3, "private_key")]


def test_secret_values_never_returned(tmp_path: Path):
    lines = [f"k{i} = '{v}'" for i, v in enumerate(FAKE.values())]
    lines.append(f'api_key = "{GENERIC_VALUE}"')
    lines.append(PRIVATE_KEY_HEADER)
    text = "\n".join(lines) + "\n"
    (tmp_path / "config.py").write_text(text, encoding="utf-8")
    (tmp_path / ".env").write_text(f"SECRET_TOKEN={FAKE['github_token']}\n", encoding="utf-8")

    findings = detect_secrets(text, "config.py")
    assert {f.kind for f in findings} >= set(FAKE) | {"generic_api_key", "private_key"}

    scans = list(scan(tmp_path))
    discovered = discover(tmp_path)
    blobs = [repr(findings), repr(scans), repr(discovered), repr([analyze_file(tmp_path, f) for f in discovered.files])]
    for blob in blobs:
        for value in _all_values():
            assert value not in blob
            assert value[4:16] not in blob  # no fragment either
    env = next(s for s in scans if s.file.rel_path == ".env")
    assert env.file.is_sensitive
    assert {f.kind for f in env.secrets} >= {"sensitive_file", "github_token"}


def test_python_sample_fake_key_detected():
    root = Path(__file__).resolve().parents[2] / "samples" / "python-app"
    cfg = next(s for s in scan(root) if s.file.rel_path == "shop/config.py")
    assert [f.kind for f in cfg.secrets] == ["aws_access_key"]
    assert "AKIA" not in repr(cfg)


def test_long_lines_are_fast():
    import time

    blob = ("a" * 200_000 + "\n") * 5 + "token" * 50_000
    start = time.perf_counter()
    detect_secrets(blob, "min.js")
    assert time.perf_counter() - start < 5
