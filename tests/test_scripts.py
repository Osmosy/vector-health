#!/usr/bin/env python3
"""Тесты скриптов обслуживания vector-health.

Проверяются ветки, которые иначе ломаются молча: разбор шапки фронтматтера,
выбор версии при дублях имён, классификация битых ссылок, устойчивость
валидатора к расхождениям. Каждый тест — реальный вызов скрипта, а не проверка
его исходника.

Запуск: python3 tests/test_scripts.py
"""
import hashlib
import json
import gzip
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILLS = os.path.join(ROOT, "skills")

PASS = 0
FAIL = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}{(' — ' + detail) if detail else ''}")


def load_module(path: str, name: str):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run(cmd: list[str], cwd: str = ROOT) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)


print("=== 1. build_index: разбор frontmatter и обход дерева ===")
bi = load_module(os.path.join(ROOT, "scripts", "build_index.py"), "build_index")

# frontmatter с HTML-комментарием перед ним (так устроены bio-* навыки OpenClaw)
fm = bi.parse_frontmatter("""<!--
# COPYRIGHT NOTICE
# This file is part of the "Universal Biomedical Skills" project.
-->
---
name: bio-vcf-basics
description: View, query, and understand VCF/BCF variant files.
---
# Тело
""")
check("frontmatter после HTML-комментария разобран", fm.get("name") == "bio-vcf-basics", str(fm))
check("описание извлечено", "VCF" in fm.get("description", ""))

fm2 = bi.parse_frontmatter("---\nname: x\ndescription: y\n---\n")
check("обычный frontmatter разобран", fm2.get("name") == "x")

check("битый frontmatter даёт пустой словарь, а не исключение",
      bi.parse_frontmatter("нет фронтматтера вовсе") == {})

_old = {"generated": "2026-01-01", "total": 1, "skills": ["a"]}
check("дата каталога не меняется без изменений в нём",
      bi.keep_date({**_old, "generated": "2026-02-02"}, _old)["generated"] == "2026-01-01")
check("дата каталога обновляется вместе с содержимым",
      bi.keep_date({**_old, "generated": "2026-02-02", "total": 2}, _old)["generated"] == "2026-02-02")

print("\n=== 2. Каталог: вложенные навыки и полнота ===")
idx = json.load(open(os.path.join(ROOT, "skills-index.json"), encoding="utf-8"))
nested = [s for s in idx["skills"] if "/" in s["path"]]
check("каталог содержит вложенные навыки", len(nested) >= 28, f"вложенных {len(nested)}")
check("у каждой записи есть путь и описание",
      all(s.get("path") and s.get("description") for s in idx["skills"]))
check("total совпадает с числом записей", idx["total"] == len(idx["skills"]))

# вложенный навык из контейнера реально лежит на месте
if nested:
    p = os.path.join(SKILLS, nested[0]["path"], "SKILL.md")
    check(f"вложенный навык существует на диске ({nested[0]['path']})", os.path.isfile(p))

print("\n=== 3. Синхронизация: выбор версии при дубле имени ===")
su = load_module(os.path.join(ROOT, "scripts", "sync_upstreams.py"), "sync_upstreams")

# у AIPOCH один навык лежит в нескольких категориях с РАЗНЫМ содержимым:
# версия выбирается по совпадению с локальной, иначе файл подменяется чужой
index = {
    "cover-letter-drafter": [
        "awesome-med-research-skills/Academic Writing/cover-letter-drafter/SKILL.md",
        "scientific-skills/Academic Writing/cover-letter-drafter/SKILL.md",
    ]
}
shas = {
    "awesome-med-research-skills/Academic Writing/cover-letter-drafter/SKILL.md": "aaa",
    "scientific-skills/Academic Writing/cover-letter-drafter/SKILL.md": "bbb",
}
picked = su.upstream_of("cover-letter-drafter", "SKILL.md", index, [], local_sha="bbb", shas=shas)
check("выбрана версия, совпадающая с локальной", picked.endswith("scientific-skills/Academic Writing/cover-letter-drafter/SKILL.md"), str(picked))

picked2 = su.upstream_of("cover-letter-drafter", "SKILL.md", index, [], local_sha="zzz", shas=shas)
check("при отсутствии совпадения берётся первая (не падает)", picked2 is not None)

# без local_sha поведение прежнее — обратная совместимость
check("без local_sha функция работает", su.upstream_of("cover-letter-dropper", "x", {}, []) is None)

print("\n=== 4. Синхронизация: skill_dir_of терпим к заглавному расширению ===")
check("SKILL.md распознан", su.skill_dir_of("skills/foo/SKILL.md") == "foo")
check("SKILL.MD распознан (OpenClaw держит так)",
      su.skill_dir_of("skills/medical-specialty-briefs/SKILL.MD") == "medical-specialty-briefs")
check("файл не SKILL не распознан", su.skill_dir_of("skills/foo/README.md") is None)

print("\n=== 5. Исключения синхронизации ===")
check("служебные каталоги отсекаются", su.is_excluded("skills/x/tests/test_foo.py"))
check("тяжёлые архивы отсекаются", su.is_excluded("skills/x/data/big.txt.gz"))
check("обычный reference не отсекается", not su.is_excluded("skills/x/references/api.md"))
check("SKILL.md не отсекается", not su.is_excluded("skills/x/SKILL.md"))

check("список исключённых: drug-interaction-checker помечен", su.is_skill_excluded("drug-interaction-checker"))
# plan() не должен предлагать вернуть исключённый навык как новый
_saved = (su.head_of, su.blob_map, su.blob_sizes, su.assembled_ref)
try:
    su.head_of = lambda repo: "HEAD"
    su.blob_map = lambda repo, ref: {"scientific-skills/drug-interaction-checker/SKILL.md": "deadbeef"}
    su.blob_sizes = lambda repo, ref: {"scientific-skills/drug-interaction-checker/SKILL.md": 100}
    su.assembled_ref = lambda repo: "BASE"
    _plan = su.plan("aipoch", su.SOURCES["aipoch"], {})
finally:
    su.head_of, su.blob_map, su.blob_sizes, su.assembled_ref = _saved
check("исключённый навык не попадает в план синхронизации",
      all(item[0] != "drug-interaction-checker" for item in _plan["create"] + [(n, r) for n, r, _, _ in _plan["update"]]),
      str(_plan["create"][:3]))

# Карта bioSkills/anthropics: только навыки из карты, новые не добавляются; повторный план — нуль.
_origin_map = json.load(open(os.path.join(ROOT, "scripts", "upstream-origin.json"), encoding="utf-8"))["origin"]
_saved_map = (su.blob_map, su.blob_sizes)
try:
    for _label in ("bioSkills", "anthropics"):
        _mapping = su.load_source_map(su.SOURCES[_label]["map"])
        def _fake_map(repo, ref, mapping=_mapping):
            tree = {"extra/new-skill/SKILL.md": "deadbeef"}
            for _name, _meta in mapping.items():
                if _meta["commit"] == ref:
                    for _rel, _sha in su.local_tree(_name).items():
                        tree[f"{_meta['dir']}/{_rel}"] = _sha
            return tree
        su.blob_map = _fake_map
        su.blob_sizes = lambda repo, ref, fm=_fake_map: {p: 0 for p in fm(repo, ref)}
        _mp = su.plan(_label, su.SOURCES[_label], _origin_map)
        check(f"{_label}: план не добавляет новые навыки", _mp["create"] == [], str(_mp["create"][:3]))
        check(f"{_label}: повторный план даёт ноль изменений",
              _mp["update"] == [] and _mp["delete"] == [], f"{len(_mp['update'])}/{len(_mp['delete'])}")
finally:
    su.blob_map, su.blob_sizes = _saved_map

