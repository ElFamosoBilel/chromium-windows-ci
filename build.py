"""Compile Chromium par étapes sur une machine GitHub Windows.

build.py <nu|modifie> <heure limite, en secondes Unix>
Code de sortie : 0 fini, 124 temps écoulé (à reprendre), autre : erreur.
"""
import json, os, re, shutil, signal, stat, subprocess, sys, time
from pathlib import Path

VERSION = "159.0.8154.113"
ICI = Path(__file__).resolve().parent
RACINE = Path(r"C:\w")
DEPOT, SRC = RACINE / "depot_tools", RACINE / "src"
OUT = SRC / "out" / "Duo"
TEMPS_ECOULE = 124

ARGS = """\
target_cpu = "x64"
is_official_build = true
is_debug = false
is_component_build = false
symbol_level = 0
blink_symbol_level = 0
v8_symbol_level = 0
proprietary_codecs = true
ffmpeg_branding = "Chrome"
use_siso = false
"""
# Widevine : la version sans modification exigerait la signature de Google.
ARGS_PAR_VARIANTE = {"nu": "", "modifie": "enable_widevine = true\n"}


def lancer(*cmd, cwd=RACINE):
    print("+", *cmd, flush=True)
    subprocess.run([str(c) for c in cmd], cwd=cwd, check=True)


def place(moment):
    print(f"[place] {moment} : {shutil.disk_usage('C:').free / 2**30:.0f} Go libres", flush=True)


def supprimer_git():
    """Les historiques ne servent plus après les hooks : moins de place, archive plus courte."""
    def forcer(fonction, chemin, _):
        os.chmod(chemin, stat.S_IWRITE)
        fonction(chemin)
    for dossier, sous, fichiers in os.walk(SRC):
        if ".git" in sous:
            sous.remove(".git")
            shutil.rmtree(Path(dossier) / ".git", onexc=forcer)
        elif ".git" in fichiers:
            os.remove(Path(dossier) / ".git")


def verifier_version():
    lu = ".".join(l.split("=")[1] for l in (SRC / "chrome/VERSION").read_text().split())
    if lu != VERSION:
        sys.exit(f"version lue {lu}, attendue {VERSION}")


def sources():
    if (SRC / ".pret").exists():
        # Un état repris peut dater d'avant un changement de VERSION.
        verifier_version()
        return
    RACINE.mkdir(exist_ok=True)
    place("départ")
    lancer("git", "clone", "-q", "https://chromium.googlesource.com/chromium/tools/depot_tools.git", DEPOT)
    lancer("git", "clone", "-q", "--depth", "1", "--branch", VERSION,
           "https://chromium.googlesource.com/chromium/src.git", SRC)
    verifier_version()
    place("après chromium/src")
    # Le premier appel installe Python et les outils de depot_tools.
    lancer(DEPOT / "gclient.bat", "--version")
    os.environ["DEPOT_TOOLS_UPDATE"] = "0"
    (RACINE / ".gclient").write_text(
        'solutions = [{"name": "src", "managed": False, "custom_deps": {},\n'
        '  "url": "https://chromium.googlesource.com/chromium/src.git",\n'
        '  "custom_vars": {"checkout_pgo_profiles": True}}]\n')
    lancer(DEPOT / "gclient.bat", "sync", "--no-history", "--shallow")
    place("après gclient sync")
    supprimer_git()
    (SRC / ".pret").touch()
    place("après nettoyage")


def serie():
    lignes = (ICI / "patches/series").read_text(encoding="utf-8").splitlines()
    return [m[0].rstrip("!") for l in lignes if (m := l.split("#")[0].split())]


