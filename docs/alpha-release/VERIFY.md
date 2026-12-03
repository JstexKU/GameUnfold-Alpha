# Verify GameUnfold v0.1.0-alpha.1

Check the public fingerprint against a trusted copy published independently of the files.

- OpenPGP fingerprint: `B765965AAF240C63F64D66DA8335B81DB9832856`
- Arch package SHA256: `5a8bd06728d930bf2bab6c991e439c3220da6f79fc0c4b79e4083aa2af6fd154`
- Corresponding Source SHA256: `01aea054196f1602e39f92a1678a698cc7efbd8d1cd24fb906873cc0a531ddb7`
- PKGBUILD SHA256: `2f13d0c9bceeac5aa651b18e2cf31be558ce68f6db593423f2609375bff98112`

From the directory containing the downloaded release assets:

```sh
sha256sum --strict -c SHA256SUMS
gpg --show-keys --with-fingerprint gameunfold-public.asc
keydir=$(mktemp -d)
gpg --homedir "$keydir" --dearmor --output "$keydir/public.gpg" gameunfold-public.asc
pkg=gameunfold-0.1.0a1-1-x86_64.pkg.tar.zst
gpgv --homedir "$keydir" --keyring "$keydir/public.gpg" "$pkg.sig" "$pkg"
gpgv --homedir "$keydir" --keyring "$keydir/public.gpg" source-delivery.json.sig source-delivery.json
gpgv --homedir "$keydir" --keyring "$keydir/public.gpg" release-manifest.json.sig release-manifest.json
```

If any check fails, stop. Follow INSTALL.md for the trusted pacman installation. The manually attached corresponding source archive is the exact build source, pinned above. GitHub also generates its own source archives from the tag.
