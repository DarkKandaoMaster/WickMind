"""学段目录 catalog.yaml、多课程包加载、默认教材（比赛版施工说明 §1～3）。

测试用 tests/packs/catalog.yaml：primary（mini-k12/k1）、junior（mini-k12/k2）、university（mini-ds/undergrad）。
"""

from __future__ import annotations

import shutil

import pytest
import yaml

from app.config import PACKS_DIR
from app.packs import loader
from tests.conftest import TEST_PACKS_DIR


def test_catalog_loads_and_validates():
    cat = loader.load_catalog(strict=True)
    assert [s.id for s in cat.stages] == ["primary", "junior", "university"]
    assert [(s.pack, s.profile) for s in cat.stages] == [("mini-k12", "k1"), ("mini-k12", "k2"), ("mini-ds", "undergrad")]
    # "..." 占位被忽略；顺序 = catalog 里写的顺序
    assert cat.stage("junior").textbooks == ["tb-junior", "tb-junior-b"]
    assert cat.stage("university").textbooks == ["mini-ds-default"]
    assert cat.default.stage == "junior" and cat.default.textbook == "tb-junior"
    assert cat.stage_of_textbook("tb-primary").id == "primary" and cat.stage_of_textbook("nope") is None
    assert cat.problems == []


def test_get_pack_and_list_packs():
    assert loader.get_pack("mini-k12") is loader.get_pack("mini-k12")  # 缓存
    assert {p.id for p in loader.list_packs()} >= {"mini-ds", "mini-k12"}
    assert loader.default_pack_id() == "mini-ds" and loader.get_active_pack().id == "mini-ds"
    for bad in ("nope", "../packs", ""):
        with pytest.raises(FileNotFoundError):
            loader.get_pack(bad)


def test_default_textbook_is_generated_from_syllabus():
    tb = loader.get_pack("mini-ds").textbook("mini-ds-default")
    assert tb is not None and tb.auto and tb.profile == "undergrad" and tb.stage == "university"
    assert tb.short == "教材" and tb.title == "数据结构（C语言版）（第3版）" and tb.page_offset == 12
    assert [u.id for u in tb.units] == ["ch5", "ch7"] and tb.units[0].number == "第 5 章" and tb.units[0].page == 137
    ls = tb.units[0].lessons[1]
    assert (ls.id, ls.number, ls.page, ls.pages, ls.topics) == ("traversal-recursive", "5.5", 147, [147, 149], ["traversal-recursive"])
    assert tb.counts() == {"units": 2, "lessons": 4, "mapped_lessons": 4}


def test_real_data_structures_default_textbook_id():
    pack = loader.load_pack("data-structures", base_dir=PACKS_DIR)
    assert list(pack.textbooks) == ["yanweimin-ds-c3"]
    tb = pack.textbook("yanweimin-ds-c3")
    assert tb.auto and tb.counts()["lessons"] == len(pack.topics_for("undergrad"))
    # 胶囊用的短名来自 default_textbook_short；book.short（出处用）不变
    assert tb.short == pack.default_textbook_short and tb.short != "教材" and pack.book.short == "教材"


def test_real_k12_pack_and_catalog_pass_validation(monkeypatch):
    """真实 packs/k12-ai（多学段 + 25 本教材）与 packs/catalog.yaml 能通过严格校验。"""
    pack = loader.load_pack("k12-ai", base_dir=PACKS_DIR)
    assert len(pack.profiles) == 4 and len(pack.textbooks) >= 20
    assert all(len(pack.topics_for(p.id)) > 0 for p in pack.profiles)
    monkeypatch.setenv("WICKMIND_PACKS_DIR", str(PACKS_DIR))
    cat = loader.load_catalog(strict=True)
    assert {s.id for s in cat.stages} == {"primary-low", "primary-high", "junior", "senior", "university"}
    assert all(s.textbooks for s in cat.stages)
    assert cat.stage("university").textbooks == ["yanweimin-ds-c3"]


def _tmp_packs(tmp_path):
    """把测试包复制一份到临时目录（可以随便改）。"""
    for name in ("mini-k12", "mini-ds"):
        shutil.copytree(TEST_PACKS_DIR / name, tmp_path / name)
    return tmp_path