def patchs():
    """Aligne les sources sur la série, et rend la liste des fichiers modifiés.

    Un état repris peut porter un patch corrigé ou retiré depuis : on défait à partir du premier écart,
    grâce à la copie de chaque patch appliqué, puis on applique ce qui manque.
    """
    faits_f, copies = SRC / ".patchs-faits", SRC / ".patchs-copies"
    faits = faits_f.read_text().split() if faits_f.exists() else []
    copies.mkdir(exist_ok=True)

    def noter():
        faits_f.write_text("".join(f"{nom}\n" for nom in faits))
        (SRC / ".patchs-compiles").unlink(missing_ok=True)

    if all((copies / nom).exists() for nom in faits):
        intacts = 0
        for fait, voulu in zip(faits, serie()):
            if fait != voulu or (copies / fait).read_bytes() != (ICI / "patches" / voulu).read_bytes():
                break
            intacts += 1
        while len(faits) > intacts:
            lancer("git", "apply", "-R", "--whitespace=nowarn", copies / faits[-1], cwd=SRC)
            faits.pop()
            noter()
    else:
        print("[patchs] état sans copie des patchs : si l'un d'eux a changé depuis, repartir de zéro", flush=True)
    fichiers = set()
    for nom in serie():
        patch = ICI / "patches" / nom
        fichiers |= set(re.findall(r"^\+\+\+ b/(\S+)", patch.read_text(encoding="utf-8", errors="replace"), re.M))
        if nom not in faits:
            lancer("git", "apply", "--whitespace=nowarn", patch, cwd=SRC)
            shutil.copyfile(patch, copies / nom)
            faits.append(nom)
            noter()
    return fichiers


def ninja(limite, *cibles):
    """Rend True si tout est construit. Arrêt propre à l'heure limite : ninja efface ses fichiers partiels."""
    cmd = [str(SRC / "third_party/ninja/ninja.exe"), "-C", str(OUT), "-j", str(os.cpu_count()), "-k", "0", *cibles]
    print("+ ninja,", len(cibles), "cible(s)", flush=True)
    p = subprocess.Popen(cmd, cwd=SRC, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
    try:
        return p.wait(max(1, limite - time.time())) == 0
    except subprocess.TimeoutExpired:
        print("[temps] heure limite atteinte, arrêt de ninja", flush=True)
        p.send_signal(signal.CTRL_BREAK_EVENT)
        try:
            p.wait(180)
        except subprocess.TimeoutExpired:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)])
        sys.exit(TEMPS_ECOULE)


def main():
    variante, limite = sys.argv[1], float(sys.argv[2])
    os.environ.update(DEPOT_TOOLS_WIN_TOOLCHAIN="0", DEPOT_TOOLS_METRICS="0", CHROME_HEADLESS="1",
                      PATH=f"{DEPOT};{os.environ['PATH']}")
    sources()
    os.environ["DEPOT_TOOLS_UPDATE"] = "0"
    modifies = patchs() if variante == "modifie" else set()
    args = ARGS + ARGS_PAR_VARIANTE[variante]
    if not (OUT / "build.ninja").exists() or (OUT / "args.gn").read_text() != args:
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "args.gn").write_text(args)
        lancer(SRC / "buildtools/win/gn.exe", "gen", OUT, "--fail-on-unused-args",
               "--export-compile-commands", cwd=SRC)
    if modifies and not (SRC / ".patchs-compiles").exists():
        # Les fichiers modifiés d'abord : une erreur de patch se voit tôt.
        connus = {os.path.normpath(e["file"]).replace("\\", "/").removeprefix("../../")
                  for e in json.loads((OUT / "compile_commands.json").read_text(encoding="utf-8"))}
        cibles = sorted(f"../../{f}^" for f in modifies & connus)
        print(f"{len(cibles)} fichiers C++ modifiés à compiler d'abord", flush=True)
        if not cibles:
            sys.exit("aucun fichier modifié retrouvé dans compile_commands.json")
        if not ninja(limite, *cibles):
            sys.exit("des fichiers modifiés ne compilent pas")
        (SRC / ".patchs-compiles").touch()
    if not ninja(limite, "chrome", "mini_installer"):
        sys.exit("la compilation a échoué")
    place("fin")


if __name__ == "__main__":
    main()
