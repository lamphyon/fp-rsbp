"""Pemuat dan validator basis pengetahuan (knowledge/*.json).

Basis pengetahuan disimpan sebagai JSON terstruktur. Modul ini memuatnya ke
objek KnowledgeBase, menyelesaikan rujukan antar-instans (skema -> kriteria,
tahap -> dokumen, fakta -> sumber), dan memeriksa konsistensinya terhadap
skema ontologi ringan (kelas kriteria dan atribut profil yang dikenal).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

KNOWLEDGE_DIR = Path(__file__).resolve().parent.parent / "knowledge"

CRITERION_TYPES = {
    "AcademicCriterion",
    "SemesterCriterion",
    "AdministrativeCriterion",
    "ExclusivityCriterion",
    "PersonalCriterion",
    "InstitutionCriterion",
    "AchievementCriterion",
}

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

    @property
    def period(self) -> dict:
        return self.program["period"]

    @property
    def stages(self) -> list[dict]:
        return sorted(self.program["stages"], key=lambda s: s["order"])


class KnowledgeBase:
    def __init__(self, directory: Path = KNOWLEDGE_DIR):
        self.directory = Path(directory)
        self.sources = {s["id"]: s for s in _load(self.directory / "sources.json")["sources"]}

        attrs = _load(self.directory / "attributes.json")
        self.levels: dict[str, list[str]] = attrs["levels"]
        self.attributes = {a["id"]: a for a in attrs["attributes"]}

        catalog = _load(self.directory / "catalog.json")
        self.institutions = {i["id"]: i for i in catalog["institutions"]}
        self.documents = {d["id"]: d for d in catalog["documents"]}

        self.rules = _load(self.directory / "rules.json")

        self.programs: list[dict] = [
            _load(p) for p in sorted((self.directory / "programs").glob("*.json"))
        ]
        self.schemes: dict[str, Scheme] = {}
        for program in self.programs:
            for sch in program["schemes"]:
                scheme = Scheme(sch["id"], sch["name"], sch.get("description", ""), program)
                scheme.criteria = [
                    c for c in program["criteria"]
                    if "schemes" not in c or sch["id"] in c["schemes"]
                ]
                scheme.document_requirements = [
                    r for r in program["document_requirements"]
                    if "schemes" not in r or sch["id"] in r["schemes"]
                ]
                self.schemes[sch["id"]] = scheme

    # ------------------------------------------------------------------ lookups
    def stage(self, scheme: Scheme, stage_id: str) -> dict:
        return next(s for s in scheme.stages if s["id"] == stage_id)

    def program_of(self, scheme_id: str) -> dict:
        return self.schemes[scheme_id].program

    def all_criteria(self) -> list[tuple[dict, dict]]:
        return [(p, c) for p in self.programs for c in p["criteria"]]

    # --------------------------------------------------------------- validation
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

        for sid in self.sources:
            unique("OfficialSource", sid)
        for did in self.documents:
            unique("Document", did)
        for iid in self.institutions:
            unique("Institution", iid)

        for program in self.programs:
            pid = program["id"]
            unique("ScholarshipProgram", pid)
            check_sources(pid, program.get("source_ids", []))
            period = program["period"]
            unique("ScholarshipPeriod", period["id"])
            check_sources(period["id"], period.get("source_ids", []))
            if period["registration_start"] > period["registration_end"]:
                errors.append(f"{period['id']}: tanggal mulai setelah tanggal selesai")

            stage_ids = set()
            for st in program["stages"]:
                unique("SelectionStage", st["id"])
                stage_ids.add(st["id"])
                check_sources(st["id"], st.get("source_ids", []))
            scheme_ids = {s["id"] for s in program["schemes"]}
            for s in program["schemes"]:
                unique("ScholarshipScheme", s["id"])

            for crit in program["criteria"]:
                cid = crit["id"]
                unique("EligibilityCriterion", cid)
                check_sources(cid, crit.get("source_ids", []))
                if crit.get("type") not in CRITERION_TYPES:
                    errors.append(f"{cid}: tipe kriteria tidak dikenal {crit.get('type')}")
                for sch in crit.get("schemes", []):
                    if sch not in scheme_ids:
                        errors.append(f"{cid}: skema tidak dikenal {sch}")
                for part in [crit, *crit.get("parts", [])]:
                    self._validate_condition(part, errors, part.get("id", cid))
                if "applies_when" in crit:
                    self._validate_condition(crit["applies_when"], errors, f"{cid}.applies_when")
                if crit["operator"] == "any_of" and not crit.get("parts"):
                    errors.append(f"{cid}: any_of tanpa bagian")

            for req in program["document_requirements"]:
                unique("DocumentRequirement", req["id"])
                check_sources(req["id"], req.get("source_ids", []))
                if req["document_id"] not in self.documents:
                    errors.append(f"{req['id']}: dokumen tidak dikenal {req['document_id']}")
                if req["stage_id"] not in stage_ids:
                    errors.append(f"{req['id']}: tahap tidak dikenal {req['stage_id']}")
                for sch in req.get("schemes", []):
                    if sch not in scheme_ids:
                        errors.append(f"{req['id']}: skema tidak dikenal {sch}")

        for rule in self.rules["derivation_rules"]:
            for cond in rule["if"]:
                if cond["field"] not in self.attributes:
                    errors.append(f"{rule['id']}: atribut tidak dikenal {cond['field']}")
            if rule["then"]["set"] not in self.attributes:
                errors.append(f"{rule['id']}: atribut tidak dikenal {rule['then']['set']}")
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
            "SelectionStage": sum(len(p["stages"]) for p in self.programs),
            "EligibilityCriterion": sum(
                len(p["criteria"]) + sum(len(c.get("parts", [])) for c in p["criteria"])
                for p in self.programs
            ),
            "DocumentRequirement": sum(len(p["document_requirements"]) for p in self.programs),
            "Document": len(self.documents),
            "OfficialSource": len(self.sources),
            "Institution": len(self.institutions),
            "ProfileAttribute": len(self.attributes),
            "ProductionRule": sum(
                len(self.rules[k]) for k in
                ("derivation_rules", "criterion_rules", "eligibility_rules", "document_rules")
            ),
        }
        counts["total"] = sum(counts.values())
        return counts


_KB: KnowledgeBase | None = None


def get_kb() -> KnowledgeBase:
    global _KB
    if _KB is None:
        _KB = KnowledgeBase()
    return _KB