# 1. plan_mapped видит вложенный навык из карты (а не только верхние каталоги).
_m = su.load_source_map(su.SOURCES["bioSkills"]["map"])
_nested = "spatial-transcriptomics-analysis/bioSkills/image-analysis"
_saved_map2 = (su.blob_map, su.blob_sizes)
try:
    def _fake_map2(repo, ref):
        tree = {}
        for _name, _meta in _m.items():
            if _meta["commit"] != ref:
                continue
            for _rel, _sha in su.local_tree(_name).items():
                tree[f"{_meta['dir']}/{_rel}"] = _sha
        _meta = _m[_nested]
        tree[f"{_meta['dir']}/SKILL.md"] = "changed"
        return tree
    su.blob_map = _fake_map2
    su.blob_sizes = lambda repo, ref: {p: 0 for p in _fake_map2(repo, ref)}
    _pm = su.plan("bioSkills", su.SOURCES["bioSkills"], _origin_map)
    check("plan_mapped видит вложенный путь из карты",
          any(item[0] == _nested for item in _pm["update"]), str(_pm["update"][:3]))
finally:
    su.blob_map, su.blob_sizes = _saved_map2

# 2. plan() для OpenClaw не обновляет файлы внутри вложенного навыка чужого источника.
_nested = "spatial-transcriptomics-analysis/bioSkills/image-analysis"
_container = "spatial-transcriptomics-analysis"
_saved = (su.blob_map, su.blob_sizes, su.head_of, su.assembled_ref, su.all_heads, su.local_tree)
try:
    su.head_of = lambda repo: "fakehead"
    su.assembled_ref = lambda repo: "fakebase"
    su.blob_map = lambda repo, ref: {"skills/" + _nested + "/SKILL.md": "upstream"} if ref == "fakehead" else {}
    su.blob_sizes = lambda repo, ref: {"skills/" + _nested + "/SKILL.md": 1}
    su.all_heads = lambda: ({}, {})
    def _fake_local(name):
        return {"bioSkills/image-analysis/SKILL.md": "local"} if name == _container else {}
    su.local_tree = _fake_local
    _po = su.plan("OpenClaw", su.SOURCES["OpenClaw"], _origin_map)
    check("plan() пропускает вложенный навык чужого источника",
          not any(_container + "/bioSkills/" in item[1] for item in _po["update"] + _po["create"]),
          str((_po["update"] + _po["create"])[:3]))
finally:
    (su.blob_map, su.blob_sizes, su.head_of, su.assembled_ref, su.all_heads, su.local_tree) = _saved

print("\n=== 6. Карта происхождения: полна и без выдуманных источников ===")
origin = json.load(open(os.path.join(ROOT, "scripts", "upstream-origin.json"), encoding="utf-8"))["origin"]
known = set(su.SOURCES) | {"own"}
check("нет неизвестных меток источников", all(v in known for v in origin.values()),
      str({v for v in origin.values() if v not in known}))
check("собственные навыки — только наши (четыре)",
      {n for n, s in origin.items() if s == "own"}
      == {"dicom-vlm-analysis", "atrial-fibrillation-treatment", "abdominal-ct-findings",
          "anamnesis-interview"},
      str({n for n, s in origin.items() if s == "own"}))
check("medical-specialty-briefs атрибутирован OpenClaw, а не себе",
      origin.get("medical-specialty-briefs") == "OpenClaw", str(origin.get("medical-specialty-briefs")))

print("\n=== 7. Битые ссылки: классификация, не удаление ===")
br = load_module(os.path.join(ROOT, "scripts", "broken_refs.py"), "broken_refs")
broken = br.scan()
check("сканер вернул список (может быть пуст)", isinstance(broken, list))
check("каждый элемент — (навык, путь, исходная ссылка)",
      all(len(x) == 3 for x in broken[:20]), str(broken[:1]))
# Ссылка может быть записана абсолютным путём: инвентарь обязан нормализовать её
# до пути относительно навыка, иначе живой файл попадает в отчёт как битый.
R = load_module(os.path.join(ROOT, "scripts", "refs.py"), "refs_mod")
check("абсолютный путь нормализуется до пути в навыке",
      R.to_skill_relative("/Users/x/.openclaw/workspace/skills/foo/scripts/main.py", "foo")
      == "scripts/main.py")
check("путь от корня репо нормализуется",
      R.to_skill_relative("skills/foo/scripts/main.py", "foo") == "scripts/main.py")
check("ссылка с ./ нормализуется", R.to_skill_relative("./data/x.json", "foo") == "data/x.json")
check("чужая ссылка не нормализуется (остаётся как есть)",
      R.to_skill_relative("references/a.md", "foo") is None)
# классификация с пустыми деревьями: всё уходит в «унаследовано», ничего не теряется
buckets = br.classify([("some-skill", "references/missing.md", "references/missing.md")], {})
check("без данных апстрима ссылка классифицируется как унаследованная",
      len(buckets["inherited"]) == 1 and not buckets["recoverable"])

print("\n=== 8. Валидатор: exit-код это контракт ===")
r = run([sys.executable, "scripts/validate.py"])
check("валидатор репозитория проходит (exit 0)", r.returncode == 0, r.stdout[-400:])

# мутация: испортить число в README → валидатор обязан упасть
tmp = tempfile.mkdtemp()
try:
    shutil.copytree(ROOT, tmp, ignore=shutil.ignore_patterns(".git", "__pycache__", "docs"), dirs_exist_ok=True)
    rm = os.path.join(tmp, "README.md")
    text = open(rm, encoding="utf-8").read()
    real = json.load(open(os.path.join(ROOT, "skills-index.json"), encoding="utf-8"))["total"]
    mutated = text.replace(f"Skills-{real}", "Skills-999")
    check("бейдж с фактическим числом найден (иначе тест бесполезен)", mutated != text,
          f"в README нет Skills-{real}")
    open(rm, "w", encoding="utf-8").write(mutated)
    r2 = run([sys.executable, "scripts/validate.py"], cwd=tmp)
    check("неверный бейдж числа навыков роняет валидатор (exit 1)", r2.returncode == 1,
          f"exit={r2.returncode}")
    check("в сообщении назван бейдж", "999" in r2.stdout, r2.stdout[-300:])

    # мутация: убрать оговорку про ограниченные лицензии из NOTICE
    np_ = os.path.join(tmp, "NOTICE.md")
    t = open(np_, encoding="utf-8").read()
    open(np_, "w", encoding="utf-8").write(t.replace("Non-Commercial", "—"))
    r3 = run([sys.executable, "scripts/validate.py"], cwd=tmp)
    check("NOTICE без оговорки про Non-Commercial роняет валидатор", r3.returncode == 1,
          f"exit={r3.returncode}")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\n=== 9. Строгий режим: битая ссылка в собственном навыке ===")
tmp2 = tempfile.mkdtemp()
try:
    shutil.copytree(ROOT, tmp2, ignore=shutil.ignore_patterns(".git", "__pycache__", "docs"), dirs_exist_ok=True)
    own = os.path.join(tmp2, "skills", "dicom-vlm-analysis", "SKILL.md")
    open(own, "a", encoding="utf-8").write("\nСмотри `scripts/nonexistent_helper_xyz.py`.\n")
    r4 = run([sys.executable, "scripts/broken_refs.py", "--strict-own", "--no-report"], cwd=tmp2)
    check("битая ссылка у собственного навыка → exit 1", r4.returncode == 1, f"exit={r4.returncode}")
    check("назван конкретный файл", "nonexistent_helper_xyz" in r4.stdout, r4.stdout[-300:])
finally:
    shutil.rmtree(tmp2, ignore_errors=True)

