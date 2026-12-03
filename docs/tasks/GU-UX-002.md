# GU-UX-002 — Installation and launch experience

Implementation stages INSTALL-01–10 passed CI 45898603164 (all six jobs). Manual acceptance remains open.

| Stage | Implemented scope |
| --- | --- |
| INSTALL-01 | Unified add-game entry and explicit routing |
| INSTALL-02 | Reversible source/review wizard |
| INSTALL-03 | Bounded file-signature detection; manual review for unknown inputs |
| INSTALL-04 | Conservative installed-Proton recommendations and manual choice |
| INSTALL-05 | Read-only installer prerequisite checks |
| INSTALL-06 | Installer lifecycle, elapsed time, cancellation and last log |
| INSTALL-07 | Explainable EXE suggestion with ambiguity handling |
| INSTALL-08 | Read-only game readiness preview |
| INSTALL-09 | Library play preflight and actionable blocker routes |
| INSTALL-10 | Cross-workflow regression and manual validation checklist |

## Manual acceptance checklist

- Add installed EXE and folder; cancel each chooser and confirm no new library record.
- Detect ZIP, multipart archive, ISO and installer; confirm extraction destination and inspect results.
- Select an installed Proton; verify missing UMU and invalid GPU block installation.
- Install a trusted test application via real UMU; observe elapsed time, log, cancel and exit status.
- Review candidate EXEs and import only after confirmation; preserve original installation prefix.
- Open game readiness; inspect missing tools, invalid paths and first-launch prefix warning.
- Launch a trusted game after confirmation; inspect diagnostic report and verify cancellation.
- Repeat on physical desktop in Russian and English; check theme, layout and navigation.

## Limitations

The wizard routes into existing workflows, not a single end-to-end transaction. File classification and EXE ranking are heuristic. New-game Proton suggestions do not establish compatibility. Host Vulkan/runtime compatibility and exact required installation size are not certified. External installer percentage is unknown. No automatic dependency installation, execution, or unattended retry. Real UMU and commercial game validation are not certified by synthetic fixtures.
