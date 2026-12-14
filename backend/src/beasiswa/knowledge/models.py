"""Pemuat dan validator basis pengetahuan (knowledge/*.json).

Basis pengetahuan disimpan sebagai JSON terstruktur. Modul ini memuatnya ke
objek KnowledgeBase, menyelesaikan rujukan antar-instans (skema -> kriteria,
fakta -> sumber), dan memeriksa konsistensinya terhadap
skema ontologi ringan (kelas kriteria, gerbang, dan atribut profil yang dikenal).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from beasiswa.config import KNOWLEDGE_DIR

CRITERION_TYPES = {
    "AcademicCriterion",
    "SemesterCriterion",
    "AdministrativeCriterion",
    "ExclusivityCriterion",
    "PersonalCriterion",
    "InstitutionCriterion",
    "AchievementCriterion",
    "EconomicCriterion",
    "DomicileCriterion",
    "CommitmentCriterion",
    "PreparationCriterion",
}

CRITERION_GATES = {"fixed", "preparable", "commitment"}
ATTRIBUTE_TIERS = {"core", "additional", "program"}
ATTRIBUTE_NATURES = {"fixed", "preparable", "commitment"}
ATTRIBUTE_GROUPS = {
    "identitas_domisili",
    "institusi_prodi",
    "capaian_akademik",
    "ekonomi_keluarga",
    "status_rekam_jejak",
    "rekam_jejak_prestasi",
    "afirmasi_khusus",
    "persiapan_bahasa",
    "komitmen_program",
}
CATALOG_COLLECTIONS = {"institutions", "study_programs", "regions"}
COMPUTE_OPS = {"div_int"}
BENEFIT_TYPES = (
    "biaya_pendidikan",
    "ukt",
    "uang_saku",
    "biaya_hidup",
    "pembinaan",
    "asrama",
    "magang",
)
APPLICATION_TRACKS = (
    "prestasi",
    "ekonomi",
    "daerah",
    "umum",
    "afirmasi",
)
BENEFIT_TYPE_SET = frozenset(BENEFIT_TYPES)
APPLICATION_TRACK_SET = frozenset(APPLICATION_TRACKS)

OPERATORS = {
    "gte", "lte", "between", "eq", "in", "in_known_list",
    "is_true", "is_false", "no_overlap", "age_lte", "level_gte", "any_of",
}


def _load(path: Path) -> dict:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


@dataclass
class Scheme:
    id: str
    name: str
    description: str
    program: dict
    criteria: list[dict] = field(default_factory=list)
    document_requirements: list[dict] = field(default_factory=list)
    benefit_types: list[str] = field(default_factory=list)
    application_tracks: list[str] = field(default_factory=list)

    @property
    def period(self) -> dict:
        return self.program["period"]

    @property
    def stages(self) -> list[dict]:
        return sorted(self.program.get("stages", []), key=lambda s: s["order"])


class KnowledgeBase:
    def __init__(self, directory: Path = KNOWLEDGE_DIR):
        self.directory = Path(directory)
        self.sources = {s["id"]: s for s in _load(self.directory / "sources.json")["sources"]}

        attrs = _load(self.directory / "attributes.json")
        self.levels: dict[str, list[str]] = attrs["levels"]
        self.attributes = {a["id"]: a for a in attrs["attributes"]}

        catalog = _load(self.directory / "catalog.json")
        self.institutions = {i["id"]: i for i in catalog.get("institutions", [])}
        self.study_programs = {sp["id"]: sp for sp in catalog.get("study_programs", [])}
        self.regions = {r["id"]: r for r in catalog.get("regions", [])}
        self.documents = {d["id"]: d for d in catalog.get("documents", [])}

        self.rules = _load(self.directory / "rules.json")

        self.programs: list[dict] = [
            _load(p) for p in sorted((self.directory / "programs").glob("*.json"))
        ]
        self.schemes: dict[str, Scheme] = {}
        for program in self.programs:
            for sch in program["schemes"]:
                raw_benefits = sch.get("benefit_types")
                raw_tracks = sch.get("application_tracks")
                scheme = Scheme(
                    sch["id"],
                    sch["name"],
                    sch.get("description", ""),
                    program,
                    benefit_types=list(raw_benefits) if isinstance(raw_benefits, list) else [],
                    application_tracks=list(raw_tracks) if isinstance(raw_tracks, list) else [],
                )
                scheme.criteria = [
                    c for c in program["criteria"]
                    if "schemes" not in c or sch["id"] in c["schemes"]
                ]
                scheme.document_requirements = [
                    r for r in program.get("document_requirements", [])
                    if "schemes" not in r or sch["id"] in r["schemes"]
                ]
                self.schemes[sch["id"]] = scheme

    # lookups
    def program_of(self, scheme_id: str) -> dict:
        return self.schemes[scheme_id].program

    def all_criteria(self) -> list[tuple[dict, dict]]:
        return [(p, c) for p in self.programs for c in p["criteria"]]

    def attributes_by_tier(self, tier: str) -> list[dict]:
        return [a for a in self.attributes.values() if a.get("tier") == tier]

    def options_of(self, attr_id: str) -> list[str]:
        attr = self.attributes.get(attr_id, {})
        coll_name = attr.get("options_from")
        if coll_name and hasattr(self, coll_name):
            return [*getattr(self, coll_name).keys(), "LAINNYA"]
        return list(attr.get("options", []))

    # validation (error checker)
    def validate(self) -> list[str]:
        """Pemeriksaan konsistensi (mirip batasan SHACL) atas seluruh fakta."""
        errors: list[str] = []
        seen_ids: set[str] = set()

        def unique(kind: str, ident: str):
            if ident in seen_ids:
                errors.append(f"id ganda: {kind} {ident}")
            seen_ids.add(ident)

        def check_sources(owner: str, ids: list[str], required: bool = True):
            if required and not ids:
                errors.append(f"{owner} tidak memiliki sumber (supportedBy)")
            for sid in ids:
                if sid not in self.sources:
                    errors.append(f"{owner} merujuk sumber tidak dikenal {sid}")

        def check_verified_at(owner: str, value):
            if not isinstance(value, str) or not value.strip():
                errors.append(f"{owner}: verified_at wajib diisi (YYYY-MM-DD)")
                return
            try:
                date.fromisoformat(value)
            except ValueError:
                errors.append(f"{owner}: format verified_at tidak valid {value!r}")

        for sid, src in self.sources.items():
            unique("OfficialSource", sid)
            check_verified_at(f"OfficialSource {sid}", src.get("verified_at"))
        for iid in self.institutions:
            unique("Institution", iid)
        for spid in self.study_programs:
            unique("StudyProgram", spid)
        for rid in self.regions:
            unique("Region", rid)
        for did in self.documents:
            unique("Document", did)

        for aid, attr in self.attributes.items():
            if attr.get("tier") not in ATTRIBUTE_TIERS:
                errors.append(f"ProfileAttribute {aid}: tier tidak dikenal {attr.get('tier')}")
            if attr.get("group") not in ATTRIBUTE_GROUPS:
                errors.append(f"ProfileAttribute {aid}: group tidak dikenal {attr.get('group')}")
            if attr.get("nature") not in ATTRIBUTE_NATURES:
                errors.append(f"ProfileAttribute {aid}: nature tidak dikenal {attr.get('nature')}")
            if "options_from" in attr and attr["options_from"] not in CATALOG_COLLECTIONS:
                errors.append(
                    f"ProfileAttribute {aid}: options_from tidak dikenal {attr['options_from']}"
                )
            for key in ("auto_derived_from", "derived_from"):
                if key in attr:
                    sources = attr[key]
                    if not isinstance(sources, list) or not sources:
                        errors.append(f"ProfileAttribute {aid}: {key} harus berupa daftar tidak kosong")
                    else:
                        for src in sources:
                            if src not in self.attributes:
                                errors.append(f"ProfileAttribute {aid}: {key} merujuk atribut tidak dikenal {src}")

        for program in self.programs:
            pid = program["id"]
            unique("ScholarshipProgram", pid)
            check_verified_at(f"ScholarshipProgram {pid}", program.get("verified_at"))
            check_sources(pid, program.get("source_ids", []))
            period = program["period"]
            unique("ScholarshipPeriod", period["id"])
            check_sources(period["id"], period.get("source_ids", []))
            if period["registration_start"] > period["registration_end"]:
                errors.append(f"{period['id']}: tanggal mulai setelah tanggal selesai")

            scheme_ids = {s["id"] for s in program["schemes"]}
            for s in program["schemes"]:
                unique("ScholarshipScheme", s["id"])
                if "benefit_types" in s:
                    bt = s["benefit_types"]
                    if not isinstance(bt, list) or any(x not in BENEFIT_TYPE_SET for x in bt):
                        errors.append(f"{s['id']}: benefit_types tidak valid {bt!r}")
                if "application_tracks" in s:
                    at = s["application_tracks"]
                    if not isinstance(at, list) or any(x not in APPLICATION_TRACK_SET for x in at):
                        errors.append(f"{s['id']}: application_tracks tidak valid {at!r}")

            stage_ids = set()
            for st in program.get("stages", []):
                unique("SelectionStage", st["id"])
                stage_ids.add(st["id"])
                check_sources(st["id"], st.get("source_ids", []))

            for crit in program["criteria"]:
                cid = crit["id"]
                unique("EligibilityCriterion", cid)
                check_sources(cid, crit.get("source_ids", []))
                if crit.get("type") not in CRITERION_TYPES:
                    errors.append(f"{cid}: tipe kriteria tidak dikenal {crit.get('type')}")
                gate = crit.get("gate", "fixed")
                if gate not in CRITERION_GATES:
                    errors.append(f"{cid}: gate kriteria tidak dikenal {gate}")
                for sch in crit.get("schemes", []):
                    if sch not in scheme_ids:
                        errors.append(f"{cid}: skema tidak dikenal {sch}")
                for part in [crit, *crit.get("parts", [])]:
                    self._validate_condition(part, errors, part.get("id", cid))
                if gate == "commitment":
                    for part in [crit, *crit.get("parts", [])]:
                        fid = part.get("field")
                        if fid and fid in self.attributes and self.attributes[fid].get("tier") != "program":
                            errors.append(
                                f"{cid}: kriteria commitment wajib merujuk atribut tier 'program', "
                                f"bukan '{self.attributes[fid].get('tier')}' ({fid})"
                            )
                if "applies_when" in crit:
                    self._validate_condition(crit["applies_when"], errors, f"{cid}.applies_when")
                if crit["operator"] == "any_of" and not crit.get("parts"):
                    errors.append(f"{cid}: any_of tanpa bagian")

            for req in program.get("document_requirements", []):
                unique("DocumentRequirement", req["id"])
                check_sources(req["id"], req.get("source_ids", []))
                if req["document_id"] not in self.documents:
                    errors.append(f"{req['id']}: dokumen tidak dikenal {req['document_id']}")
                if req.get("stage_id") not in stage_ids:
                    errors.append(f"{req['id']}: tahap tidak dikenal {req.get('stage_id')}")
                for sch in req.get("schemes", []):
                    if sch not in scheme_ids:
                        errors.append(f"{req['id']}: skema tidak dikenal {sch}")

        for rule in self.rules["derivation_rules"]:
            rid = rule["id"]
            for cond in rule["if"]:
                if cond["field"] not in self.attributes:
                    errors.append(f"{rid}: atribut tidak dikenal {cond['field']}")
            then = rule["then"]
            if then["set"] not in self.attributes:
                errors.append(f"{rid}: atribut tidak dikenal {then['set']}")
            if "lookup" in then:
                lk = then["lookup"]
                if lk.get("collection") not in CATALOG_COLLECTIONS or not hasattr(self, lk.get("collection", "")):
                    errors.append(f"{rid}: koleksi lookup tidak dikenal {lk.get('collection')}")
                if lk.get("key_field") not in self.attributes:
                    errors.append(f"{rid}: key_field lookup tidak dikenal {lk.get('key_field')}")
            if "compute" in then:
                comp = then["compute"]
                if comp.get("op") not in COMPUTE_OPS:
                    errors.append(f"{rid}: operasi compute tidak dikenal {comp.get('op')}")
                for arg in ("numerator", "denominator"):
                    if comp.get(arg) not in self.attributes:
                        errors.append(f"{rid}: atribut compute {arg} tidak dikenal {comp.get(arg)}")
        return errors

    def _validate_condition(self, cond: dict, errors: list[str], owner: str):
        op = cond.get("operator")
        if op not in OPERATORS:
            errors.append(f"{owner}: operator tidak dikenal {op}")
            return
        if op == "any_of":
            return
        fld = cond.get("field")
        if fld not in self.attributes:
            errors.append(f"{owner}: atribut tidak dikenal {fld}")
            return
        attr = self.attributes[fld]
        if op == "level_gte" and cond["value"] not in self.levels.get(attr.get("scale", ""), []):
            errors.append(f"{owner}: tingkat tidak dikenal {cond['value']}")
        if op in {"gte", "lte"} and not isinstance(cond.get("value"), (int, float)):
            errors.append(f"{owner}: ambang {op} harus berupa angka")
        if op == "between":
            lo, hi = cond["value"]
            if lo > hi:
                errors.append(f"{owner}: batas bawah > batas atas")

    # -------------------------------------------------------------- statistics
    def stats(self) -> dict[str, int]:
        counts = {
            "ScholarshipProgram": len(self.programs),
            "ScholarshipScheme": len(self.schemes),
            "ScholarshipPeriod": len(self.programs),
            "EligibilityCriterion": sum(
                len(p["criteria"]) + sum(len(c.get("parts", [])) for c in p["criteria"])
                for p in self.programs
            ),
            "OfficialSource": len(self.sources),
            "Institution": len(self.institutions),
            "StudyProgram": len(self.study_programs),
            "Region": len(self.regions),
            "SelectionStage": sum(len(p.get("stages", [])) for p in self.programs),
            "Document": len(self.documents),
            "DocumentRequirement": sum(len(p.get("document_requirements", [])) for p in self.programs),
            "ProfileAttribute": len(self.attributes),
            "ProductionRule": sum(
                len(self.rules[k]) for k in
                ("derivation_rules", "criterion_rules", "eligibility_rules", "document_rules",
                 "readiness_rules")
            ),
        }
        counts["total"] = sum(counts.values())
        return counts