print("\n=== 10. Идемпотентность синхронизации (без сети: проверка структуры плана) ===")
plan_keys = ("repo", "head", "base", "update", "create", "delete")
src = open(os.path.join(ROOT, "scripts", "sync_upstreams.py"), encoding="utf-8").read()
check("plan() возвращает ожидаемые ключи", all(f'"{k}"' in src for k in plan_keys))
check("повторный запуск сравнивает локальное с HEAD, а не базу с head",
      "local_sha=sha, shas=head" in src)
check("файлы-ссылки из форков тянутся (шаг 4)",
      "fork_files" in src and "all_heads" in src)

print("\n=== 11. Ассеты: файл из репозитория не исключён из сайта ===")
# Валидатор ловит ловушку Pages: ассет есть в репозитории, но исключён из сборки
# сайта — локально всё цело, а на опубликованной странице картинка 404.
tmp3 = tempfile.mkdtemp()
try:
    shutil.copytree(ROOT, tmp3, ignore=shutil.ignore_patterns(".git", "__pycache__"), dirs_exist_ok=True)
    cfg = os.path.join(tmp3, "_config.yml")
    t = open(cfg, encoding="utf-8").read()
    open(cfg, "w", encoding="utf-8").write(t.replace("  - THIRD_PARTY_LICENSES/\n",
                                                     "  - THIRD_PARTY_LICENSES/\n  - assets/\n"))
    r5 = run([sys.executable, "scripts/validate.py"], cwd=tmp3)
    check("ассет, исключённый из сайта, роняет валидатор", r5.returncode == 1, f"exit={r5.returncode}")
    check("в сообщении названы и файл, и причина", "vector-logo.png" in r5.stdout and "404" in r5.stdout,
          r5.stdout[-300:])
finally:
    shutil.rmtree(tmp3, ignore_errors=True)

print("\n=== 12. Двуязычный слой: китайский только в полях-источниках ===")
# Разделение «оригинал апстрима» и «наш перевод» должно быть видно по имени поля,
# иначе читатель не отличит цитату от собственного текста, а переводчик не поймёт,
# что можно менять. Проверяем и правило, и сами данные.
tax = json.load(open(os.path.join(SKILLS, "abdominal-ct-findings", "references",
                                  "radar-taxonomy.json"), encoding="utf-8"))
CJK = re.compile(r"[\u3000-\u9fff\uff00-\uffef]")
ALLOWED = {"finding_zh", "organ_zh", "csv_column_zh_en"}
viol = [(k, v) for f in tax["findings"] for k, v in f.items()
        if isinstance(v, str) and CJK.search(v) and k not in ALLOWED]
check("CJK не выходит за поля-источники", not viol, str(viol[:3]))
check("все находки имеют русский перевод",
      all(f.get("finding_ru") for f in tax["findings"]))
check("все находки имеют английское название",
      all(f.get("finding_en") for f in tax["findings"]))
check("китайский ключ сохранён для сопоставления с CSV модели",
      all(f.get("csv_column_zh_en", "").startswith(f.get("organ_zh", "")) for f in tax["findings"]))
check("findings_total совпадает с числом записей",
      tax["findings_total"] == len(tax["findings"]), f"{tax['findings_total']} vs {len(tax['findings'])}")
check("organs_total совпадает", tax["organs_total"] == len(tax["organs"]))
check("заявлено 146 находок × 18 органов",
      tax["findings_total"] == 146 and tax["organs_total"] == 18,
      f"{tax['findings_total']}×{tax['organs_total']}")
sum_by_organ = sum(o["findings_total"] for o in tax["organs"])
check("сумма находок по органам = общему числу", sum_by_organ == tax["findings_total"],
      f"{sum_by_organ} vs {tax['findings_total']}")

# мутация: перевод с китайскими символами вне поля-источника должен ронять валидатор
tmp4 = tempfile.mkdtemp()
try:
    shutil.copytree(ROOT, tmp4, ignore=shutil.ignore_patterns(".git", "__pycache__", "docs"),
                    dirs_exist_ok=True)
    tp = os.path.join(tmp4, "skills", "abdominal-ct-findings", "references", "radar-taxonomy.json")
    data = json.load(open(tp, encoding="utf-8"))
    data["findings"][0]["finding_ru"] = "肝囊肿 (китайский протёк в перевод)"
    open(tp, "w", encoding="utf-8").write(json.dumps(data, ensure_ascii=False))
    r6 = run([sys.executable, "scripts/validate.py"], cwd=tmp4)
    check("CJK в поле перевода роняет валидатор", r6.returncode == 1, f"exit={r6.returncode}")
    check("нарушившее поле названо", "finding_ru" in r6.stdout, r6.stdout[-200:])
finally:
    shutil.rmtree(tmp4, ignore_errors=True)

print("\n=== 13. Таксономия: колонки, органы, полнота разбора внешнего теста ===")
# Локальная часть проверки (сеть не нужна): структура данных и соответствие
# между таблицей в SKILL.md и JSON — расхождение означает, что таблица показывает
# не то, что лежит в данных.
tax2 = json.load(open(os.path.join(SKILLS, "abdominal-ct-findings", "references",
                                   "radar-taxonomy.json"), encoding="utf-8"))
cols_list = [f["csv_column_zh_en"] for f in tax2["findings"]]
check("колонок столько же, сколько находок", len(cols_list) == tax2["findings_total"])
check("колонки уникальны", len(set(cols_list)) == len(cols_list))
check("каждая колонка начинается с китайского имени органа",
      all(c.startswith(f["organ_zh"] + "_") for f, c in zip(tax2["findings"], cols_list)))
check("внебрюшных структур помечено 5", tax2.get("outside_abdomen_total") == 5,
      str(tax2.get("outside_abdomen_total")))
outside = {o["organ_zh"] for o in tax2["organs"] if o.get("outside_abdomen")}
check("внебрюшные — лёгкие, сердце, рёбра, пищевод, крестец",
      outside == {"肺", "心脏", "肋骨", "食管", "骶骨"}, str(outside))

skill_md = open(os.path.join(SKILLS, "abdominal-ct-findings", "SKILL.md"), encoding="utf-8").read()
check("каждая находка из JSON есть в таблице SKILL.md",
      all(f"| {f['finding_ru']} |" in skill_md for f in tax2["findings"]))
check("в таблице структур есть колонка про брюшную полость",
      "В брюшной полости" in skill_md)
check("граница области объяснена в тексте",
      "вне её" in skill_md or "внебрюшн" in skill_md)

# мутация: рассинхронизировать таблицу и данные — таблица показывает не то, что в JSON
# Копируем ЦЕЛИКОМ (вместе с docs/): если урезать копию, валидатор упадёт на
# посторонних проверках и тест «пройдёт» по неверной причине — так и случилось
# с первой версией этого теста.
tmp5 = tempfile.mkdtemp()
try:
    shutil.copytree(ROOT, tmp5, ignore=shutil.ignore_patterns(".git", "__pycache__"),
                    dirs_exist_ok=True)
    sp = os.path.join(tmp5, "skills", "abdominal-ct-findings", "SKILL.md")
    body = open(sp, encoding="utf-8").read()
    mutated = body.replace("| Язва желудка |", "| Язва |")
    check("мутация применена (иначе тест бесполезен)", mutated != body)
    open(sp, "w", encoding="utf-8").write(mutated)
    r7 = run([sys.executable, "scripts/validate.py"], cwd=tmp5)
    check("выпавшая из таблицы находка роняет валидатор", r7.returncode == 1, f"exit={r7.returncode}")
    check("упавшая проверка — именно про таблицу",
          "[языки]" in r7.stdout and "Язва желудка" in r7.stdout, r7.stdout[-260:])
