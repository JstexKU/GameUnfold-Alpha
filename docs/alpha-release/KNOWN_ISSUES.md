# Known limitations and open acceptance

## v0.1.0-alpha.1 (d249e34)

- Supported scope: updated Arch/CachyOS x86_64 with patched Qt 6.12.1 or equivalent and system UMU. Managed UMU Launcher remains paused. External Proton and runtimes are obtained separately. Wine runs with user permissions and provides no sandbox. Use trusted games and runtime sources.
- Test launches use a separate prefix and can require Windows components. The -dx11 argument was observed in the process chain. DXVK rendering in the new test prefix remains untested. Historical MSI exit 225 is not reproduced.
- Narrow windows can clip some buttons and the advanced-tools heading. Further clarification of test arguments and separate prefixes is deferred. Full physical lifecycle, backup/restore, torrent, archives/installers, controllers, Steam Deck and other distributions were outside the short acceptance scope.
