#!/usr/bin/env python3
"""フォント・展示サイト・骨格台帳の整合性を高速に検証する(CI・ローカル兼用)。

使い方: python3 tools/verify_site.py
検証項目:
  1. OFL.txt の存在、fonts/ の TTF/WOFF2 整合性(字形順・cmap・GSUB・バージョン)
  2. skeleton/*.txt + TWINS と TTF cmap の1対1一致
  3. site/glyphs.js の構文、GLYPHS/ALT と骨格・GSUB ss01 の一致
  4. index.html のインラインJS構文、has(c) と cmap の網羅性、ローカル参照と旧URL残存
  5. skeleton/refs.tsv の書式(7列TSV・座標値)と [ss01] 略字の台帳登録
"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from fontTools.ttLib import TTFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build as B

ROOT = Path(__file__).resolve().parent.parent
errors = []


def fail(msg):
    errors.append(msg)
    print(f"NG: {msg}")


def ok(msg):
    print(f"OK: {msg}")


def check_fonts():
    if not (ROOT / "OFL.txt").is_file():
        fail("OFL.txt が見つかりません")
    else:
        ok("OFL.txt あり")

    ttfs = {}
    for style, (_, _, rel) in B.WEIGHTS.items():
        ttf_path = ROOT / rel
        w2_path = ROOT / (rel.removesuffix(".ttf") + ".woff2")
        if not ttf_path.is_file():
            fail(f"{rel} が見つかりません")
            continue
        if not w2_path.is_file():
            fail(f"{w2_path.relative_to(ROOT)} が見つかりません")
            continue
        f_ttf = TTFont(ttf_path)
        f_w2 = TTFont(w2_path)
        if f_ttf.getGlyphOrder() != f_w2.getGlyphOrder():
            fail(f"{style}: TTF と WOFF2 の字形順が一致しません")
        if f_ttf.getBestCmap() != f_w2.getBestCmap():
            fail(f"{style}: TTF と WOFF2 の cmap が一致しません")
        rev = round(f_ttf["head"].fontRevision, 3)
        if abs(rev - float(B.VERSION)) > 1e-3:
            fail(f"{style}: head.fontRevision={rev} が build.py の VERSION={B.VERSION} と不一致")
        ttfs[style] = f_ttf
    if len(ttfs) == len(B.WEIGHTS):
        ok(f"fonts/ の TTF/WOFF2 ({', '.join(ttfs)}) の整合性・Version {B.VERSION} を確認")
    return ttfs


def extract_ss01(font):
    cmap_rev = {}
    for cp, gname in font.getBestCmap().items():
        cmap_rev.setdefault(gname, chr(cp))
    out = set()
    if "GSUB" in font:
        gsub = font["GSUB"].table
        for feat in gsub.FeatureList.FeatureRecord:
            if feat.FeatureTag == "ss01":
                for idx in feat.Feature.LookupListIndex:
                    for sub in gsub.LookupList.Lookup[idx].SubTable:
                        for src in sub.mapping:
                            if src in cmap_rev:
                                out.add(cmap_rev[src])
    return out


def check_skeleton_and_cmap(ttfs):
    glyphs = B.parse([ROOT / s for s in B.SOURCES])
    base_chars = {g.char for g in glyphs if not g.tag}
    ss01_chars = {g.char for g in glyphs if g.tag == "ss01"}
    expected_cps = {32, 0x3000}
    for ch in base_chars:
        expected_cps.add(ord(ch))
        for twin in B.TWINS.get(ch, ""):
            expected_cps.add(ord(twin))

    for style, f in ttfs.items():
        cmap_cps = set(f.getBestCmap().keys())
        missing = expected_cps - cmap_cps
        extra = cmap_cps - expected_cps
        if missing:
            fail(f"{style}: cmap に不足 {len(missing)} 件: {''.join(chr(c) for c in sorted(missing)[:10])}")
        if extra:
            fail(f"{style}: cmap に余分 {len(extra)} 件: {''.join(chr(c) for c in sorted(extra)[:10])}")
        font_ss01 = extract_ss01(f)
        if font_ss01 != ss01_chars:
            fail(f"{style}: GSUB ss01({''.join(sorted(font_ss01))}) != 骨格({''.join(sorted(ss01_chars))})")
    ok(f"骨格 ({len(base_chars)} 基本字, ss01 {len(ss01_chars)} 字) と TTF cmap ({len(expected_cps)} コードポイント) が完全一致")
    return glyphs, base_chars, ss01_chars


def check_node_syntax(path_or_code, is_code=False, label=""):
    if is_code:
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as f:
            f.write(path_or_code)
            tmp = Path(f.name)
        try:
            r = subprocess.run(["node", "--check", str(tmp)], capture_output=True, text=True)
        finally:
            tmp.unlink(missing_ok=True)
    else:
        r = subprocess.run(["node", "--check", str(path_or_code)], capture_output=True, text=True)
    if r.returncode != 0:
        fail(f"{label}: JS 構文エラー: {r.stderr.strip()}")
        return False
    return True


def check_glyphs_js(base_chars, ss01_chars):
    gjs_path = ROOT / "site/glyphs.js"
    if not gjs_path.is_file():
        fail("site/glyphs.js が見つかりません")
        return
    if not check_node_syntax(gjs_path, label="site/glyphs.js"):
        return
    txt = gjs_path.read_text(encoding="utf-8")
    m_alt = re.search(r"^const ALT=(.*);$", txt, re.M)
    m_real = re.search(r"^const REAL=(.*);$", txt, re.M)
    m_glyphs = re.search(r"^const GLYPHS=(.*);$", txt, re.M)
    if not (m_alt and m_real and m_glyphs):
        fail("site/glyphs.js に ALT / REAL / GLYPHS 定義が揃っていません")
        return
    alt = set(json.loads(m_alt.group(1)))
    rows = json.loads(m_glyphs.group(1))
    gjs_chars = {r[0] for r in rows}
    if alt != ss01_chars:
        fail(f"site/glyphs.js の ALT({''.join(sorted(alt))}) != ss01({''.join(sorted(ss01_chars))})")
    if gjs_chars != base_chars:
        fail(f"site/glyphs.js の GLYPHS ({len(gjs_chars)}) != 骨格 ({len(base_chars)})")
    else:
        ok(f"site/glyphs.js: 構文OK・GLYPHS {len(rows)} 字・ALT {len(alt)} 字一致")


def check_index_html(ttfs):
    html_path = ROOT / "index.html"
    html = html_path.read_text(encoding="utf-8")
    for bad in ("GebaProtoA", "Geba Proto A", "gebamoji-font.github.io"):
        if bad in html:
            fail(f"index.html に旧名称または旧URLが残っています: {bad}")
    for ref in ("fonts/GebaMoji.woff2", "fonts/GebaMoji-Heavy.woff2", "fonts/GebaMoji.ttf", "fonts/GebaMoji-Heavy.ttf", "OFL.txt", "site/glyphs.js"):
        if ref not in html:
            fail(f"index.html に {ref} への参照がありません")
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    if len(scripts) != 1:
        fail(f"index.html のインライン <script> 数が想定外です: {len(scripts)}")
        return
    if not check_node_syntax(scripts[0], is_code=True, label="index.html <script>"):
        return

    # Verify has(c) covers every cmap codepoint in Regular TTF
    if "Regular" in ttfs:
        cmap_chars = [chr(cp) for cp in sorted(ttfs["Regular"].getBestCmap())]
        m_has = re.search(r"const has=([^;]+);", scripts[0])
        if not m_has:
            fail("index.html 内に const has=... が見つかりません")
            return
        test_js = (
            "const fs=require('fs');\n"
            + (ROOT / "site/glyphs.js").read_text(encoding="utf-8")
            + "\nconst byChar=new Map(GLYPHS.map(g=>[g[0],g]));\n"
            + f"const has={m_has.group(1)};\n"
            + f"const cps={json.dumps(cmap_chars, ensure_ascii=False)};\n"
            + "const miss=cps.filter(c=>!has(c));\n"
            + "if(miss.length){console.error('MISSING:', miss.join('')); process.exit(1);}\n"
        )
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as f:
            f.write(test_js)
            tmp = Path(f.name)
        try:
            r = subprocess.run(["node", str(tmp)], capture_output=True, text=True)
        finally:
            tmp.unlink(missing_ok=True)
        if r.returncode != 0:
            fail(f"index.html の has(c) が cmap を網羅していません: {r.stderr.strip()}")
        else:
            ok(f"index.html: JS構文OK・has(c) が cmap {len(cmap_chars)} 字を100%網羅")


def check_refs_tsv(glyphs):
    refs_path = ROOT / "skeleton/refs.tsv"
    if not refs_path.is_file():
        fail("skeleton/refs.tsv が見つかりません")
        return
    ref_chars = set()
    line_count = 0
    for lineno, line in enumerate(refs_path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        line_count += 1
        cols = line.split("\t")
        if len(cols) != 7:
            fail(f"skeleton/refs.tsv:{lineno}: 列数が7ではありません ({len(cols)}列)")
            continue
        char, img, x, y, w, h, _note = cols
        try:
            xi, yi, wi, hi = int(x), int(y), int(w), int(h)
            if wi <= 0 or hi <= 0 or xi < 0 or yi < 0:
                fail(f"skeleton/refs.tsv:{lineno}: 座標が不正です ({x},{y},{w},{h})")
        except ValueError:
            fail(f"skeleton/refs.tsv:{lineno}: 座標が整数ではありません")
        ref_chars.add(char)

    missing_ss01 = sorted({g.char for g in glyphs if g.tag == "ss01" and g.char not in ref_chars})
    if missing_ss01:
        fail(f"skeleton/refs.tsv に未登録の ss01 略字があります: {''.join(missing_ss01)}")
    else:
        ok(f"skeleton/refs.tsv: {line_count} 行の書式OK・全 ss01 略字が登録済み")


def main():
    ttfs = check_fonts()
    glyphs, base_chars, ss01_chars = check_skeleton_and_cmap(ttfs)
    check_glyphs_js(base_chars, ss01_chars)
    check_index_html(ttfs)
    check_refs_tsv(glyphs)
    if errors:
        print(f"\n検証失敗: {len(errors)} 件の問題が見つかりました")
        sys.exit(1)
    print("\nすべての整合性検証を通過しました")


if __name__ == "__main__":
    main()