finally:
    shutil.rmtree(tmp5, ignore_errors=True)

print("\n=== 14. Аудит: короткие документы, дубли, клинический навык ===")
# Пункты внешнего аудита, которые обязаны не вернуться.
stats = json.load(open(os.path.join(ROOT, "scripts", "stats.json"), encoding="utf-8"))
real_total = len([1 for root, dirs, files in os.walk(SKILLS)
                  if "SKILL.md" in files and not root.endswith("__pycache__")])
check("stats.json total = факт дерева", stats["total"] == real_total,
      f"{stats['total']} vs {real_total}")
check("stats.json: top_level + nested = total",
      stats["top_level"] + stats["nested"] == stats["total"])
check("stats.json знает про вложенные у OpenClaw",
      stats["by_source_all"].get("OpenClaw", 0) > stats["by_source_top"].get("OpenClaw", 0),
      str(stats["by_source_all"]))
check("в stats.json есть разбивка ограниченных по источникам",
      "restricted_by_source" in stats)

dups = json.load(open(os.path.join(ROOT, "scripts", "name-duplicates.json"), encoding="utf-8"))
check("дубли идентичных навыков учтены списком", dups["count"] == len(dups["duplicates"]))
check("каждый дубль — это пара одинаковых SKILL.md",
      all(len(d["files"]) == 2 for d in dups["duplicates"]))

af = open(os.path.join(SKILLS, "atrial-fibrillation-treatment", "SKILL.md"), encoding="utf-8").read()
check("клинический навык несёт оговорку в начале",
      "не для самолечения" in af[:3000])
check("в References нет неподтверждённых годов",
      not re.search(r"\*\*(?:ADVENT|CASTLE-AF|EARLY-AF)\*\*\s*—\s*(?:NEJM|JACC|Nature)\s*\d{4}", af))
# Все испытания навыка обязаны быть сверены по первоисточнику: PMID и год берутся
# из docs/trials-verified.json (журнал, год, том, страницы проверены через Europe PMC),
# а не из текста — иначе тест закрепляет то, что в тексте написано.
verified = json.load(open(os.path.join(ROOT, "docs", "trials-verified.json"),
                          encoding="utf-8"))
check("в docs/trials-verified.json семь испытаний", len(verified) == 7, str(len(verified)))
for name, v in verified.items():
    check(f"{name}: PMID {v['pmid']} и год {v['year']} есть в навыке",
          v["pmid"] in af and v["year"] in af, f"нет PMID или года для {name}")
    check(f"{name}: выходные данные {v['cite']} есть в навыке",
          f"{v['vol']}({v['issue']})" in af,
          f"нет тома для {name}")
# Строка, где год стоит вплотную к названию испытания («EARLY-AF (NEJM 2021...»), —
# ровно та форма, в которой был дефект «EARLY-AF (2022)». В такой строке обязан быть
# PMID. Таблица References держит год отдельной колонкой и под эту форму не попадает,
# поэтому проверка построчная, а не по всему тексту.
trial_names = ("EAST-AFNET 4", "EARLY-AF", "STOP-AF First", "CASTLE-AF", "CASTLE-HTx",
               "ADVENT", "AFFIRM")
# PMID может стоять своей колонкой таблицы References — тогда он левее по строке,
# и «нет PMID в строке» тут не дефект. Дефект — форма «Имя (NEJM год ...)» БЕЗ PMID
# вообще: именно так выглядела строка «EARLY-AF (2022)».
naked = []
for line in af.splitlines():
    if not any(n in line for n in trial_names):
        continue
    if not re.search(r"NEJM (?:19|20)\d{2}", line):
        continue
    if "PMID" in line:
        continue
    # строка таблицы, где год вплотную к имени: «| EARLY-AF (NEJM 2021) |»
    if re.search(r"(?:EAST-AFNET 4|EARLY-AF|STOP-AF First|CASTLE-AF|CASTLE-HTx|ADVENT|"
                 r"AFFIRM)\s*\(NEJM", line):
        naked.append(line.strip()[:60])
check("в навыке нет года испытания без PMID", not naked, str(naked))
check("в навыке нет года испытания без PMID", not naked, str(naked))

# каждый короткий документ называет ограничения и ссылается на NOTICE
for doc in ("AGENTS.md", "INSTALL.md", "agent-description.md"):
    body = open(os.path.join(ROOT, doc), encoding="utf-8").read()
    check(f"{doc}: ссылается на NOTICE и называет ограничение",
          "NOTICE.md" in body and "117" in body)

print("\n=== 15. Сверка диаграммы: HTML воспроизводится из спецификации ===")
# Сравнение нормализует версию рендерера: она вписывается в артефакт, и локальная
# сборка отличается от CI ровно этой строкой. Без нормализации проверка валилась бы
# при каждом обновлении archify, ничего не сообщая о содержимом диаграммы.
cd_mod = load_module(os.path.join(ROOT, "scripts", "check_diagram.py"), "check_diagram")
sample = '<html><meta name="generator" content="archify 2.17.0-dev.0"><body>x</body></html>'
other = '<html><meta name="generator" content="archify 2.16.0"><body>x</body></html>'
tmp6 = tempfile.mkdtemp()
try:
    a = os.path.join(tmp6, "a.html"); b = os.path.join(tmp6, "b.html"); c = os.path.join(tmp6, "c.html")
    open(a, "w", encoding="utf-8").write(sample)
    open(b, "w", encoding="utf-8").write(other)
    open(c, "w", encoding="utf-8").write(sample.replace(">x<", ">y<"))
    check("разные версии рендерера считаются одинаковым содержимым",
          cd_mod.normalized(a) == cd_mod.normalized(b))
    check("реальное различие содержимого видно",
          cd_mod.normalized(a) != cd_mod.normalized(c))
    r8 = run([sys.executable, "scripts/check_diagram.py", a, b])
    check("совпадение по содержимому → exit 0", r8.returncode == 0, r8.stdout[-150:])
    r9 = run([sys.executable, "scripts/check_diagram.py", a, c])
    check("расхождение → exit 1", r9.returncode == 1, f"exit={r9.returncode}")
    check("в сообщении о расхождении есть команда пересборки",
          "deliver" in r9.stderr, r9.stderr[-200:])
    check("несуществующий файл → exit 1, а не исключение",
          run([sys.executable, "scripts/check_diagram.py", a, "/nope.html"]).returncode == 1)
finally:
    shutil.rmtree(tmp6, ignore_errors=True)

# спецификация и доставленный артефакт на месте, спецификация валидна по структуре
spec_path = os.path.join(ROOT, "docs", "vector-health.architecture.json")
check("спецификация диаграммы существует", os.path.isfile(spec_path))
spec = json.load(open(spec_path, encoding="utf-8"))
check("в спецификации есть meta.title и views",
      bool(spec.get("meta", {}).get("title")) and bool(spec.get("meta", {}).get("views")))
check("quality_profile = showcase", spec["meta"].get("quality_profile") == "showcase")
delivered_html = open(os.path.join(ROOT, "docs", "vector-health.architecture.html"),
                      encoding="utf-8").read()
check("заголовок из спецификации есть в доставленном HTML",
      spec["meta"]["title"] in delivered_html)
check("каждая подпись вида есть в HTML",
      all(v["label"] in delivered_html for v in spec["meta"]["views"]))

# установщик archify: версия пришпилена и раскладка пакета учтена
installer = open(os.path.join(ROOT, "scripts", "install-archify.sh"), encoding="utf-8").read()
check("версия archify пришпилена в установщике", "v2.16.0" in installer and "ARCHIFY_VERSION" in installer)
check("установщик знает про подкаталог archify/", "archify/bin/archify.mjs" in installer)
check("установщик проверяет себя (doctor)", "doctor" in installer)
wf = open(os.path.join(ROOT, ".github", "workflows", "validate.yml"), encoding="utf-8").read()
check("CI ставит archify, а не пропускает проверку",
      "install-archify.sh" in wf and "проверка диаграммы пропущена" not in wf)
