#!/usr/bin/env python3
"""Builds one APK per folder in apps/, publishes it as a release, and writes the site."""
import base64, datetime, hashlib, json, os, pathlib, re, shutil, struct, subprocess, sys, tempfile, zipfile, zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
APPS, OUT, ANDROID = ROOT / "apps", ROOT / "_site", ROOT / "android"
REPO = os.environ.get("GITHUB_REPOSITORY", "owner/repo")
MAX_UNZIPPED = 300 * 1024 * 1024


def run(*cmd, check=True, cwd=None):
    return subprocess.run(cmd, check=check, cwd=cwd, text=True, capture_output=(cmd[0] == "gh"))


def default_png(seed, size=512):
    h = hashlib.sha256(seed.encode()).digest()
    bg = bytes((40 + h[0] % 150, 40 + h[1] % 150, 60 + h[2] % 150))
    lo, hi = size // 4, size - size // 4
    plain = bg * size
    mixed = bg * lo + b"\xff\xff\xff" * (hi - lo) + bg * (size - hi)
    raw = b"".join(b"\0" + (mixed if lo <= y < hi else plain) for y in range(size))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def prepare_content(app_dir, dest):
    """Put the app's web files into dest, from www/ or source.zip."""
    archive = app_dir / "source.zip"
    if archive.exists():
        raw = dest.parent / "unzipped"
        raw.mkdir()
        with zipfile.ZipFile(archive) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
                raise ValueError("zip is too large")
            z.extractall(raw)  # zipfile strips absolute paths and '..'
        indexes = sorted((p for p in raw.rglob("*") if p.name.lower() == "index.html" and "__MACOSX" not in p.parts),
                         key=lambda p: len(p.parts))
        if indexes:
            index = indexes[0]
        else:
            pages = [p for p in raw.rglob("*.htm*") if "__MACOSX" not in p.parts]
            if len(pages) != 1:
                raise ValueError("zip has no index.html")
            index = pages[0]
        shutil.copytree(index.parent, dest)
        (dest / index.name).rename(dest / "index.html")
    else:
        shutil.copytree(app_dir / "www", dest)
    if not (dest / "index.html").is_file():
        raise ValueError("index.html not found")
    # locked apps made before v12 showed a blank page on the second start
    index = dest / "index.html"
    old = b'if(saved)open(un(saved)).catch(function(){});'
    page = index.read_bytes()
    if old in page:
        index.write_bytes(page.replace(old, b"if(saved)addEventListener('load',function(){setTimeout(function(){open(un(saved)).catch(function(){})},0)});"))


def digest(*dirs, extra=""):
    h = hashlib.sha256(extra.encode())
    for d in dirs:
        for p in sorted(d.rglob("*")):
            if p.is_file():
                h.update(p.relative_to(d).as_posix().encode() + b"\0")
                h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


def make_keystore(path):
    """The certificate is derived only from the key, so every build is signed identically."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.serialization import pkcs12
    from cryptography.x509.oid import NameOID

    secret = os.environ.get("SIGNING_KEY", "").strip()
    if not secret:
        sys.exit("SIGNING_KEY secret is missing (Settings > Secrets and variables > Actions)")
    key = serialization.load_der_private_key(base64.b64decode(secret), password=None)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "AppBank")])
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(1)
            .not_valid_before(datetime.datetime(2026, 1, 1))
            .not_valid_after(datetime.datetime(2060, 1, 1))
            .sign(key, hashes.SHA256()))
    path.write_bytes(pkcs12.serialize_key_and_certificates(
        b"app", key, cert, None, serialization.BestAvailableEncryption(b"appbank")))


def build_apk(app_id, meta, content, icon, keystore, work):
    proj = work / "android"
    shutil.copytree(ANDROID, proj)
    shutil.copytree(content, proj / "app/src/main/assets/www")
    res = proj / "app/src/main/res"
    def put(path, data):
        (res / path).parent.mkdir(parents=True, exist_ok=True)
        (res / path).write_bytes(data)
    put("mipmap-xxxhdpi/ic_launcher.png", icon)
    color = str((meta.get("logo") or {}).get("bg", ""))
    if re.fullmatch(r"#[0-9a-fA-F]{6}", color):  # generated round logo
        put("drawable-nodpi/ic_fg.png", icon)
        put("values/ic.xml", f'<resources><color name="ic_bg">{color}</color></resources>'.encode())
        put("mipmap-anydpi-v26/ic_launcher.xml",
            b'<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">'
            b'<background android:drawable="@color/ic_bg"/>'
            b'<foreground><inset android:drawable="@drawable/ic_fg" android:inset="16.7%"/></foreground>'
            b'</adaptive-icon>')
    run("gradle", "--no-daemon", "-q", "assembleRelease",
        f"-PappId=ir.appbank.a{app_id.replace('-', '_')}",
        f"-PappName={meta['name']}", f"-PverCode={meta['version']}",
        f"-Pkeystore={keystore}", cwd=proj)
    return proj / "app/build/outputs/apk/release/app-release.apk"


def release_info(tag):
    r = run("gh", "release", "view", tag, "--json", "body,assets", check=False)
    return json.loads(r.stdout) if r.returncode == 0 else None


def web_version(app_id, meta, content, icon, stamp):
    """Installable web copy (for iPhone and desktop)."""
    dest = OUT / "apps" / app_id
    shutil.copytree(content, dest)
    (dest / "_icon.png").write_bytes(icon)
    (dest / "_app.webmanifest").write_text(json.dumps({
        "name": meta["name"], "short_name": meta["name"], "start_url": "./index.html",
        "display": "standalone", "icons": [{"src": "_icon.png", "sizes": "512x512", "type": "image/png"}],
    }, ensure_ascii=False), encoding="utf-8")
    (dest / "_sw.js").write_text(f"""const C='app-{app_id}-{stamp[:12]}';
