"""Reprise d'un état archivé : version des sources et patchs. Aucun accès réseau."""
import contextlib, io, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import build


def patch(fichier, avant, apres):
    return (f"diff --git a/{fichier} b/{fichier}\n--- a/{fichier}\n+++ b/{fichier}\n"
            f"@@ -1 +1 @@\n-{avant}\n+{apres}\n")


class Base(unittest.TestCase):
    def setUp(self):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        racine = Path(dossier.name)
        self.src, self.patches = racine / "w/src", racine / "ici/patches"
        self.src.mkdir(parents=True)
        self.patches.mkdir(parents=True)
        for nom, valeur in {"RACINE": racine / "w", "SRC": self.src, "ICI": racine / "ici"}.items():
            p = mock.patch.object(build, nom, valeur)
            p.start()
            self.addCleanup(p.stop)
        self.sortie = io.StringIO()
        capture = contextlib.redirect_stdout(self.sortie)
        capture.__enter__()
        self.addCleanup(capture.__exit__, None, None, None)


class VersionReprise(Base):
    def etat(self, version):
        (self.src / "chrome").mkdir()
        cles = ("MAJOR", "MINOR", "BUILD", "PATCH")
        (self.src / "chrome/VERSION").write_text(
            "".join(f"{c}={v}\n" for c, v in zip(cles, version.split("."))))
        (self.src / ".pret").touch()

    def test_refuse_un_etat_d_une_autre_version(self):
        self.etat("158.0.1.2")
        with self.assertRaises(SystemExit) as erreur:
            build.sources()
        self.assertIn("158.0.1.2", str(erreur.exception))

    def test_reprend_la_meme_version_sans_rien_telecharger(self):
        self.etat(build.VERSION)
        with mock.patch.object(build, "lancer") as lancer:
            build.sources()
        lancer.assert_not_called()


class PatchsReprise(Base):
    def setUp(self):
        super().setUp()
        (self.src / "a.cc").write_text("a0\n")
        (self.src / "b.cc").write_text("b0\n")
        self.serie(("1.patch", patch("a.cc", "a0", "a1")), ("2.patch", patch("b.cc", "b0", "b1")))

    def serie(self, *patchs):
        for nom, texte in patchs:
            (self.patches / nom).write_text(texte)
        (self.patches / "series").write_text("".join(f"{nom}\n" for nom, _ in patchs))

    def lu(self):
        return (self.src / "a.cc").read_text().strip(), (self.src / "b.cc").read_text().strip()

    def test_patch_corrige_apres_un_echec_est_reapplique(self):
        build.patchs()
        self.assertEqual(self.lu(), ("a1", "b1"))
        self.serie(("1.patch", patch("a.cc", "a0", "a1-corrige")), ("2.patch", patch("b.cc", "b0", "b1")))
        build.patchs()
        self.assertEqual(self.lu(), ("a1-corrige", "b1"))

    def test_patch_corrige_sous_un_autre_qui_touche_le_meme_fichier(self):
        dessus = ("2.patch", "--- a/a.cc\n+++ b/a.cc\n@@ -1 +1,2 @@\n-a1\n+a1\n+suite\n")
        self.serie(("1.patch", patch("a.cc", "a0", "a1")), dessus)
        build.patchs()
        self.serie(("1.patch", patch("a.cc", "a0", "a1") + patch("b.cc", "b0", "b9")), dessus)
        build.patchs()
        self.assertEqual(self.lu(), ("a1\nsuite", "b9"))

    def test_patch_retire_de_la_serie_est_defait(self):
        build.patchs()
        self.serie(("1.patch", patch("a.cc", "a0", "a1")))
        build.patchs()
        self.assertEqual(self.lu(), ("a1", "b0"))

    def test_les_fichiers_corriges_repassent_en_premier(self):
        build.patchs()
        (self.src / ".patchs-compiles").touch()
        self.serie(("1.patch", patch("a.cc", "a0", "a2")), ("2.patch", patch("b.cc", "b0", "b1")))
        build.patchs()
        self.assertFalse((self.src / ".patchs-compiles").exists())

    def test_serie_inchangee_ne_touche_a_rien(self):
        modifies = build.patchs()
        (self.src / ".patchs-compiles").touch()
        with mock.patch.object(build, "lancer") as lancer:
            self.assertEqual(build.patchs(), modifies)
        lancer.assert_not_called()
        self.assertEqual(modifies, {"a.cc", "b.cc"})
        self.assertTrue((self.src / ".patchs-compiles").exists())

    def test_etat_archive_avant_le_suivi_reste_utilisable(self):
        # Ancien format : les noms seuls, sans copie des patchs appliqués.
        for nom in ("1.patch", "2.patch"):
            subprocess.run(["git", "apply", str(self.patches / nom)], cwd=self.src, check=True)
        (self.src / ".patchs-faits").write_text("1.patch\n2.patch\n")
        self.serie(("1.patch", patch("a.cc", "a0", "a1")), ("2.patch", patch("b.cc", "b0", "b1")),
                   ("3.patch", patch("b.cc", "b1", "b3")))
        build.patchs()
        self.assertEqual(self.lu(), ("a1", "b3"))


if __name__ == "__main__":
    unittest.main()