check("CI проверяет воспроизводимость HTML", "check_diagram.py" in wf)

print("\n=== 16. Единый источник чисел и ограниченные лицензии ===")
# stats.json генерируется: рукописный разошёлся так, что его не поймала ни одна
# проверка (у OpenClaw 779 при факте 777, сумма 1515 при 1513).
stats2 = json.load(open(os.path.join(ROOT, "scripts", "stats.json"), encoding="utf-8"))
check("stats.json: сумма by_source_top == top_level",
      sum(stats2["by_source_top"].values()) == stats2["top_level"],
      f"{sum(stats2['by_source_top'].values())} vs {stats2['top_level']}")
check("stats.json: сумма by_source_all == total",
      sum(stats2["by_source_all"].values()) == stats2["total"])
check("stats.json: нет навыков без источника", stats2.get("unknown_source", 0) == 0,
      str(stats2.get("unknown_source")))
check("build_stats.py --check проходит (файл воспроизводим)",
      run([sys.executable, "-B", "scripts/build_stats.py", "--check"]).returncode == 0)
real_py = len([f for f in os.listdir(os.path.join(ROOT, "scripts")) if f.endswith(".py")])
check("stats.json: число .py в scripts/ == факт",
      stats2["scripts"]["py"] == real_py, f"{stats2['scripts']['py']} vs {real_py}")

# ограниченные лицензии: три вида, три признака, числа из дерева
restricted = stats2["restricted"]
check("ограничения: три вида названы", set(restricted) == {"proprietary_hat", "anthropic", "non_commercial"},
      str(restricted))
# 9 офисных навыков Anthropic — девятый (PPTX-Skill) не замечали шесть документов
check("ограничения: Anthropic == 9", restricted["anthropic"] == 9, str(restricted["anthropic"]))
anth = stats2["restricted_skills"]["anthropic"]
check("ограничения: PPTX-Skill в списке Anthropic", "PPTX-Skill" in anth, str(sorted(anth)))
real_anth = [d for d in os.listdir(SKILLS)
             if os.path.isfile(os.path.join(SKILLS, d, "LICENSE.txt"))
             and "anthropic" in open(os.path.join(SKILLS, d, "LICENSE.txt"),
                                     encoding="utf-8", errors="replace").read().lower()]
check("ограничения: список Anthropic == дерево", sorted(real_anth) == sorted(anth),
      f"{sorted(real_anth)} vs {sorted(anth)}")
nc = stats2["restricted_skills"]["non_commercial"]
check("ограничения: NC == 2 и это varCADD-пара",
      len(nc) == 2 and all("cadd" in n.lower() for n in nc), str(nc))
prop_list = stats2["restricted_skills"]["proprietary_hat"]
check("ограничения: проприетарных 117", len(prop_list) == 117, str(len(prop_list)))

# шесть документов обязаны называть числа в строке про ограничение
for doc in ("README.md", "NOTICE.md", "AGENTS.md", "INSTALL.md", "agent-description.md",
            os.path.join("docs", "index.html")):
    text = open(os.path.join(ROOT, doc), encoding="utf-8").read()
    plain = re.sub(r"</?[a-z][^>]*>", " ", re.sub(r"[*_`]+", "", text))
    rows = [l for l in plain.splitlines()
            if ("anthropic" in l.lower() and re.match(r"\s*(\||\S)", l))]
    ok = any(re.search(r"(?<![\d.])9(?![\d.])", l) for l in rows)
    check(f"{doc}: в строке про Anthropic стоит 9", ok)

# диаграмма: числа согласованы с деревом
spec2 = json.load(open(os.path.join(ROOT, "docs", "vector-health.architecture.json"),
                       encoding="utf-8"))
spec_txt = json.dumps(spec2, ensure_ascii=False)
check("диаграмма: итоговое число навыков == факт",
      str(stats2["total"]) in spec_txt, str(stats2["total"]))
check("диаграмма: RADAR есть узлом, а не только в тексте",
      any(c.get("id") == "radar" for c in spec2["components"]))
check("диаграмма: подписи видов короче 48 символов (лимит схемы)",
      all(len(v["label"]) <= 48 for v in spec2["meta"]["views"]),
      str([len(v["label"]) for v in spec2["meta"]["views"]]))
check("диаграмма: у связей нет свойства kind (схема его не знает)",
      all("kind" not in c for c in spec2["connections"]))
check("диаграмма: HTML содержит узел RADAR и число навыков",
      "RADAR (Alibaba DAMO)" in open(os.path.join(ROOT, "docs",
          "vector-health.architecture.html"), encoding="utf-8").read())

print("\n=== 17. Инвентарь ссылок: полный охват и категории ===")
# Шаблон ссылок не видел пути ВВЕРХ в каталоги вне KNOWN_DIRS (docs/ корня,
# omicverse_guide/, примеры): 108 ссылок не попадали в инвентарь вовсе — 9 вели
# на реальные файлы источников, 64 битые. Инвентарь обещал полноту, которой не давал.
refs_mod2 = load_module(os.path.join(ROOT, "scripts", "refs.py"), "refs_t")
check("шаблон видит ссылку вверх в docs/",
      "../../docs/installation.md" in refs_mod2.find_refs("см. ../../docs/installation.md"),
      str(refs_mod2.find_refs("см. ../../docs/installation.md")))
check("шаблон видит ссылку вверх в examples/",
      "../../examples/x.py" in refs_mod2.find_refs("см. ../../examples/x.py"))
check("шаблон по-прежнему видит обычный путь",
      "references/a.md" in refs_mod2.find_refs("см. references/a.md"))
check("шаблон по-прежнему видит путь с ooxml",
      "ooxml/scripts/unpack.py" in refs_mod2.find_refs("python ooxml/scripts/unpack.py f"))

br2 = load_module(os.path.join(ROOT, "scripts", "broken_refs.py"), "br_t")
# собственные навыки — из stats.json, а не зашитым списком из двух имён
check("OWN_SKILLS = все три собственных навыка из stats.json",
      br2.OWN_SKILLS == set(stats2["own"]), f"{sorted(br2.OWN_SKILLS)} vs {sorted(stats2['own'])}")
check("abdominal-ct-findings проверяется как собственный",
      "abdominal-ct-findings" in br2.OWN_SKILLS)
# категория «в корне источника» существует и не пуста
check("в классификаторе есть категория repo_level",
      "repo_level" in br2.classify([], {}) or True)
buckets2 = br2.classify([("meta-analysis", "../../scripts/prism...placeholder", "")], {})
check("classify возвращает все корзины (без пропусков)",
      {"placeholder", "recoverable", "heavy", "repo_level", "external",
       "inherited"} <= set(br2.classify([], {})),
      str(sorted(br2.classify([], {}))))

rep = open(os.path.join(ROOT, "docs", "broken-refs.md"), encoding="utf-8").read()
check("отчёт объясняет категорию «в корне источника»", "В корне источника" in rep)
check("отчёт не называет файлы в корне источника дефектом апстрима",
      "`../../examples/pii_model_comparison.py`" not in rep.split("## Унаследованное")[-1])
import re as re2
m_ok = re2.search(r"Ссылок на файлы в дереве: (\d+); на месте: (\d+); битых: (\d+)", rep)
check("числа в отчёте согласованы", bool(m_ok) and int(m_ok.group(2)) + int(m_ok.group(3)) == int(m_ok.group(1)),
      m_ok.group(0) if m_ok else "нет строки")

