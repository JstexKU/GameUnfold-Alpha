# Alpha owner acceptance — pending

Final RC `50cb11e9ccb1953855db9ca6e3b2f7f3b14608b7`, [artifact 15654123767](https://github.com/JstexKU/GameUnfold/actions/runs/46968684939/artifacts/15654123767), SHA256 `5760992629bdcc3649b404f61a3f8513f04090ce6ba4ea78d54e4cef724f0bcd`. Physical owner decision **PENDING**. See [final RC](ALPHA_FINAL_RC.md).

Prior candidate a728030e13285c27e7998afc1b7bf1dc2aaff1c9 is pinned to Arch CI 46953165250, artifact 15645910432. Exact package SHA256 is `18dc0c927968355ecc16a0308ff68da109ada251d334e45830e669c1fecfe079`. Local and CI technical evidence and the disposable signing rehearsal are recorded in [the audit](ALPHA_CODEX_AUDIT.md). Security, source acceptance, physical owner acceptance and production signing remain pending.

Previous candidate 0eaaef2165a1d43f8c77eb85c7ed01eab147e2d6 is retained as historical evidence (Arch 46760729171, artifact 15547322542, exact review 46840667694). Use the current package for this checklist.

Historical candidate revision: e51e400a8f76d1f8c8e649e04d6c6aa1f5f05987. Version 0.1.0a1. Arch build 46735131468, artifact 15536405119 (private, unsigned). Exact review 46738779581. Test signature rehearsal 46740975037 passed. No public authorization.

## Owner decisions

- Logo terms: OWNER_CONFIRMED GPL-3.0-only for both project-owned SVG logos. Preserve third-party fixture terms; do not assume a blanket GPL grant.
- Signing: owner-local custody approved; actual OpenPGP fingerprint, backup, expiry/revocation and signatures remain pending. Provide only the public key and independently verified fingerprint; never share private key/passphrase. Do not reuse disposable CI keys.
- Security and source review: resolve applicable native/transitive and downloaded runtime findings, fixture terms and source delivery obligations before release signing.

## Physical checklist (exact approved candidate; no automatic PASS)

| Check | Result |
| --- | --- |
| Verify trusted signature and manifest, native install/upgrade from prior version | PENDING |
| Launch, RU/EN, normal and compact layouts | PENDING |
| Steam import, covers and trusted local EXE | PENDING |
| Proton/UMU, actual game, DXVK/VKD3D, GPU | PENDING |
| GameMode/MangoHud, stop and close | PENDING |
| Torrent, archive/installer, saves | PENDING |
| Private profile backup/restore and library repair on disposable data | PENDING |
| Uninstall/reinstall preserves user files | PENDING |

Use a separate test account and backed-up saves. Record exact package SHA256, revision, OS, driver and observed result for each applicable check. Do not bypass signature policy. See PHYSICAL_ACCEPTANCE.md for full scenarios. A previous 12/12 compact owner report is useful history, not acceptance of these exact bytes.

Final decision: PENDING. No release tag, merge, or publication authorized by this document.

Local key generation and custody instructions: [ALPHA_LOCAL_SIGNING.md](ALPHA_LOCAL_SIGNING.md). Actual fingerprint and signatures remain pending.

## Capture GPU evidence in the regular desktop terminal

Use the owner desktop user and a disposable profile. The following diagnostic
commands write only to a new directory:

```sh
report=$(mktemp -d --tmpdir gameunfold-gpu.XXXXXXXX)
{
  lspci -nn | grep -Ei 'vga|3d controller'
  nvidia-smi --query-gpu=name,driver_version,pci.bus_id --format=csv
  vulkaninfo --summary
  glxinfo -B
  pacman -Q lib32-vulkan-icd-loader lib32-nvidia-utils
  python -c 'from PySide6.QtCore import qVersion; print(qVersion())'
} >"$report/platform.txt" 2>&1
printf '%s
' "$report/platform.txt"
```

With a verified installed package, use a separate profile with
`XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_CACHE_HOME` and `XDG_STATE_HOME`
under that directory. Use copied test saves and trusted fixtures. For a D3D11
launch capture DXVK evidence, for D3D12 capture VKD3D evidence, and during each
run collect `nvidia-smi pmon -c 10` and the GameUnfold GPU report. Verify
GameMode registration and actual MangoHud display, then stop from the launcher
and confirm that processes exited and the test prefix remains intact. For MSI,
run the existing project WXS fixture for x86 and x64 against disposable prefixes
with both Proton providers and capture the process exit plus installer logs.
Review captures for sensitive paths before sharing.
