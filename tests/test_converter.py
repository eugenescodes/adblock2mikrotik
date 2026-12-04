import os
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import MagicMock, mock_open, patch
from urllib.error import URLError

import pytest

from adblock2mikrotik import __version__, converter

# ------------------------------------------------------------------
# fetch_domains
# ------------------------------------------------------------------


@patch("adblock2mikrotik.converter.urlopen")
def test_fetch_domains_success(mock_urlopen: MagicMock) -> None:
    """Test fetch domains success."""
    mock_response = MagicMock()
    mock_response.__iter__.return_value = iter(
        [b"||example.com^", b"# comment", b"  ", b"||test.com^"]
    )
    mock_urlopen.return_value.__enter__.return_value = mock_response

    result, elapsed = converter.fetch_domains("http://fakeurl")
    assert result == ["example.com", "test.com"]
    assert isinstance(elapsed, float)
    mock_urlopen.assert_called_once_with("http://fakeurl", timeout=10)


@patch("adblock2mikrotik.converter.time.sleep")
@patch("adblock2mikrotik.converter.urlopen")
def test_fetch_domains_retries_then_fails(
    mock_urlopen: MagicMock,
    mock_sleep: MagicMock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test fetch domains retries then fails."""
    mock_urlopen.side_effect = URLError("Network error")

    result, elapsed = converter.fetch_domains("http://fakeurl")

    assert result == []
    assert isinstance(elapsed, float)
    assert mock_urlopen.call_count == 3
    assert mock_sleep.call_count == 2
    mock_sleep.assert_any_call(2)
    mock_sleep.assert_any_call(4)

    assert "Error fetching http://fakeurl after 3 attempts" in caplog.text


def test_fetch_domains_rejects_unsupported_url_scheme(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with patch("adblock2mikrotik.converter.urlopen") as mock_urlopen:
        result, elapsed = converter.fetch_domains("file:///etc/passwd")

    assert result == []
    assert isinstance(elapsed, float)
    mock_urlopen.assert_not_called()
    assert "Unsupported URL scheme" in caplog.text


# ------------------------------------------------------------------
# load_config
# ------------------------------------------------------------------


@pytest.fixture
def default_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create a temporary default config for fallback tests."""
    default_file = tmp_path / "config.toml.example"
    default_file.write_text(
        '[sources]\nurls = ["https://default.example/a.txt", "https://default.example/b.txt"]\n'
    )
    monkeypatch.setattr(converter, "_DEFAULT_CONFIG_FILE", default_file)
    return default_file


DEFAULT_URLS = [
    "https://default.example/a.txt",
    "https://default.example/b.txt",
]


def test_load_config_file_not_found(
    default_config: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Test load config file not found."""
    result = converter.load_config("nonexistent_config.toml")

    assert result == DEFAULT_URLS
    assert "not found" in caplog.text


def test_load_config_reads_urls(tmp_path: Path) -> None:
    """Reads URL list from a valid config.toml (no fallback needed)."""
    config = tmp_path / "config.toml"
    config.write_text(
        '[sources]\nurls = ["https://example.com/list1.txt", "https://example.com/list2.txt"]\n'
    )

    result = converter.load_config(config)

    assert result == [
        "https://example.com/list1.txt",
        "https://example.com/list2.txt",
    ]


def test_load_config_missing_urls_key_is_an_error(
    default_config: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Test load config missing urls key is an error."""
    config = tmp_path / "config.toml"
    config.write_text("[sources]\n# no urls key\n")

    result = converter.load_config(config)

    assert result == []
    assert "no usable" in caplog.text


def test_load_config_invalid_toml_is_an_error(
    default_config: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Test load config invalid toml is an error."""
    config = tmp_path / "config.toml"
    config.write_text("this is not valid toml ][[\n")

    result = converter.load_config(config)

    assert result == []
    assert "no usable" in caplog.text


@pytest.mark.parametrize(
    "content",
    [
        '[sources]\nurls = "https://example.com/list.txt"\n',  # not a list
        "[sources]\nurls = [1, 2]\n",  # list of non-strings
        "[sources]\nurls = []\n",  # empty list -> nothing to do
        'sources = "not a table"\n',  # [sources] is not a table at all
    ],
    ids=[
        "urls_is_string",
        "urls_has_non_strings",
        "urls_is_empty",
        "sources_is_not_a_table",
    ],
)
def test_load_config_rejects_malformed_sources(
    default_config: Path,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    content: str,
) -> None:
    """Test load config rejects malformed sources."""
    config = tmp_path / "config.toml"
    config.write_text(content)

    assert converter.load_config(config) == []
    assert "no usable" in caplog.text


def test_load_config_deduplicates_urls_preserving_order(
    default_config: Path, tmp_path: Path
) -> None:
    """Test load config deduplicates urls preserving order."""
    config = tmp_path / "config.toml"
    config.write_text(
        "[sources]\n"
        'urls = ["https://example.com/a.txt", "https://example.com/b.txt", '
        '"https://example.com/a.txt"]\n'
    )

    assert converter.load_config(config) == [
        "https://example.com/a.txt",
        "https://example.com/b.txt",
    ]


@pytest.mark.parametrize(
    "make_default_file",
    [
        lambda p: None,  # default file simply doesn't exist
        lambda p: p.write_text("[sources]\n# no urls key here either\n"),
    ],
    ids=["default_file_missing", "default_file_has_no_urls"],
)
def test_load_config_returns_empty_when_fallback_unavailable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    make_default_file: Callable[[Path], object],
) -> None:
    """Test load config returns empty when fallback unavailable."""
    default_file = tmp_path / "config.toml.example"
    make_default_file(default_file)
    monkeypatch.setattr(converter, "_DEFAULT_CONFIG_FILE", default_file)

    result = converter.load_config(tmp_path / "nonexistent_config.toml")

    assert result == []
    assert any(r.levelname == "ERROR" for r in caplog.records)


def test_bundled_default_config_is_valid() -> None:
    """Test bundled default config is valid."""
    urls = converter._read_source_urls(converter._DEFAULT_CONFIG_FILE)

    assert urls
    assert all(url.startswith("https://") for url in urls)
    assert urls == [
        "https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/adblock/pro.mini.txt",
        "https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/adblock/tif.mini.txt",
    ]


# ------------------------------------------------------------------
# _get_output_file
# ------------------------------------------------------------------


def test_get_output_file_default() -> None:
    """Returns 'hosts.txt' in CWD when OUTPUT_DIR is not set."""
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("OUTPUT_DIR", None)
        assert converter._get_output_file() == Path("hosts.txt")


def test_get_output_file_with_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Returns path inside OUTPUT_DIR when env var is set."""
    monkeypatch.setenv("OUTPUT_DIR", "/output")
    assert converter._get_output_file() == Path("/output/hosts.txt")


def test_source_name() -> None:
    """Test source name."""
    assert (
        converter._source_name("https://example.com/list1.txt") == "list1.txt"
    )
    assert (
        converter._source_name("https://example.com/a/b/list2.txt")
        == "list2.txt"
    )
    assert converter._source_name("https://example.com/") == ""


# ------------------------------------------------------------------
# main / write_output
# ------------------------------------------------------------------


@patch("adblock2mikrotik.converter.fetch_domains")
@patch("adblock2mikrotik.converter.load_config")
@patch("pathlib.Path.replace")
@patch(
    "adblock2mikrotik.converter.tempfile.NamedTemporaryFile",
    new_callable=mock_open,
)
def test_main(
    mock_file: MagicMock,
    mock_replace: MagicMock,
    mock_load_config: MagicMock,
    mock_fetch_domains: MagicMock,
    tmp_path: Path,
) -> None:
    """Test main."""
    mock_load_config.return_value = DEFAULT_URLS
    mock_fetch_domains.return_value = (
        [
            "example.com",
            "example.com",  # duplicate within one source
            "test.com",
        ],
        0.5,
    )
    mock_file.return_value.name = str(tmp_path / ".hosts.txt.unique.tmp")

    converter.main([])

    mock_file.assert_called_once()

    # Verify the temp file was atomically moved into place over
    # the real output file.
    mock_replace.assert_called_once_with(converter._get_output_file())

    # fetch_domains must be called once per source URL
    assert mock_fetch_domains.call_count == len(DEFAULT_URLS)

    handle = mock_file()
    written_text = "".join(
        call.args[0] for call in handle.write.call_args_list
    )

    assert "Title:" in written_text
    assert "0.0.0.0 example.com" in written_text
    assert (
        written_text.count("0.0.0.0 example.com") == 1
    )  # deduplicated globally
    assert "0.0.0.0 test.com" in written_text
    assert "# Converted 2 rules from this source" in written_text
    # First source converts 2 rules; all subsequent sources return
    # duplicates
    # -> 0 unique each
    assert (
        written_text.count("# Converted 0 rules from this source")
        == len(DEFAULT_URLS) - 1
    )


@patch("adblock2mikrotik.converter.fetch_domains")
@patch("adblock2mikrotik.converter.load_config")
@patch("pathlib.Path.replace")
@patch(
    "adblock2mikrotik.converter.tempfile.NamedTemporaryFile",
    new_callable=mock_open,
)
def test_main_distinct_unique_domains_per_source(
    mock_file: MagicMock,
    mock_replace: MagicMock,
    mock_load_config: MagicMock,
    mock_fetch_domains: MagicMock,
    tmp_path: Path,
) -> None:
    """Test main distinct unique domains per source."""
    mock_load_config.return_value = DEFAULT_URLS
    url_a, url_b = DEFAULT_URLS

    domains_by_url = {
        url_a: ["alpha.com", "shared.com"],
        url_b: ["beta.com", "shared.com"],  # shared.com repeats across sources
    }
    mock_fetch_domains.side_effect = lambda url: (domains_by_url[url], 0.1)
    mock_file.return_value.name = str(tmp_path / ".hosts.txt.unique.tmp")

    converter.main([])

    handle = mock_file()
    written_text = "".join(
        call.args[0] for call in handle.write.call_args_list
    )

    # Each source's own unique domain is present
    assert "0.0.0.0 alpha.com" in written_text
    assert "0.0.0.0 beta.com" in written_text

    # shared.com appears in both sources but must be written only
    # once overall
    assert written_text.count("0.0.0.0 shared.com") == 1
    assert "Total unique domains: 3" in written_text

    # First source (url_a): alpha.com + shared.com = 2 new domains.
    # Second source (url_b): beta.com is new, shared.com was
    # already seen = 1
    # new domain.
    assert "# Converted 2 rules from this source" in written_text
    assert "# Converted 1 rules from this source" in written_text


@patch("adblock2mikrotik.converter.fetch_domains")
@patch("adblock2mikrotik.converter.load_config")
@patch("pathlib.Path.open", new_callable=mock_open)
def test_main_unfetchable_source_fails_the_run(
    mock_file: MagicMock,
    mock_load_config: MagicMock,
    mock_fetch_domains: MagicMock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An empty source must fail without writing partial output."""
    mock_load_config.return_value = ["https://example.com/list.txt"]
    mock_fetch_domains.return_value = ([], 0.5)

    with pytest.raises(SystemExit) as excinfo:
        converter.main([])

    assert excinfo.value.code == 1
    mock_file.assert_not_called()
    assert "failed to fetch" in caplog.text
    assert "no domains fetched" in caplog.text


@patch("adblock2mikrotik.converter.fetch_domains")
@patch("adblock2mikrotik.converter.load_config")
@patch("pathlib.Path.open", new_callable=mock_open)
def test_main_unexpected_worker_error_propagates(
    mock_file: MagicMock,
    mock_load_config: MagicMock,
    mock_fetch_domains: MagicMock,
) -> None:
    """Test main unexpected worker error propagates."""
    mock_load_config.return_value = ["https://example.com/list.txt"]
    mock_fetch_domains.side_effect = RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        converter.main([])

    mock_file.assert_not_called()


@patch("adblock2mikrotik.converter.fetch_domains")
@patch("adblock2mikrotik.converter.load_config")
@patch("pathlib.Path.open", new_callable=mock_open)
def test_main_partial_source_failure_exits_nonzero(
    mock_file: MagicMock,
    mock_load_config: MagicMock,
    mock_fetch_domains: MagicMock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test main partial source failure exits nonzero."""
    url_ok = "https://example.com/ok.txt"
    url_bad = "https://example.com/bad.txt"
    mock_load_config.return_value = [url_ok, url_bad]
    mock_fetch_domains.side_effect = lambda url: (
        (["ads.example.com"], 0.1) if url == url_ok else ([], 0.1)
    )

    with pytest.raises(SystemExit) as excinfo:
        converter.main([])

    assert excinfo.value.code == 1
    mock_file.assert_not_called()
    assert "1 of 2 source(s) failed to fetch" in caplog.text
    assert url_bad in caplog.text


@patch("adblock2mikrotik.converter.load_config")
@patch("adblock2mikrotik.converter.fetch_domains")
@patch("pathlib.Path.open", new_callable=mock_open)
def test_main_no_sources_exits_before_conversion(
    mock_file: MagicMock,
    mock_fetch_domains: MagicMock,
    mock_load_config: MagicMock,
) -> None:
    """Test main no sources exits before conversion."""
    mock_load_config.return_value = []

    with pytest.raises(SystemExit) as excinfo:
        converter.main([])

    assert excinfo.value.code == 1
    mock_fetch_domains.assert_not_called()
    mock_file.assert_not_called()


# Parameterized tests for extract_domain validation
@pytest.mark.parametrize(
    ("rule", "expected"),
    [
        ("||example.com^", "example.com"),
        ("||example.com^$third-party", "example.com"),
        ("||example.com^  # comment", "example.com"),
        ("||Sub.DomAIN.ExAmPlE.cOm^", "sub.domain.example.com"),
    ],
)
def test_extract_domain_valid(rule: str, expected: str) -> None:
    """Test extraction of valid domains from AdBlock rules."""
    assert converter.extract_domain(rule) == expected


@pytest.mark.parametrize(
    "rule",
    [
        "",
        "# some comment",
        "|example.com^",
        "||invalid_domain^",
        "||example..com^",
        "||.example.com^",
        "||example.com.^",
    ],
)
def test_extract_domain_invalid(rule: str) -> None:
    """Test that invalid/unsupported Adblock rules return None."""
    assert converter.extract_domain(rule) is None


def test_write_output_direct(tmp_path: Path) -> None:
    """Test write output direct."""
    output_file = tmp_path / "hosts.txt"
    url = "https://example.com/list.txt"
    source_data = {url: ["example.com", "test.com"]}

    converter.write_output(output_file, source_data, 2)

    content = output_file.read_text()

    # check Header
    assert "Title:" in content
    assert "Last modified:" in content
    assert "# - https://example.com/list.txt" in content

    # check that the 0.0.0.0 prefix is successfully inserted during file
    # writing
    assert f"# Source: {url}" in content
    assert "0.0.0.0 example.com" in content
    assert "0.0.0.0 test.com" in content
    assert "# Converted 2 rules from this source" in content

    # Footer
    assert content.strip().endswith("Total unique domains: 2")


def test_write_output_no_leftover_temp_file(tmp_path: Path) -> None:
    """Test write output no leftover temp file."""
    output_file = tmp_path / "hosts.txt"
    source_data = {"https://example.com/list.txt": ["example.com"]}

    converter.write_output(output_file, source_data, 1)

    assert output_file.exists()
    assert list(tmp_path.glob(".*.tmp")) == []


def test_write_output_preserves_existing_file_on_failure(
    tmp_path: Path,
) -> None:
    """Test write output preserves existing file on failure."""
    output_file = tmp_path / "hosts.txt"
    output_file.write_text("previous good content\n")
    source_data = {"https://example.com/list.txt": ["example.com"]}

    with (
        patch(
            "adblock2mikrotik.converter.tempfile.NamedTemporaryFile",
            side_effect=OSError("disk full"),
        ),
        pytest.raises(OSError, match="disk full"),
    ):
        converter.write_output(output_file, source_data, 1)

    # Original file untouched, no leftover temp file
    assert output_file.read_text() == "previous good content\n"
    assert list(tmp_path.glob(".*.tmp")) == []


def test_write_output_removes_temp_file_on_mid_write_failure(
    tmp_path: Path,
) -> None:
    """Test write output removes temp file on mid write failure."""

    class FailingDomains(list[str]):
        def __iter__(self) -> Iterator[str]:
            raise OSError("disk full")

    output_file = tmp_path / "hosts.txt"
    output_file.write_text("previous good content\n")
    source_data: dict[str, list[str]] = {
        "https://example.com/list.txt": FailingDomains(["example.com"])
    }

    with pytest.raises(OSError, match="disk full"):
        converter.write_output(output_file, source_data, 1)

    assert output_file.read_text() == "previous good content\n"
    assert list(tmp_path.glob(".*.tmp")) == []


def test_write_output_concurrent_calls_use_distinct_temp_files(
    tmp_path: Path,
) -> None:
    output_file = tmp_path / "hosts.txt"
    barrier = Barrier(2)

    class SynchronizedDomains(list[str]):
        def __iter__(self) -> Iterator[str]:
            barrier.wait(timeout=5)
            return super().__iter__()

    source_data: list[dict[str, list[str]]] = [
        {"https://example.com/alpha.txt": SynchronizedDomains(["alpha.com"])},
        {"https://example.com/beta.txt": SynchronizedDomains(["beta.com"])},
    ]

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(converter.write_output, output_file, data, 1)
            for data in source_data
        ]
        for future in futures:
            future.result()

    entries = [
        line
        for line in output_file.read_text().splitlines()
        if line.startswith("0.0.0.0 ")
    ]
    assert entries in [["0.0.0.0 alpha.com"], ["0.0.0.0 beta.com"]]
    assert list(tmp_path.glob(".*.tmp")) == []


# ------------------------------------------------------------------
# Command-line interface
# ------------------------------------------------------------------


@patch("adblock2mikrotik.converter.fetch_domains")
def test_cli_version_exits_without_running(
    mock_fetch_domains: MagicMock, capsys: pytest.CaptureFixture[str]
) -> None:
    """Test cli version exits without running."""
    with pytest.raises(SystemExit) as excinfo:
        converter.main(["--version"])

    assert excinfo.value.code == 0
    assert capsys.readouterr().out.strip() == f"adblock2mikrotik {__version__}"
    mock_fetch_domains.assert_not_called()


@patch("adblock2mikrotik.converter.fetch_domains")
def test_cli_help_exits_without_running(
    mock_fetch_domains: MagicMock, capsys: pytest.CaptureFixture[str]
) -> None:
    """Test cli help exits without running."""
    with pytest.raises(SystemExit) as excinfo:
        converter.main(["--help"])

    assert excinfo.value.code == 0
    assert "--config" in capsys.readouterr().out
    mock_fetch_domains.assert_not_called()


@patch("adblock2mikrotik.converter.fetch_domains")
def test_cli_unknown_argument_is_rejected(
    mock_fetch_domains: MagicMock,
) -> None:
    """Test cli unknown argument is rejected."""
    with pytest.raises(SystemExit) as excinfo:
        converter.main(["--no-such-option"])

    assert excinfo.value.code == 2
    mock_fetch_domains.assert_not_called()


@patch("adblock2mikrotik.converter.fetch_domains")
def test_cli_missing_explicit_config_is_an_error(
    mock_fetch_domains: MagicMock,
    tmp_path: Path,
    default_config: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test cli missing explicit config is an error."""
    with pytest.raises(SystemExit) as excinfo:
        converter.main(["--config", str(tmp_path / "missing.toml")])

    assert excinfo.value.code == 1
    assert "not found" in caplog.text
    mock_fetch_domains.assert_not_called()


@patch("adblock2mikrotik.converter.fetch_domains")
def test_cli_config_and_output_options(
    mock_fetch_domains: MagicMock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Test cli config and output options."""
    monkeypatch.setenv("OUTPUT_DIR", str(tmp_path / "ignored"))
    config = tmp_path / "custom.toml"
    config.write_text('[sources]\nurls = ["https://example.com/custom.txt"]\n')
    output = tmp_path / "out" / "blocklist.txt"
    output.parent.mkdir()
    mock_fetch_domains.return_value = (["ads.example.com"], 0.1)

    converter.main(["-c", str(config), "-o", str(output), "-q"])

    mock_fetch_domains.assert_called_once_with(
        "https://example.com/custom.txt"
    )
    content = output.read_text()
    assert "# Source: https://example.com/custom.txt" in content
    assert "0.0.0.0 ads.example.com" in content
    assert not (tmp_path / "ignored").exists()


@patch("adblock2mikrotik.converter.fetch_domains")
def test_cli_dry_run_does_not_write(
    mock_fetch_domains: MagicMock,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test cli dry run does not write."""
    config = tmp_path / "config.toml"
    config.write_text('[sources]\nurls = ["https://example.com/list.txt"]\n')
    output = tmp_path / "hosts.txt"
    output.write_text("previous good content\n")
    mock_fetch_domains.return_value = (["ads.example.com"], 0.1)

    converter.main(["--dry-run", "-c", str(config), "-o", str(output)])

    mock_fetch_domains.assert_called_once()
    assert output.read_text() == "previous good content\n"
    assert list(tmp_path.glob(".*.tmp")) == []
    assert "Total unique domains across all sources: 1" in caplog.text
    assert "Dry run" in caplog.text


@patch("adblock2mikrotik.converter.fetch_domains")
def test_cli_dry_run_still_fails_on_unfetchable_source(
    mock_fetch_domains: MagicMock, tmp_path: Path
) -> None:
    """Test cli dry run still fails on unfetchable source."""
    config = tmp_path / "config.toml"
    config.write_text('[sources]\nurls = ["https://example.com/list.txt"]\n')
    mock_fetch_domains.return_value = ([], 0.1)

    with pytest.raises(SystemExit) as excinfo:
        converter.main(["--dry-run", "-c", str(config)])

    assert excinfo.value.code == 1
