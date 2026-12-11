#!/usr/bin/env python3
"""Loyihani GitHub'ga saqlab borish va ARXIV.md yuritish.

  python davom.py               bir marta: yangilash, ARXIV.md, commit, push
  python davom.py auto [daq]    har N daqiqada (standart 5). To'xtatish: Ctrl+C
  python davom.py holat         faqat ARXIV.md ni yangilaydi (yubormaydi)
  python davom.py qayd "matn"   "Keyingi aniq qadam"ga yozib, saqlaydi
"""
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

# Fayllar joylashuvi (skript loyihadan tashqarida tursa, shu yo'l olinadi)
LOYIHA_JOYI = r"D:\VSCODE PROECTS\chess ustoz.bot (remastered)"

CHIQARILADIGAN_PAPKALAR = {".git", "venv", ".venv", "env", "node_modules",
                           "__pycache__", ".idea", ".pytest_cache"}
CHIQARILADIGAN_TURLAR = set("""
.jpg .jpeg .png .gif .webp .bmp .ico .heic .psd
.mp4 .mov .avi .mkv .webm .mp3 .wav .ogg .m4a
.zip .rar .7z .tar .gz .exe .dll .so .pyc .log
.db .sqlite .sqlite3
""".split())
MAKS_HAJM = 20 * 1024 * 1024
SIRLAR = re.compile(
    r"\d{8,10}:[A-Za-z0-9_-]{35}"          # Telegram bot token
    r"|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}"
    r"|\bsk-[A-Za-z0-9_-]{20,}|AIza[A-Za-z0-9_-]{35}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----")
BOSHI, OXIRI = "<!-- AUTO:BOSHI -->", "<!-- AUTO:OXIRI -->"

SHABLON = """# ARXIV: {nom}

> Claude uchun: shu faylni o'qi va "Keyingi aniq qadam"dan davom et.
> Butun loyihani o'qima, faqat shu qadamga kerakli fayllarni GitHub'dan ol.
> Har yirik qadamdan keyin qo'lda to'ldiriladigan bo'limlarni yangilab, push qil.
> AUTO belgilari orasini skript yozadi. Parol va tokenlarni yozma.

## Maqsad

## Bajarildi

## Qoldi

## Hozirgi joy

## Keyingi aniq qadam

## Qarorlar va sabablari

## Muammolar

""" + BOSHI + "\n" + OXIRI + "\n"


OGOHLANTIRILGAN = set()


def ildiz_top():
    # Skript loyihaning istalgan ichki papkasida turishi mumkin
    joy = Path(__file__).resolve().parent
    for p in (joy, *joy.parents, Path(LOYIHA_JOYI)):
        if (p / ".git").exists():
            return p
    sys.exit("Git repozitoriy topilmadi. davom.py ni loyiha papkasiga qo'ying.")


ILDIZ = ildiz_top()
ARXIV = ILDIZ / "ARXIV.md"


def git(*args, kirish=None, tekshir=True):
    r = subprocess.run(
        ["git", *args], cwd=ILDIZ, input=kirish, capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        env={**os.environ, "GIT_LITERAL_PATHSPECS": "1",
             "GIT_TERMINAL_PROMPT": "0"})
    if tekshir and r.returncode:
        raise RuntimeError(f"git {args[0]}: {r.stderr.strip()}")
    return r


def royxat(*args):
    return [x for x in git(*args).stdout.split("\0") if x]


def chiqariladi(yol):
    p = Path(yol)
    nom = p.name.lower()
    if any(q.lower() in CHIQARILADIGAN_PAPKALAR for q in p.parts[:-1]):
        return True
    if nom == ".env" or (nom.startswith(".env.") and nom != ".env.example"):
        return True
    if p.suffix.lower() in CHIQARILADIGAN_TURLAR:
        return True
    f = ILDIZ / p
    return f.is_file() and f.stat().st_size > MAKS_HAJM


def matn_oqi(f):
    try:
        data = f.read_bytes()
    except OSError:
        return None
    return None if b"\0" in data[:4096] else data.decode("utf-8", "replace")


