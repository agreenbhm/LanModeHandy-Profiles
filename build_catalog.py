#!/usr/bin/env python3
"""
Builds the Lan Mode Handy profile catalog (OrcaSlicer format) from SimplyPrint's slicer-profiles-db bundle.

  build_catalog.py [--bundle profiles.spdb | --url URL] --out dist

Output (dist/):
  index.json            small: every printer model with its nozzles, bed, height and the pack that holds its profiles
  <model>-<hash>.json.gz  one pack per printer model: its machine (one per nozzle), process and filament profiles, each
                        already in the flat form the slicer reads (no inheritance), and named so that the
                        process/filament `compatible_printers` lists name this model's machines
  shared-<hash>.json.gz  the generic filaments that fit every printer

Only the standard library is used. Output is deterministic: the same bundle gives the same bytes.
"""
import argparse, gzip, hashlib, io, json, re, sys, urllib.request, zipfile, datetime, collections

BUNDLE_URL = "https://github.com/SimplyPrint/slicer-profiles-db/releases/download/profile-catalogues/profiles.spdb"
SCHEMA = 1
START_CALL = re.compile(r"^\s*(START_PRINT|PRINT_START|PRINT_START_MACRO|START_PRINT_MACRO)\b[^\n]*", re.M | re.I)


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")


def gz(data):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0, compresslevel=9) as f:
        f.write(data)
    return buf.getvalue()


def first(value):
    return value[0] if isinstance(value, list) and value else value


def bed_size(area):
    xs, ys = [], []
    for p in area or []:
        try:
            x, y = p.split("x")
            xs.append(float(x)); ys.append(float(y))
        except ValueError:
            pass
    return (round(max(xs) - min(xs)), round(max(ys) - min(ys))) if xs else (None, None)


# OrcaSlicer 2.5 plans extruder variants (direct drive / bowden, standard / high flow) in every profile. Profiles of
# vendors that never use them leave the keys out and Orca fills them in when it loads a preset; the engine in the app
# does not, and then stops on a missing variant list. So they are written out, the way Orca's own generic profiles have them.
DIRECT = ["Direct Drive Standard", "Direct Drive High Flow", "Direct Drive Extra High Flow"]
BOWDEN = ["Bowden Standard", "Bowden High Flow", "Bowden Extra High Flow"]


def with_variants(s, kind):
    if kind == "machine":
        bowden = str(first(s.get("extruder_type")) or "").lower() == "bowden"
        variants = BOWDEN if bowden else DIRECT
        s.setdefault("extruder_type", ["Bowden" if bowden else "Direct Drive"])
        s.setdefault("default_nozzle_volume_type", ["Standard"])
        s.setdefault("extruder_variant_list", [",".join(variants)])
        s.setdefault("printer_extruder_id", ["1"] * len(variants))
        s.setdefault("printer_extruder_variant", list(variants))
    elif kind == "process":
        s.setdefault("print_extruder_id", ["1"] * len(DIRECT))
        s.setdefault("print_extruder_variant", list(DIRECT))
    else:
        s.setdefault("filament_extruder_variant", DIRECT + BOWDEN)
    return s


def machine_file(name, variant, data, model_key):
    s = dict(data)
    s.pop("compatible_printers_condition", None)
    s.update({"name": name, "type": "machine", "instantiation": "true", "printer_model": model_key,
              "printer_variant": variant})
    return with_variants(s, "machine")


def tied_file(profile, kind, machines):
    """A process or filament profile with its compatibility spelled out as machine names."""
    s = dict(profile["data"])
    for key in ("compatible_printers_condition", "compatible_prints_condition", "compatible_prints"):
        s.pop(key, None)
    s["name"] = profile["name"]
    s["type"] = "filament" if kind == "filament" else "process"
    s["instantiation"] = "true"
    s["compatible_printers"] = sorted(machines)
    return with_variants(s, "filament" if kind == "filament" else "process")



