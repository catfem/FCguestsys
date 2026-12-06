#!/usr/bin/env python3
"""The iOS app's text, made from the Android app's.

Both apps say the same things, so the iOS strings are written from android/res/values*/strings.xml
(English and Traditional Chinese), plus ios/strings/*.xml for what only the iOS app says (same
format; a name there replaces the Android one). Android's %1$s becomes %1$@ and %d becomes %ld;
plurals become two keys, name#one and name#other, which the app's P() chooses between.

  python ios/strings.py           write ios/Workshop/Resources/*.lproj/Localizable.strings
  python ios/strings.py --check   fail when those are out of date, a language lacks a string,
                                  or the Swift code uses a name that does not exist
"""

from __future__ import annotations

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = {
    "en": [ROOT / "android/res/values/strings.xml", HERE / "strings/en.xml"],
    "zh-Hant": [ROOT / "android/res/values-b+zh+Hant/strings.xml", HERE / "strings/zh-Hant.xml"],
}
OUT = HERE / "Workshop/Resources"
SWIFT = HERE / "Workshop"
# L("name" ...) and P("name" ...) in the Swift code.
USES = re.compile(r'\b([LP])\(\s*"([a-z0-9_]+)"')
HEADER = "/* Made by ios/strings.py from the Android app's strings and ios/strings/. */\n"


def unescape(text: str) -> str:
    """Android's resource text: whitespace runs collapse (outside quotes), backslash escapes."""
    text = re.sub(r"\s+", " ", text.strip())
    if len(text) >= 2 and text[0] == text[-1] == '"':
        text = text[1:-1]
    out, i = [], 0
    while i < len(text):
        char = text[i]
        if char == "\\" and i + 1 < len(text):
            nxt = text[i + 1]
            out.append({"n": "\n", "t": "\t"}.get(nxt, nxt))
            i += 2
            continue
        out.append(char)
        i += 1
    return "".join(out)


def ios_format(text: str) -> str:
    text = re.sub(r"%(\d+\$)?s", lambda m: f"%{m.group(1) or ''}@", text)
    return re.sub(r"%(\d+\$)?d", lambda m: f"%{m.group(1) or ''}ld", text)


def read(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    strings: dict[str, str] = {}
    for item in ET.parse(path).getroot():
        name = item.get("name")
        if item.tag == "string":
            strings[name] = ios_format(unescape("".join(item.itertext())))
        elif item.tag == "plurals":
            for quantity in item:
                key = f"{name}#{quantity.get('quantity')}"
                strings[key] = ios_format(unescape("".join(quantity.itertext())))
    return strings


def catalog(language: str) -> dict[str, str]:
    merged: dict[str, str] = {}
    for path in SOURCES[language]:
        merged.update(read(path))
    return merged


def quote(text: str) -> str:
    text = text.replace("\\", "\\\\").replace('"', '\\"')
    return '"' + text.replace("\n", "\\n").replace("\t", "\\t") + '"'


def render(strings: dict[str, str]) -> str:
    lines = [f"{quote(key)} = {quote(value)};" for key, value in sorted(strings.items())]
    return HEADER + "\n".join(lines) + "\n"


def names(strings: dict[str, str]) -> set[str]:
    """String names, with plurals under their own name."""
    return {key.split("#")[0] for key in strings}


def problems(catalogs: dict[str, dict[str, str]]) -> list[str]:
    found = []
    en, zh = names(catalogs["en"]), names(catalogs["zh-Hant"])
    for missing in sorted(en - zh):
        found.append(f"zh-Hant has no string '{missing}'")
    for missing in sorted(zh - en):
        found.append(f"en has no string '{missing}'")
    for language, strings in catalogs.items():
        for key in strings:
            if key.endswith("#one") and key[:-4] + "#other" not in strings:
                found.append(f"{language}: plural '{key[:-4]}' has no 'other'")
    for path in sorted(SWIFT.rglob("*.swift")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if line.lstrip().startswith("//"):
                continue
            for kind, key in USES.findall(line):
                for language, strings in catalogs.items():
                    plural = f"{key}#other" in strings
                    if (kind == "P" and not plural) or (kind == "L" and key not in strings):
                        where = path.relative_to(ROOT)
                        found.append(f'{where}:{number}: {kind}("{key}") is not in {language}')
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="check instead of writing")
    args = parser.parse_args()
    catalogs = {language: catalog(language) for language in SOURCES}
    found = problems(catalogs)
    for language, strings in catalogs.items():
        target = OUT / f"{language}.lproj/Localizable.strings"
        text = render(strings)
        if args.check:
            if not target.exists() or target.read_text(encoding="utf-8") != text:
                stale = target.relative_to(ROOT)
                found.append(f"{stale} is out of date: run python ios/strings.py")
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
    for problem in found:
        print(problem, file=sys.stderr)
    if found:
        return 1
    total = len(names(catalogs["en"]))
    print(f"iOS strings OK: {total} names in en and zh-Hant")
    return 0


if __name__ == "__main__":
    sys.exit(main())
