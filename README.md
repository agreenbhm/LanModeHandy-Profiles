# Lan Mode Handy profile catalog

Printer, process and filament profiles in OrcaSlicer format, for the Lan Mode Handy Android app. Rebuilt nightly from
[SimplyPrint/slicer-profiles-db](https://github.com/SimplyPrint/slicer-profiles-db) by `build_catalog.py` and published as
the `catalog` release of this repository.

- `index.json`: every printer model (nozzles, bed size, height, the start macro its start G-code calls) and the pack that holds its profiles.
- `<model>-<hash>.json.gz`: one pack per printer model with its machine, process and filament profiles, flat (no inheritance) and ready for the slicer.
- `shared-<hash>.json.gz`: generic filaments that fit every printer.

Run it yourself: `python build_catalog.py --out dist` (standard library only).

See NOTICE.md for where the data comes from and under what terms.

Licence question to SimplyPrint: https://github.com/SimplyPrint/slicer-profiles-db/issues/16
