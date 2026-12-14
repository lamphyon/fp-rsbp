from datetime import date

from beasiswa.catalog.presenter import registration_card
from beasiswa.eligibility.domain import evaluate_all
from beasiswa.knowledge.models import KnowledgeBase


def test_registration_stage_and_document_counts():
    kb = KnowledgeBase()
    for ev in evaluate_all({}, kb, date(2026, 5, 20)):
        card = registration_card(ev, kb)
        expected = [item["name"] for group in ev["documents"]["groups"]
                    if group["order"] == 1 for item in group["items"] if item["mandatory"]]
        assert [r["label"] for r in card["rows"] if r["value"] == "Belum ditandai siap"] == expected
        assert card["host"]


def test_campus_threshold_and_schedule():
    kb = KnowledgeBase()
    for campus, state in [(None, "pending"), ("PTN", "pass"), ("PTS", "fail")]:
        profile = {"jenis_pt": campus, "ips_terakhir": 3.2}
        ev = next(e for e in evaluate_all(profile, kb, date(2026, 5, 20))
                  if e["provider"] == "PT BCA Finance")
        card = registration_card(ev, kb)
        assert len(card["rows"]) == 8
        assert [r["state"] for r in card["rows"] if r["label"].startswith("IPS")] == [state]
        assert card["action"] == "Daftar Sekarang"
        ev["period"]["registration_status"] = "Ditutup"
        assert registration_card(ev, kb)["action"] == "Lihat Pengumuman"
        ev["verification"]["status"] = "perlu_verifikasi"
        assert registration_card(ev, kb)["action"] == "Cek Situs Resmi"


def test_registration_link_priority():
    kb = KnowledgeBase()
    ev = next(e for e in evaluate_all({}, kb, date(2026, 5, 20))
              if e["scheme_id"] == "SCH-PARAGON-EXC")
    ev["verification"]["status"] = "terverifikasi"
    ev["period"]["registration_status"] = "Belum dibuka"
    card = registration_card(ev, kb)
    assert card["action"] == "Lihat Informasi"
    assert card["host"] == "linktr.ee"
    ev["period"]["registration_status"] = "Dibuka"
    assert registration_card(ev, kb)["url"] == "https://bit.ly/ApplyPSP2026"