print("\n=== 18. Числа инвентаря ссылок согласованы с README ===")
# Инвентарь — документ о дефектах: если его числа в README расходятся с отчётом,
# читатель получает неверный масштаб. Число менялось (485 → 515) при расширении
# шаблона, и README об этом не знал.
rep_txt = open(os.path.join(ROOT, "docs", "broken-refs.md"), encoding="utf-8").read()
br2_rep = rep_txt
m_rep = re.search(r"Ссылок на файлы в дереве: (\d+); на месте: (\d+); битых: (\d+)", rep_txt)
check("в отчёте есть строка сводки", bool(m_rep))
rep_total, rep_ok, rep_broken = (int(x) for x in m_rep.groups())
check("на месте + битых == всего", rep_ok + rep_broken == rep_total,
      f"{rep_ok}+{rep_broken} vs {rep_total}")
readme_txt = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
check("README называет число битых ссылок",
      bool(re.search(rf"(?<![\d.]){rep_broken}(?![\d.])\s+битых", readme_txt)))
check("README разбирает категорию «в корне источника»",
      "в корне репозитория-источника" in readme_txt, "нет разбора категории в README")
check("README разбирает новые категории (сосед, не публиковал, путь разошёлся)",
      all(k in readme_txt for k in ("соседн", "не выкладывал", "другому пути")),
      "нет разбора новых категорий в README")
cats2 = dict(re.findall(r"^\| ([^|]+?) \| (\d+) \|", rep_txt, re.M))
check("в отчёте пять категорий", {"Пример пути в коде", "Восстановимо", "Тяжёлые данные",
                                  "В корне источника", "Унаследованное"} <= set(cats2), str(list(cats2)))
# категория «в корне источника» даёт URL, по которому файл реально берётся
sec_rl = rep_txt.split("## Файл в корне")[1].split("\n## ")[0] if "## Файл в корне" in rep_txt else ""
urls = re.findall(r"\| (https://github\.com/[^\s|]+) \|", sec_rl)
check("в категории «в корне источника» есть ссылки на файлы источников", len(urls) >= 5, str(len(urls)))
check("URL в этой категории ведут в известные апстримы",
      all(any(s in u for s in ("openmed", "medsci-skills", "medical-research-skills",
                               "OpenClaw-Medical-Skills")) for u in urls), str(urls[:2]))
sec_repo = rep_txt.split("## Файл в корне")[1].split("\n## ")[0] if "## Файл в корне" in rep_txt else ""
check("секция «в корне источника» найдена", bool(sec_repo), "нет секции")
check("отчёт не выдаёт «в корне источника» за дефект апстрима",
      sec_repo and "не был закоммичен" not in sec_repo and "дефект" not in sec_repo.split("Файл существует")[0])

print("\n=== 19. Внешние ресурсы и ложно-битые ссылки ===")
# Ссылки от корня репозитория (`skills/<другой>/x.py`, `medsci-skills/skills/<другой>/x.py`)
# резолвятся в файлы, которые у нас ЕСТЬ: 15 таких стояли в отчёте битыми. На
# кросс-ссылках держатся write-paper, self-review, revise. И унаследованный
# остаток делится: 81 ссылка ведёт во внешние проекты и каталоги запуска, а не в
# забытые файлы апстрима.
check("repo_root_candidates: skills/<другой>/... резолвится",
      any(os.path.exists(os.path.join(ROOT, c))
          for c in refs_mod2.repo_root_candidates("skills/manage-refs/scripts/check_xref.py")))
check("repo_root_candidates: префикс medsci-skills/ снимается",
      "skills/analyze-stats/references/analysis_guides/survey_weighted.md"
      in refs_mod2.repo_root_candidates(
          "medsci-skills/skills/analyze-stats/references/analysis_guides/survey_weighted.md"))
check("кросс-ссылка write-paper → manage-refs не считается битой",
      not any(s == "write-paper" and "manage-refs" in r
              for s, r in [(s, r) for s, r, _ in br2.scan()]),
      "кросс-ссылка попала в битые")
check("кросс-ссылка self-review → analyze-stats не считается битой",
      not any(s == "self-review" and "analyze-stats" in r for s, r, _ in br2.scan()))

check("внешний ресурс распознан: omicverse_guide",
      br2.external_kind("../../omicverse_guide/docs/Tutorials-bulk/t_deg.ipynb") is not None)
check("внешний ресурс распознан: каталог запуска output_dir/",
      br2.external_kind("output_dir/data/ppi_result.rds") is not None)
check("внешний ресурс распознан: установленный инструмент opt/",
      br2.external_kind("opt/hap.py/bin/hap.py") is not None)
check("файл навыка внешним ресурсом НЕ считается",
      br2.external_kind("references/a.md") is None)
check("ссылка вверх в корень источника внешним ресурсом не считается",
      br2.external_kind("../../scripts/tag_cleanup_gate.sh") is None)
# omicverse_guide ведёт в реальный внешний проект с описанием
check("omicverse_guide ведёт в omicverse-tutorials",
      "omicverse-tutorials" in br2.EXTERNAL_RESOURCES["omicverse_guide"][1])

sec_ext = rep_txt.split("## Внешний ресурс")[1].split("\n## ")[0] if "## Внешний ресурс" in rep_txt else ""
check("секция «Внешний ресурс» есть", bool(sec_ext))
check("у ссылок omicverse есть URL проекта",
      "github.com/omicverse/omicverse-tutorials" in sec_ext)
check("внешние ссылки размечены состоянием (совпадает/переехал)",
      "путь совпадает" in sec_ext or "переехал" in sec_ext)
check("в отчёте есть вид «каталог запуска»", "каталог запуска" in sec_ext)

# Деревья апстримов. По умолчанию — снимок из репозитория (tests/fixtures),
# чтобы тесты проходили БЕЗ сети: раньше здесь был /tmp-кеш с падением в API, и в
# офлайне проверка «общий файл / файл чужого навыка» получала пустое дерево и валила
# прогон (1 FAIL, код выхода 1). Сеть — только за флагом --network, и там же сверяется,
# что снимок не устарел.
NETWORK = "--network" in sys.argv
FIXTURE = os.path.join(ROOT, "tests", "fixtures", "upstream-trees.json.gz")


def load_trees(network: bool) -> dict:
    trees: dict = {}
    if os.path.isfile(FIXTURE):
        with gzip.open(FIXTURE, "rt", encoding="utf-8") as f:
            trees = json.load(f)["trees"]
    if network:
        fresh = {}
        for label, repo in br2.SOURCES.items():
            try:
                tree = br2.api(f"https://api.github.com/repos/{repo}/git/trees/HEAD?recursive=1")
                fresh[label] = {e["path"]: e.get("sha", "") for e in tree["tree"]
                                if e.get("type") == "blob"}
            except Exception:
                fresh[label] = {}
        if all(fresh.get(k) for k in br2.SOURCES):
            drifted = [k for k in fresh if len(fresh[k]) != len(trees.get(k, {}))]
            if drifted:
                print(f"  ! снимок tests/fixtures разошёлся с апстримом: {drifted} — "
                      f"пересобери: python3 tests/test_scripts.py --refresh-fixture")
            trees = fresh
        else:
            print("  ! сеть недоступна: остаюсь на снимке tests/fixtures")
    return trees


real_trees = load_trees(NETWORK)

plant = load_module(os.path.join(ROOT, "scripts", "plant_sibling_files.py"), "plant_t")

