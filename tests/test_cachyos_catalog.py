from gameunfold.runners.cachyos_catalog import BASE, parse_catalog

TAG = "cachyos-11.0-20261015-slr"


def item(architecture="x86_64"):
    stem = f"proton-{TAG}-{architecture}"
    archive = stem + ".tar.xz"
    checksum = stem + ".sha512sum"
    base = BASE + TAG + "/"
    return {
        "tag_name": TAG, "draft": False, "prerelease": False,
        "assets": [
            {"name": archive, "size": 123, "digest": "sha256:" + "a" * 64,
             "browser_download_url": base + archive},
            {"name": checksum, "browser_download_url": base + checksum},
        ],
    }


def test_official_catalog_and_variants():
    first = item()
    second = item("x86_64_v3")
    first["assets"].extend(second["assets"])
    result = parse_catalog([first, first, item("arm64"), {**first, "prerelease": True}])
    assert len(result) == 2
    assert result[0].archive.endswith("x86_64.tar.xz")
    assert result[1].archive.endswith("x86_64_v3.tar.xz")
    assert result[0].sha256 == "a" * 64


def test_catalog_rejects_wrong_host_missing_digest_and_checksum():
    payload = item()
    payload["assets"][0]["browser_download_url"] = "https://example.com/file"
    assert not parse_catalog([payload])
    payload = item()
    del payload["assets"][0]["digest"]
    assert not parse_catalog([payload])
    payload = item()
    payload["assets"].pop()
    assert not parse_catalog([payload])
    assert not parse_catalog([None, {"tag_name": "../bad"}, {"tag_name": TAG, "assets": None}])
