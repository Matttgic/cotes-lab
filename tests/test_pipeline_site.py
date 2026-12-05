from __future__ import annotations

from lab.alertes import envoyer_alertes
from lab.site import construire_site
from lab.stats import calculer_bilans
from lab.stockage import fusionner_paris


def test_dedoublonnage_et_stats():
    p1 = {
        "id": "k1", "strategie": "derives_modeles", "cote": 2.2, "proba_juste": 0.5,
        "ev": 0.10, "mise": 10.0, "statut": "gagne", "profit": 12.0,
        "detecte_le": "2026-12-05T10:00:00+00:00", "regle_le": "2026-12-05T14:00:00+00:00",
    }
    p2 = {
        "id": "k2", "strategie": "derives_modeles", "cote": 2.0, "proba_juste": 0.55,
        "ev": 0.10, "mise": 10.0, "statut": "perdu", "profit": -10.0,
        "detecte_le": "2026-12-05T11:00:00+00:00", "regle_le": "2026-12-05T15:00:00+00:00",
    }
    merged, ajouts = fusionner_paris([p1], [p1, p2])
    assert ajouts == 1
    assert len(merged) == 2

    bilan = calculer_bilans(merged)
    st = next(s for s in bilan["strategies"] if s["id"] == "derives_modeles")
    assert st["nb_decides"] == 2
    assert st["gain_net"] == 2.0
    assert st["statut"] == "En collecte"
    assert len(st["courbe"]) == 3


def test_alertes_desactivees_par_defaut(tmp_path):
    res = envoyer_alertes([{"id": "x1", "strategie": "derives_modeles"}], tmp_path, environ={})
    assert res["envoyes"] == 0


def test_site_echappement_script(tmp_path):
    import json

    donnees = tmp_path / "donnees"
    sortie = tmp_path / "site"
    donnees.mkdir()
    (donnees / "paris_papier.json").write_text(
        '[{"id":"x","strategie":"derives_modeles","note":"</script>test","statut":"en_cours","mise":5,"cote":2}]',
        encoding="utf-8",
    )
    (donnees / "sante.json").write_text(
        '{"dernier_cycle":"2026-12-05T19:00:00+00:00","duree_s":12.3,"sources":[]}',
        encoding="utf-8",
    )
    construire_site(donnees, sortie)
    html = (sortie / "index.html").read_text(encoding="utf-8")
    assert "<\\/script>test" in html
    assert (sortie / ".nojekyll").exists()
    assert (sortie / "app.js").exists()
    assert (sortie / "style.css").exists()

    assert (sortie / "version.json").exists()
    assert (sortie / "data.json").exists()
    ver = json.loads((sortie / "version.json").read_text(encoding="utf-8"))
    assert ver["dernier_cycle"] == "2026-12-05T19:00:00+00:00"
    assert ver["nb_paris"] == 1
    assert ver["nb_opportunites"] == 0
    data = json.loads((sortie / "data.json").read_text(encoding="utf-8"))
    for cle in ("bilan", "sante", "opportunites", "paris"):
        assert cle in data
    assert data["sante"]["dernier_cycle"] == "2026-12-05T19:00:00+00:00"