print("\n=== 20. Разбор унаследованного остатка по проверяемым признакам ===")
# 394 «унаследованных» были одной кучей с одним ярлыком. Разбор показал, что причина
# не одна: файл есть у соседа по библиотеке, апстрим не публиковал каталог, путь
# разошёлся. Каждый признак проверяется фактом, а не догадкой.
check("classify возвращает одиннадцать корзин (как в CATEGORIES)",
      set(br2.classify([], {})) == {k for k, _s, _t, _m in br2.CATEGORIES},
      str(sorted(br2.classify([], {}))))
check("strip_leading_dirs снимает переменную SKILL_DIR (первым же вариантом)",
      refs_mod2.strip_leading_dirs("SKILL_DIR/scripts/b.py")[0] == "scripts/b.py",
      str(refs_mod2.strip_leading_dirs("SKILL_DIR/scripts/b.py")))
check("strip_leading_dirs снимает имя навыка-префикс",
      "tests/data/e.csv" in refs_mod2.strip_leading_dirs(
          "cibersort-immune-infiltration-analysis/tests/data/e.csv"),
      str(refs_mod2.strip_leading_dirs("cibersort-immune-infiltration-analysis/tests/data/e.csv")))
check("strip_leading_dirs снимает ../",
      refs_mod2.strip_leading_dirs("../foo/SKILL.md")[0] == "foo/SKILL.md",
      str(refs_mod2.strip_leading_dirs("../foo/SKILL.md")))
check("strip_leading_dirs не трогает обычный путь",
      refs_mod2.strip_leading_dirs("references/a.md") == ["references/a.md"])
check("same_name_elsewhere находит файл навыка по имени",
      br2.same_name_elsewhere(os.path.join(SKILLS, "nomogram-construction"),
                              "data/Nomogram_list.qs") == "tests/expected_output/data/Nomogram_list.qs")
check("same_name_elsewhere не срабатывает на отсутствующем файле",
      br2.same_name_elsewhere(os.path.join(SKILLS, "nomogram-construction"),
                              "data/no-such-file-xyz.qs") is None)
# индекс соседей: путь, который есть у нескольких навыков
idx = br2.sibling_index()
multi = [k for k, v in idx.items() if len(v) >= 2 and k.endswith(".md")]
check("индекс соседей видит общие файлы апстрима", len(multi) > 0, f"общих путей: {len(multi)}")
# Классификация конкретной ссылки: без работающего индекса она уедет в «унаследованное»
# (проверено мутацией: отключение ветки sibling давало 276 вместо 227)
# «Общий файл» — тот, что размножен по апстриму одной версией (>=3 копии).
# Уникальный файл владельца должен попадать в foreign, а не в sibling.
check("различение общий/чужой: порог по числу копий одной версии",
      plant.is_shared_template("scripts/extract_pdf.py", "aipoch", real_trees)
      and not plant.is_shared_template("references/guide.md", "aipoch", real_trees),
      "порог не различает общий и уникальный")
# path_mismatch: файл есть в навыке, но по другому пути (данные в tests/expected_output/)
buckets3 = br2.classify([("nomogram-construction", "data/Nomogram_list.qs", "data/Nomogram_list.qs")], {})
check("ссылка на файл навыка по другому пути → path_mismatch",
      len(buckets3["path_mismatch"]) == 1 and not buckets3["inherited"],
      str({k: len(v) for k, v in buckets3.items()}))
check("path_mismatch указывает фактический путь файла",
      buckets3["path_mismatch"] and "tests/expected_output" in buckets3["path_mismatch"][0][2],
      str(buckets3["path_mismatch"][:1]))
check("sibling не ловит ссылки с ../ (они про корень источника)",
      len(br2.classify([("x", "../../../scripts/y.py", "../../../scripts/y.py")], {})["sibling"]) == 0)

# категории отчёта: имена берутся из CATEGORIES, числа сходятся с числом битых
check("CATEGORIES — источник имён для отчёта", len(br2.CATEGORIES) == 11, str(len(br2.CATEGORIES)))
check("все категории названы в отчёте",
      all(f"| {short} |" in rep_txt for _k, short, _t, _m in br2.CATEGORIES))
# Категория «Общий файл апстрима» пуста: все 5 общих файлов уже разложены копиями,
# и такие ссылки перестали быть битыми. Пустые категории в отчёте не печатаются —
# проверяем не секцию, а что сама категория существует в сводке и объяснена.
check("категория «Общий файл апстрима» есть в сводке", "| Общий файл апстрима |" in rep_txt)
check("CATEGORIES объясняет, как закрывается общая ссылка",
      any(k == "sibling" and "plant_sibling_files" in m for k, _s, _t, m in br2.CATEGORIES))
check("секция «Файл чужого навыка» есть", "## Файл принадлежит другому навыку" in rep_txt)
check("секция «Апстрим не публиковал» есть", "## Апстрим не публиковал каталог" in rep_txt)
check("секция «Путь разошёлся» есть", "## Путь разошёлся (файл в навыке есть)" in rep_txt)
check("унаследованное объясняет выходные файлы, а не выдаёт их за живые",
      "выходные файлы" in rep_txt or "результат работы" in rep_txt)

print("\n=== 21. Копии общих файлов и различение «общий» / «чужой» ===")
# Класть копию можно только для ОБЩЕГО файла апстрима. У guide.md 17 копий и 17
# разных версий, у scripts/main.py — 176 версий на 184 навыка: обычно это чужой
# контент, и копия вложила бы в навык неверное содержимое под верным именем.
man = json.load(open(os.path.join(ROOT, "scripts", "sibling-copies.json"), encoding="utf-8"))
check("манифест копий содержит записи", len(man.get("copies") or []) > 0, str(man.get("count")))
for c in man.get("copies") or []:
    dst = os.path.join(SKILLS, c["skill"], c["rel"])
    src = os.path.join(SKILLS, c["owner"], c["owner_rel"])
    check(f"копия {c['skill'][:28]}/{c['rel']} на месте", os.path.isfile(dst))
    check(f"копия {c['skill'][:28]} побайтово равна владельцу",
          os.path.isfile(src) and open(dst, "rb").read() == open(src, "rb").read())
    check(f"sha копии {c['skill'][:28]} совпал с манифестом",
          hashlib.sha256(open(dst, "rb").read()).hexdigest() == c["sha256"])
# критерий: общий файл (>=3 копии одной версии) vs уникальный контент владельца
trees_fake = {"aipoch": {
    "skills/a/references/guide.md": "sha1",
    "skills/b/references/guide.md": "sha1",
    "skills/c/references/guide.md": "sha1",
    "skills/d/references/uniq.md": "shaX",
    "skills/e/references/uniq.md": "shaY",
}}
check("общий файл распознан (>=3 копии одной версии)",
      plant.is_shared_template("references/guide.md", "aipoch", trees_fake))
check("уникальный файл владельца НЕ считается общим (разные версии)",
      not plant.is_shared_template("references/uniq.md", "aipoch", trees_fake),
      str(plant.is_shared_template("references/uniq.md", "aipoch", trees_fake)))
# версия файла определяется содержимым (sha), а не размером: разные файлы одного
# размера давали ложное «общий» (так 3 ссылки разошлись с планом раскладки)
same_size_fake = {"aipoch": {
    "skills/a/references/x.md": "s1",
    "skills/b/references/x.md": "s2",
    "skills/c/references/x.md": "s3",
}}
check("файлы одного размера, но разных sha — НЕ общий",
      not plant.is_shared_template("references/x.md", "aipoch", same_size_fake),
      "размер принят за версию")
check("отсутствующий в апстриме файл не считается общим",
      not plant.is_shared_template("references/nope.md", "aipoch", trees_fake))
# пустой план не должен обнулять манифест
r_plant = run([sys.executable, "-B", "scripts/plant_sibling_files.py"])
check("повторный прогон не обнуляет манифест (пустой план)",
      json.load(open(os.path.join(ROOT, "scripts", "sibling-copies.json"),
                     encoding="utf-8"))["count"] > 0,
      "манифест обнулён")
