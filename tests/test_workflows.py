"""Garde-fous des workflows. Demande PyYAML et, pour l'étape du SDK, PowerShell 7 (pwsh)."""
import hashlib, os, re, shutil, subprocess, tempfile, unittest
from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github/workflows"
PWSH = os.environ.get("PWSH") or shutil.which("pwsh")


def charger(nom):
    return yaml.safe_load((WORKFLOWS / nom).read_text(encoding="utf-8"))


def etapes():
    return charger("stage.yml")["jobs"]["stage"]["steps"]


class Actions(unittest.TestCase):
    def test_actions_externes_epinglees_par_sha(self):
        for fichier in sorted(WORKFLOWS.glob("*.yml")):
            for job in charger(fichier.name)["jobs"].values():
                for uses in [job.get("uses"), *(e.get("uses") for e in job.get("steps", []))]:
                    if uses and not uses.startswith("./"):
                        with self.subTest(fichier=fichier.name, uses=uses):
                            self.assertRegex(uses, r"@[0-9a-f]{40}$")

    def test_checkout_ne_garde_pas_le_jeton(self):
        checkouts = [e for e in etapes() if e.get("uses", "").startswith("actions/checkout@")]
        self.assertTrue(checkouts)
        for e in checkouts:
            self.assertIs(e.get("with", {}).get("persist-credentials"), False)


class Enchainement(unittest.TestCase):
    """Déroule build.yml : une étape finit, manque de temps, et GitHub saute ce qui suit un job sauté."""

    def derouler(self, finit_a):
        """Rend (étapes lancées, run vert ?). finit_a : numéro de l'étape qui termine, ou None."""
        sorties, etapes_lancees, vert = {}, 0, True
        for nom, job in charger("build.yml")["jobs"].items():
            if "needs" in job:
                self.assertIsInstance(job["needs"], str)
                condition = re.fullmatch(r"needs\.(\w+)\.outputs\.fini == 'false'", job["if"])
                self.assertEqual(condition[1], job["needs"])
                if sorties.get(job["needs"]) != "false":
                    continue
            if "uses" in job:
                etapes_lancees += 1
                sorties[nom] = "true" if etapes_lancees == finit_a else "false"
            else:
                for e in job["steps"]:
                    r = subprocess.run(["bash", "-e", "-c", e["run"]], capture_output=True, text=True,
                                       env={**os.environ, "GITHUB_RUN_ID": "4242"})
                    vert = vert and r.returncode == 0
                    self.assertIn("4242", r.stdout)
        return etapes_lancees, vert

    def test_run_inacheve_apres_la_derniere_etape_est_rouge(self):
        self.assertEqual(self.derouler(None), (10, False))

    def test_run_fini_reste_vert(self):
        for n in (1, 3, 10):
            with self.subTest(finit_a=n):
                self.assertEqual(self.derouler(n), (n, True))


@unittest.skipUnless(PWSH, "pwsh absent")
class InstallateurSdk(unittest.TestCase):
    """Exécute l'étape réelle avec un faux téléchargement dont la signature est déclarée valide."""
    FAUX = b"binaire signe par un autre editeur"

    def executer(self, remplacer=lambda s: s):
        script = next(e["run"] for e in etapes() if e.get("name", "").startswith("SDK Windows"))
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "faux.bin").write_bytes(self.FAUX)
            bouchons = (
                "$ErrorActionPreference = 'Stop'\n"
                "function Invoke-WebRequest { param($Uri, $OutFile) Copy-Item $env:TEMP/faux.bin $OutFile }\n"
                "function Get-AuthenticodeSignature { [pscustomobject]@{ Status = 'Valid' } }\n"
                "function Start-Process { New-Item $env:TEMP/execute | Out-Null; [pscustomobject]@{ ExitCode = 0 } }\n")
            (Path(d) / "etape.ps1").write_text(bouchons + remplacer(script), encoding="utf-8")
            r = subprocess.run([PWSH, "-NoProfile", "-File", f"{d}/etape.ps1"], capture_output=True, text=True,
                               env={**os.environ, "TEMP": d, "NO_COLOR": "1",
                                    "DOTNET_SYSTEM_GLOBALIZATION_INVARIANT": "1"})
            return (Path(d) / "execute").exists(), r

    def test_binaire_inattendu_jamais_execute(self):
        execute, r = self.executer()
        self.assertFalse(execute, "un binaire inconnu a été exécuté")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("empreinte", r.stderr)

    def test_binaire_attendu_execute(self):
        attendu = hashlib.sha256(self.FAUX).hexdigest()
        execute, r = self.executer(lambda s: re.sub(r"\b[0-9a-fA-F]{64}\b", attendu, s))
        self.assertTrue(execute, r.stderr)


if __name__ == "__main__":
    unittest.main()