self.addEventListener('install',()=>self.skipWaiting());
self.addEventListener('activate',e=>e.waitUntil(caches.keys().then(k=>Promise.all(k.filter(n=>n.startsWith('app-{app_id}-')&&n!==C).map(n=>caches.delete(n))))));
self.addEventListener('fetch',e=>{{if(e.request.method!=='GET')return;
e.respondWith(fetch(e.request).then(r=>{{if(r.ok){{const c=r.clone();caches.open(C).then(x=>x.put(e.request,c))}}return r}}).catch(()=>caches.match(e.request)))}});
""")
    tags = (b'<link rel="manifest" href="_app.webmanifest"><link rel="apple-touch-icon" href="_icon.png">'
            b"<script>if('serviceWorker' in navigator)navigator.serviceWorker.register('_sw.js')</script>")
    index = dest / "index.html"
    html = index.read_bytes()
    m = re.search(rb"<head[^>]*>", html, re.I)
    pos = m.end() if m else 0
    if not m:
        m2 = re.match(rb"\s*<!doctype[^>]*>", html, re.I)
        pos = m2.end() if m2 else 0
    index.write_bytes(html[:pos] + tags + html[pos:])


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    shutil.copytree(ROOT / "site", OUT)
    catalog, failed, ids = [], [], set()
    with tempfile.TemporaryDirectory() as keydir:
        keystore = pathlib.Path(keydir) / "key.p12"
        make_keystore(keystore)
        for app_dir in sorted(p for p in APPS.glob("*") if (p / "app.json").is_file()):
            app_id = app_dir.name
            ids.add(app_id)
            tag = f"app-{app_id}"
            try:
                if not re.fullmatch(r"[a-z0-9-]{1,40}", app_id):
                    raise ValueError("invalid folder name")
                meta = json.loads((app_dir / "app.json").read_text(encoding="utf-8"))
                meta["name"] = str(meta.get("name") or app_id).strip().lstrip("@?")[:60] or app_id
                meta["version"] = max(1, int(meta.get("version", 1)))
                icon_file = app_dir / "icon.png"
                icon = icon_file.read_bytes() if icon_file.exists() else default_png(app_id)
                with tempfile.TemporaryDirectory() as tmp:
                    work = pathlib.Path(tmp)
                    content = work / "content"
                    prepare_content(app_dir, content)
                    stamp = digest(content, ANDROID, extra=json.dumps(meta, sort_keys=True)
                                   + hashlib.sha256(icon).hexdigest())
                    info = release_info(tag)
                    marker = f"build:{stamp}"
                    if not (info and marker in (info.get("body") or "") and info.get("assets")):
                        print(f"Building {app_id}", flush=True)
                        apk = work / f"{app_id}.apk"
                        shutil.copy(build_apk(app_id, meta, content, icon, keystore, work), apk)
                        if not info:
                            run("gh", "release", "create", tag, "--title", meta["name"], "--notes", "building")
                        run("gh", "release", "upload", tag, str(apk), "--clobber")
                        run("gh", "release", "edit", tag, "--title", meta["name"], "--notes",
                            f"{meta.get('description', '')}\n\n<!-- {marker} -->")
                        info = release_info(tag)
                    # only the current file is kept; older numbered copies are removed
                    for old in info["assets"]:
                        if old["name"] != f"{app_id}.apk":
                            run("gh", "release", "delete-asset", tag, old["name"], "--yes", check=False)
                    web_version(app_id, meta, content, icon, stamp)
                    asset = next(a for a in info["assets"] if a["name"] == f"{app_id}.apk")
                    catalog.append({
                        "id": app_id, "name": meta["name"], "description": meta.get("description", ""),
                        "version": meta["version"], "size": asset["size"],
                        "updated": meta.get("updated", ""),
                        "section": meta.get("section", ""),
                        "apk": f"https://github.com/{REPO}/releases/download/{tag}/{app_id}.apk",
                    })
            except Exception as e:  # one broken app must not stop the others
                detail = getattr(e, "stderr", "") or ""
                print(f"::warning::{app_id}: {e} {detail}")
                failed.append(f"{app_id}: {e}")

    # remove downloads of deleted apps
    r = run("gh", "release", "list", "--limit", "1000", "--json", "tagName", check=False)
    for rel in json.loads(r.stdout or "[]") if r.returncode == 0 else []:
        tag = rel["tagName"]
        if tag.startswith("app-") and tag[4:] not in ids:
            run("gh", "release", "delete", tag, "--yes", "--cleanup-tag", check=False)

    catalog.sort(key=lambda a: a["updated"], reverse=True)
    (OUT / "apps.json").write_text(json.dumps(catalog, ensure_ascii=False), encoding="utf-8")
    (OUT / "repo.json").write_text(json.dumps({"repo": REPO}))  # lets admin work on a custom domain
    (ROOT / "failed.txt").write_text("\n".join(failed))


if __name__ == "__main__":
    main()