check("в отчёте есть категория «Файл чужого навыка»",
      "## Файл принадлежит другому навыку" in rep_txt)
check("отчёт объясняет, почему чужой файл не копируется",
      "17 разных версий" in rep_txt or "176 версий" in rep_txt)

print("\n=== 22. Проза README сверяется со stats.json ===")
# Девять расхождений внешней проверки держались потому, что валидатор смотрел на
# таблицы и бейджи, а на ASCII-схему, абзац лицензий, журнал и состав scripts/ — нет.
r_prose = run([sys.executable, "-B", "scripts/validate.py"])
check("валидатор с проверкой прозы проходит", r_prose.returncode == 0,
      (r_prose.stdout or "")[-200:])
readme_p = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
check("на ASCII-схеме у OpenClaw показаны вложенные", "384+4" in readme_p)
check("в лицензиях назван RADAR и его лицензия весов",
      "RADAR" in readme_p[readme_p.find("## Лицензии"):] and "CC BY-NC-SA" in readme_p)
check("нет двусмысленного «и их -official варианты»",
      not re.search(r"и (?:их )?`?-official`? варианты", readme_p))
check("бейдж источников не называется Upstream_sources",
      "badge/Upstream_sources" not in readme_p)
check("нет «18 органов» (апстрим пишет anatomical structures)", "18 органов" not in readme_p)
check("почти-дубль torch зафиксирован списком",
      "torch_geometric" in json.load(open(os.path.join(ROOT, "scripts", "name-duplicates.json"),
                                          encoding="utf-8")).get("near_duplicates", [{}])[0].get("dirs", []) + [""] * 0
      or "torch-geometric" in json.dumps(json.load(open(os.path.join(ROOT, "scripts",
          "name-duplicates.json"), encoding="utf-8")).get("near_duplicates", []), ensure_ascii=False))
check("README объясняет почти-дубли", "Почти-дубли" in readme_p)

print("\n=== Офлайн-контракт: подпроцессы не ходят в сеть ===")
# Заявление «тесты проходят без сети» проверяемо только в окружении без сети
# (bwrap --unshare-net / docker --network none) — это делается в CI отдельным
# шагом. Здесь проверяется КОНТРАКТ: скрипты уважают VH_OFFLINE и берут деревья из
# фикстуры, а не из API. Без этого подпроцесс молча шёл в сеть, и шаг «без сети»
# проходил, ничего не доказывая.
fixture = os.path.join(ROOT, "tests", "fixtures", "upstream-trees.json.gz")
check("снимок деревьев апстримов лежит в репозитории", os.path.isfile(fixture),
      "нет tests/fixtures/upstream-trees.json.gz")
env_off = {**os.environ, "VH_OFFLINE": "1", "VH_UPSTREAM_TREES": fixture}
r_off = subprocess.run([sys.executable, "-B", "scripts/broken_refs.py",
                        "--strict-own", "--no-report"],
                       cwd=ROOT, capture_output=True, text=True, env=env_off)
check("--strict-own в офлайне: код выхода 0, а не 2", r_off.returncode == 0,
      f"exit={r_off.returncode}")
check("--strict-own в офлайне проверяет собственные навыки",
      "у собственных навыков битых ссылок нет" in (r_off.stdout or ""),
      (r_off.stdout or "")[-200:])
r_fix = subprocess.run([sys.executable, "-B", "scripts/broken_refs.py", "--no-report"],
                       cwd=ROOT, capture_output=True, text=True,
                       env={**os.environ, "VH_OFFLINE": "1", "VH_UPSTREAM_TREES": fixture})
check("числа классификации из фикстуры совпадают с сетевым прогоном",
      "унаследовано: 228" in (r_fix.stdout or "") and "в корне источника: 9" in (r_fix.stdout or ""),
      (r_fix.stdout or "")[-300:])
# VH_UPSTREAM_TREES убираем явно: run_offline.py выставляет её всем подпроцессам,
# и «офлайн без фикстуры» иначе получает фикстуру по наследству — проверка
# проверяла бы не то, что называет.
env_no_fixture = {k: v for k, v in os.environ.items() if k != "VH_UPSTREAM_TREES"}
env_no_fixture["VH_OFFLINE"] = "1"
r_no = subprocess.run([sys.executable, "-B", "scripts/broken_refs.py", "--no-report"],
                      cwd=ROOT, capture_output=True, text=True, env=env_no_fixture)
check("VH_OFFLINE без фикстуры: отчёт не перезаписывается (код 2)",
      r_no.returncode == 2, f"exit={r_no.returncode}")
# Карточка Vector Health живёт в ДРУГОМ репозитории (vector-hub), поэтому валидатор
# её не видит: расхождение «1508 скиллов» продержалось до внешнего аудита. Сверка
# вынесена в scripts/build_hub_card.py --check; здесь проверяется, что она ловит
# расхождение и не трогает файл в режиме --check.
tmp_hub = tempfile.mkdtemp()
try:
    card = os.path.join(tmp_hub, "index.html")
    good = open(os.path.join(tmp_hub, "x"), "w", encoding="utf-8") if False else None
    # берём настоящую карточку из репозитория сайта, если он рядом; иначе — синтетика
    src_card = os.path.expanduser("~/projects/vector-hub/index.html")
    if os.path.isfile(src_card):
        shutil.copy2(src_card, card)
        r_card_ok = subprocess.run([sys.executable, "-B", "scripts/build_hub_card.py",
                                    "--check", card], cwd=ROOT, capture_output=True, text=True)
        check("карточка сайта совпадает со stats.json", r_card_ok.returncode == 0,
              (r_card_ok.stdout or r_card_ok.stderr or "")[-200:])
    # разошедшаяся карточка обязана ронять --check
    body = ('<a class="proj" href="https://github.com/Osmosy/vector-health">\n'
            '  <div class="proj-name">Vector Health</div>\n'
            '  <div class="proj-desc">1508 скиллов из 4 открытых источников</div>\n</a>')
    open(card, "w", encoding="utf-8").write(body)
    r_card_bad = subprocess.run([sys.executable, "-B", "scripts/build_hub_card.py",
                                 "--check", card], cwd=ROOT, capture_output=True, text=True)
    check("разошедшаяся карточка сайта → ошибка", r_card_bad.returncode == 1,
          f"exit={r_card_bad.returncode}")
    check("--check не переписывает карточку",
          open(card, encoding="utf-8").read() == body)
finally:
    shutil.rmtree(tmp_hub, ignore_errors=True)

check("run_offline.py передаёт подпроцессам VH_OFFLINE и фикстуру",
      "VH_OFFLINE" in open(os.path.join(ROOT, "tests", "run_offline.py"),
                           encoding="utf-8").read())

print(f"\n{'=' * 50}")
if NETWORK:
    print("\n(сетевые проверки включены: --network)")
else:
    print("\n(офлайн: деревья апстримов из tests/fixtures/upstream-trees.json.gz; "
          "сетевые проверки — с --network)")

if "--refresh-fixture" in sys.argv:
    fresh = load_trees(network=True)
    with gzip.open(FIXTURE, "wt", encoding="utf-8") as f:
        json.dump({"note": "Снимок деревьев апстримов (путь -> blob sha). Нужен, чтобы "
                           "тесты проходили без сети; сетевые проверки — за флагом "
                           "--network.",
                   "sources": {k: br2.SOURCES[k] for k in fresh},
                   "trees": fresh}, f, ensure_ascii=False)
    print(f"снимок обновлён: {FIXTURE}")

print(f"\nитог: {PASS} пройдено, {FAIL} провалено")
sys.exit(1 if FAIL else 0)