# OrcaSlicer's profiles are the base. These slicers use the same profile format (Qidi Studio and Creality Print are forks
# of Bambu Studio and Orca); from them only the printer models Orca does not have are added.
ENGINES = [("orcaslicer", None), ("qidistudio", "Qidi Studio"), ("crealityprint", "Creality Print")]
# Qidi Studio files its printers under series ("X 3 Series"); the maker is what a person looks for
VENDOR_OVERRIDE = {"qidistudio": "Qidi"}


def build(bundle_bytes, out_dir):
    import os
    z = zipfile.ZipFile(io.BytesIO(bundle_bytes))
    manifest = json.loads(z.read("manifest.json"))
    all_rows = [json.loads(l) for l in z.read("profiles.ndjson").splitlines()]

    # SimplyPrint's own names for the printer models, by the upstream model they were mapped to (per engine)
    sp_names = collections.defaultdict(lambda: collections.defaultdict(list))
    for m in manifest["coverage"]["base"]["models"]:
        for eng_name, out in (m.get("outcomes") or {}).items():
            for src in (out or {}).get("source_profiles", []):
                sp_names[eng_name][src.split("/", 1)[-1]].append({"id": m["id"], "brand": m["brand"], "name": m["name"]})

    models = {}          # printer_model key -> info
    machine_names = {}   # (printer_model, variant) -> machine profile name
    shared = {}
    unresolved = 0
    used = {"process": set(), "filament": set()}   # profile names taken so far, so a later engine does not overwrite them

    for eng, label in ENGINES:
        rows = [r for r in all_rows if r["engine"] == eng]
        mine = set()     # model keys this engine adds
        for r in rows:
            if r["kind"] != "machine":
                continue
            p = r["profile"]
            vendor = VENDOR_OVERRIDE.get(eng) or p.get("vendor") or r["id"].split(":")[-1].split("/")[0]
            mm_name = p["source_id"].rsplit("/", 1)[-1]
            variants = {}
            for v, vv in sorted(p["variants"].items(), key=lambda kv: float(re.match(r"[0-9.]+", kv[0]).group(0)) if re.match(r"[0-9.]+", kv[0]) else 99):
                key = vv["data"].get("printer_model") or mm_name
                variants[v] = (key, vv)
            if not variants:
                continue
            key = next(iter(variants.values()))[0]
            mid = slug(vendor + " " + mm_name)
            # a model another engine already gave is not added again (nor under a name that is taken)
            if key in models or any(m["id"] == mid for m in models.values()):
                continue
            for v, (k, vv) in variants.items():
                machine_names[(k, v)] = vv["name"]
            base = next(iter(variants.values()))[1]["data"]
            w, d = bed_size(base.get("printable_area"))
            h = first(base.get("printable_height"))
            start = str(first(base.get("machine_start_gcode")) or "")
            call = START_CALL.search(start)
            models[key] = {
                "id": mid,
                "vendor": vendor,
                "name": mm_name,
                "model_key": key,
                "engine": eng,
                "sp": sp_names[eng].get(vendor + "/" + mm_name, []) or sp_names[eng].get(mm_name, []),
                "family": first(p["machine_model"].get("family")) if isinstance(p.get("machine_model"), dict) else None,
                "nozzles": list(variants.keys()),
                "bed": [w, d],
                "height": int(float(h)) if h not in (None, "") else None,
                "flavor": first(base.get("gcode_flavor")),
                "start_macro": call.group(0).strip() if call else None,
                "machines": {v: vv["name"] for v, (_, vv) in variants.items()},
                "_machine_files": [machine_file(vv["name"], v, vv["data"], key) for v, (_, vv) in variants.items()],
                "_process": {}, "_filament": {},
            }
            mine.add(key)

        for r in rows:
            if r["kind"] not in ("print", "filament"):
                continue
            p = r["profile"]
            kind = "process" if r["kind"] == "print" else "filament"
            compat = p.get("compatible_printers") or {}
            if not compat:
                # generic filaments (no printer named) come from the primary engine only
                if kind == "filament" and label is None:
                    shared[p["name"]] = {k: v for k, v in tied_file(p, kind, []).items() if k != "compatible_printers"}
                continue
            for model_key, nozzles in compat.items():
                if model_key not in mine:
                    if model_key not in models:
                        unresolved += 1
                    continue
                m = models[model_key]
                names = [machine_names[(model_key, n)] for n in nozzles if (model_key, n) in machine_names]
                if not names:
                    unresolved += 1
                    continue
                slot = m["_" + kind]
                pname = p["name"]
                # a name another engine's profile has already is made distinct by saying where this one comes from
                if label is not None and pname not in slot and pname in used[kind]:
                    pname = f"{pname} ({label})"
                if pname in slot:
                    slot[pname]["compatible_printers"] = sorted(set(slot[pname]["compatible_printers"]) | set(names))
                else:
                    slot[pname] = tied_file({**p, "name": pname}, kind, names)
        # the names now taken, for the engines after this one
        for key in mine:
            used["process"].update(models[key]["_process"]); used["filament"].update(models[key]["_filament"])
        if label is None:
            used["filament"].update(shared)

    os.makedirs(out_dir, exist_ok=True)
    index_models = []
    total = 0
    for key in sorted(models, key=lambda k: models[k]["id"]):
        m = models[key]
        pack = {"schema": SCHEMA, "id": m["id"], "machines": m["_machine_files"],
                "process": [m["_process"][k] for k in sorted(m["_process"])],
                "filaments": [m["_filament"][k] for k in sorted(m["_filament"])]}
        raw = dumps(pack)
        h = hashlib.sha256(raw).hexdigest()[:16]
        data = gz(raw)
        rel = f"{m['id']}-{h}.json.gz"
        with open(os.path.join(out_dir, rel), "wb") as f:
            f.write(data)
        total += len(data)
        entry = {k: v for k, v in m.items() if not k.startswith("_")}
        entry.update({"pack": rel, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                      "process": len(pack["process"]), "filaments": len(pack["filaments"])})
        index_models.append(entry)

    shared_pack = {"schema": SCHEMA, "id": "shared", "machines": [], "process": [],
                   "filaments": [shared[k] for k in sorted(shared)]}
    raw = dumps(shared_pack)
    data = gz(raw)
    shared_rel = f"shared-{hashlib.sha256(raw).hexdigest()[:16]}.json.gz"
    with open(os.path.join(out_dir, shared_rel), "wb") as f:
        f.write(data)

    eng = manifest["engines"]["orcaslicer"]
    index = {
        "schema": SCHEMA,
        "source": {"name": "SimplyPrint/slicer-profiles-db", "bundle_sha256": manifest.get("profiles_sha256"),
                   "slicer": "orcaslicer", "slicer_version": eng.get("version"),
                   "also": [e for e, l in ENGINES if l]},
        "shared": {"pack": shared_rel, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()},
        "models": index_models,
    }
    # `built` stays out of the hash so that an unchanged source gives an unchanged index
    with open(os.path.join(out_dir, "index.json"), "wb") as f:
        f.write(dumps(index))
    extra = collections.Counter(m["engine"] for m in index_models)
    print(f"{len(index_models)} printer models {dict(extra)}, {total / 1e6:.1f} MB of packs, shared {len(shared)} filaments, "
          f"{unresolved} unresolved compat refs, orca {eng.get('version')}", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle")
    ap.add_argument("--url", default=BUNDLE_URL)
    ap.add_argument("--out", default="dist")
    a = ap.parse_args()
    if a.bundle:
        raw = open(a.bundle, "rb").read()
    else:
        with urllib.request.urlopen(a.url) as resp:
            raw = resp.read()
    build(raw, a.out)


if __name__ == "__main__":
    main()