def ozgarganlar():
    xom = royxat("status", "--porcelain", "-z", "--untracked-files=all",
                 "--no-renames")
    return [x[3:] for x in xom if not chiqariladi(x[3:])]


def env_nomlari():
    """.env dagi faqat o'zgaruvchi NOMLARI, qiymatlari emas."""
    matn = matn_oqi(ILDIZ / ".env") or ""
    return re.findall(r"^\s*(?:export\s+)?([A-Za-z_]\w*)\s*=", matn, re.M)


def avto_qism(yangi):
    fayllar = royxat("ls-files", "-z", "--cached", "--others",
                     "--exclude-standard")
    qatorlar, belgilar = [], 0
    for yol in sorted(set(fayllar)):
        if chiqariladi(yol) or yol == "ARXIV.md":
            continue
        matn = matn_oqi(ILDIZ / yol)
        if matn is None:
            continue
        belgilar += len(matn)
        qatorlar.append((yol, len(matn) // 3))

    tashqarida = {}
    for papka, ichki, nomlar in os.walk(ILDIZ):
        ichki[:] = [d for d in ichki
                    if d.lower() not in CHIQARILADIGAN_PAPKALAR]
        for n in nomlar:
            yol = (Path(papka) / n).relative_to(ILDIZ)
            if chiqariladi(yol):
                kalit = (yol.parent.as_posix(), yol.suffix.lower() or n)
                tashqarida[kalit] = tashqarida.get(kalit, 0) + 1

    manzil = git("remote", "get-url", "origin", tekshir=False).stdout.strip()
    manzil = re.sub(r"//[^/@]+@", "//", manzil)
    tarix = git("log", "-8", "--date=format:%m-%d %H:%M",
                "--format=- %ad %s", tekshir=False).stdout.strip()

    q = [BOSHI,
         f"## Avtomatik holat ({datetime.now():%Y-%m-%d %H:%M})",
         f"Repozitoriy: {manzil}",
         f"Kompyuterdagi joyi: {ILDIZ}",
         "",
         f"Token (taxminan): butun kodni o'qish {belgilar // 3:,}"
         f"-{belgilar // 2:,}. Chatdagi sarf bunga kirmaydi.",
         "", "### Oxirgi o'zgargan fayllar"]
    q += [f"- {y}" for y in yangi[:20]] or ["- yo'q"]
    q += ["", "### Oldingi commitlar", tarix or "- yo'q",
          "", "### Fayllar (taxminiy token)"]
    q += [f"- {y} ~{t}" for y, t in qatorlar[:150]]
    if len(qatorlar) > 150:
        q.append(f"- yana {len(qatorlar) - 150} ta fayl")
    q += ["", "### GitHub'ga yuborilmaydigan resurslar (kerak bo'lsa alohida ko'chiring)"]
    q += [f"- {p}: {s} ta {t}"
          for (p, t), s in sorted(tashqarida.items())[:40]] or ["- yo'q"]
    nomlar = env_nomlari()
    if nomlar:
        q.append(".env da kerak bo'ladigan nomlar: " + ", ".join(nomlar))
    q.append(OXIRI)
    return "\n".join(q)


def arxiv_yoz(yangi):
    matn = (ARXIV.read_text(encoding="utf-8") if ARXIV.exists()
            else SHABLON.format(nom=ILDIZ.name))
    avto = avto_qism([y for y in yangi if y != "ARXIV.md"])
    if BOSHI in matn and OXIRI in matn:
        bosh, qolgan = matn.split(BOSHI, 1)
        matn = bosh + avto + qolgan.split(OXIRI, 1)[1]
    else:
        matn = matn.rstrip() + "\n\n" + avto + "\n"
    ARXIV.write_text(matn, encoding="utf-8")


def ziddiyat_bormi():
    return bool(royxat("diff", "--name-only", "-z", "--diff-filter=U"))


def yangila(shox):
    """GitHub'dagi (masalan, Claude kiritgan) o'zgarishlarni oladi."""
    r = git("fetch", "origin", shox, tekshir=False)
    if r.returncode:
        print("GitHub'ga ulanib bo'lmadi:", r.stderr.strip())
        return False
    r = git("rebase", "--autostash", "FETCH_HEAD", tekshir=False)
    if r.returncode:
        git("rebase", "--abort", tekshir=False)
        raise RuntimeError("Kompyuter va GitHub'dagi o'zgarishlar to'qnashdi. "
                           "Hech narsa o'chmadi; xato matnini Claude'ga yuboring.\n"
                           + r.stderr.strip())
    if ziddiyat_bormi():
        raise RuntimeError("Fayllarda ziddiyat belgilari qoldi (git status). "
                           "Claude'ga yuboring.")
    return True


def bosqichga_qosh():
    yollar = ozgarganlar()
    if yollar:
        git("add", "-A", "--pathspec-from-file=-", "--pathspec-file-nul",
            kirish="\0".join(yollar))
    olib_tashla = []
    for yol in royxat("diff", "--cached", "--name-only", "-z", "--no-renames",
                      "--diff-filter=AM"):
        if chiqariladi(yol):
            olib_tashla.append(yol)
        elif SIRLAR.search(git("show", f":{yol}").stdout):
            olib_tashla.append(yol)
            if yol not in OGOHLANTIRILGAN:
                OGOHLANTIRILGAN.add(yol)
                print(f"DIQQAT: {yol} ichida token/kalit bor, yuborilmadi.")
    for yol in olib_tashla:
        git("reset", "-q", "--", yol)


def commit_qil(nomlar):
    bosqichga_qosh()
    if not git("diff", "--cached", "--quiet", tekshir=False).returncode:
        return False
    xabar = ", ".join(Path(y).name for y in nomlar[:3]) or "ARXIV.md"
    git("commit", "-q", "-m", f"avto: {xabar}")
    return True


def saqla(qayd=None):
    if ziddiyat_bormi():
        raise RuntimeError("Avval ziddiyatni hal qiling (git status).")
    shox = git("branch", "--show-current").stdout.strip()
    if not shox:
        raise RuntimeError("Branch tanlanmagan.")
    # Avval kompyuterdagi ishni commit qilamiz: to'qnashuvda fayllar buzilmaydi
    yangi = [y for y in ozgarganlar() if y != "ARXIV.md"]
    saqlandi = commit_qil(yangi)
    ulandi = yangila(shox)
    if saqlandi or qayd or not ARXIV.exists():
        arxiv_yoz(yangi if saqlandi else [])
        if qayd:
            matn = ARXIV.read_text(encoding="utf-8")
            sarlavha = "## Keyingi aniq qadam\n"
            if sarlavha not in matn:
                matn = sarlavha + "\n" + matn
            matn = matn.replace(sarlavha, f"{sarlavha}- {qayd}\n", 1)
            ARXIV.write_text(matn, encoding="utf-8")
        commit_qil([])
    if not ulandi:
        return
    oldinda = git("rev-list", "--count", f"FETCH_HEAD..{shox}").stdout.strip()
    if oldinda != "0":
        git("push", "-q", "origin", shox)
        print(f"{datetime.now():%H:%M} GitHub'ga yuborildi.")
    else:
        print(f"{datetime.now():%H:%M} Yangi o'zgarish yo'q.")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    a = sys.argv[1:]
    try:
        if not a:
            saqla()
        elif a == ["holat"]:
            arxiv_yoz(ozgarganlar())
            print("Tayyor:", ARXIV)
        elif len(a) == 2 and a[0] == "qayd":
            saqla(a[1])
        elif a[0] == "auto" and len(a) <= 2:
            daqiqa = max(1.0, float(a[1])) if len(a) == 2 else 5.0
            print(f"Autosave: har {daqiqa:g} daqiqada. To'xtatish: Ctrl+C")
            while True:
                try:
                    saqla()
                except (RuntimeError, OSError) as e:
                    print("Xato:", e)
                time.sleep(daqiqa * 60)
        else:
            print(__doc__)
    except KeyboardInterrupt:
        print("\nTo'xtatildi.")
    except (RuntimeError, OSError) as e:
        sys.exit(f"Xato: {e}")


if __name__ == "__main__":
    main()