def test_catalog_drops_bad_stages_and_textbooks(tmp_path, monkeypatch):
    base = _tmp_packs(tmp_path)
    (base / "catalog.yaml").write_text(yaml.safe_dump({
        "stages": [
            {"id": "primary", "name": "A", "pack": "mini-k12", "profile": "k1"},
            {"id": "junior", "name": "J", "pack": "mini-k12", "profile": "k2"},   # 教材 yaml 的 stage 要在 catalog 里
            {"id": "b", "name": "B", "pack": "no-such-pack", "profile": "p"},
            {"id": "c", "name": "C", "pack": "mini-k12", "profile": "zz"},
        ],
        "textbooks": {"primary": ["tb-primary", "tb-junior", "nope"]},
        "default": {"stage": "b", "textbook": "x"},
    }, allow_unicode=True), encoding="utf-8")
    monkeypatch.setenv("WICKMIND_PACKS_DIR", str(base))
    cat = loader.load_catalog()
    assert [s.id for s in cat.stages] == ["primary", "junior"] and cat.stage("primary").textbooks == ["tb-primary"]
    # catalog 没列 junior 的教材：取课程包里属于 k2 的全部教材
    assert cat.stage("junior").textbooks == ["tb-junior", "tb-junior-b"]
    assert cat.default.stage == "primary" and cat.default.textbook == "tb-primary"
    text = "\n".join(cat.problems)
    assert "no-such-pack" in text and "zz" in text and "tb-junior" in text and "nope" in text
    with pytest.raises(ValueError):
        loader.load_catalog(strict=True)


def test_textbook_must_map_visible_topics(tmp_path):
    base = _tmp_packs(tmp_path)
    (base / "catalog.yaml").write_text((TEST_PACKS_DIR / "catalog.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    bad = base / "mini-k12" / "textbooks" / "tb-bad.yaml"
    bad.write_text(yaml.safe_dump({
        "id": "tb-bad", "stage": "primary", "title": "坏教材",
        "units": [{"id": "u", "title": "U", "lessons": [
            {"id": "l1", "title": "历史", "topics": ["ai-history"]},   # 对 k1 不可见
            {"id": "l2", "title": "没有", "topics": ["no-such-topic"]},
        ]}],
    }, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ValueError) as e:
        loader.load_pack("mini-k12", base_dir=base)
    assert "ai-history" in str(e.value) and "不可见" in str(e.value) and "no-such-topic" in str(e.value)
    # 学段不在 catalog 里、也没写 profile（多学段包）→ 报错
    bad.write_text(yaml.safe_dump({"id": "tb-bad", "stage": "mars", "title": "x", "units": []}), encoding="utf-8")
    with pytest.raises(ValueError):
        loader.load_pack("mini-k12", base_dir=base)
    # 直接写 profile 也行
    bad.write_text(yaml.safe_dump({"id": "tb-bad", "profile": "k2", "title": "x", "units": []}), encoding="utf-8")
    assert loader.load_pack("mini-k12", base_dir=base).textbook("tb-bad").profile == "k2"


def test_textbook_free_text_numbers_and_label():
    pack = loader.get_pack("mini-k12")
    tb = pack.textbook("tb-primary")
    assert tb.profile == "k1" and tb.units[1].number == "" and tb.units[1].lessons[0].number == "项目一"
    assert tb.units[1].lessons[1].sections[0].page is None
    assert tb.label() == "教学指南 三年级"
    assert pack.textbook("tb-junior").label() == "测试版 选必 4"
    assert tb.lessons_for_topic("image-recognition")[0][1].id == "l2"
    assert tb.counts() == {"units": 2, "lessons": 4, "mapped_lessons": 3}


def test_catalog_api(anon_client):
    r = anon_client.get("/api/catalog")  # 免登录
    assert r.status_code == 200
    data = r.json()
    assert data["default"] == {"stage": "junior", "textbook": "tb-junior"}
    st = {s["id"]: s for s in data["stages"]}
    assert set(st) == {"primary", "junior", "university"}
    j = st["junior"]
    assert (j["name"], j["grades"], j["pack"], j["profile"]) == ("初中（测试）", "7～9 年级", "mini-k12", "k2")
    tb = j["textbooks"][0]
    assert {"id", "short", "series", "publisher", "volume", "title", "grades", "units", "lessons", "mapped_lessons"} <= set(tb)
    assert (tb["id"], tb["units"], tb["lessons"], tb["mapped_lessons"]) == ("tb-junior", 2, 5, 4)
    assert "pdf" not in tb
    assert [t["id"] for t in st["university"]["textbooks"]] == ["mini-ds-default"]
