import json

from ffscripts import scripts


def make(tmp_path, recipe):
    work = tmp_path / "work"
    proj = work / "xmas"
    proj.mkdir(parents=True)
    for n in ("render.sh", "comp2_v4.sh", "mail.sh", "render.py", "render me.sh"):
        (proj / n).write_text("")
    (proj / "still.sh").symlink_to("/bin/sh")
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "package.json").write_text(json.dumps({"asset": {"id": "a1"}}))
    return pkg, {"a1": {"recipe": recipe.format(work=work)}}, work


def test_only_the_projects_own_render_scripts(tmp_path):
    pkg, links, work = make(tmp_path, "cd {work}/xmas && ./render.sh 2")
    assert [p.name for p in scripts(pkg, links, work)] == ["comp2_v4.sh", "render.sh"]


def test_nothing_outside_the_work_folder_or_without_a_recipe(tmp_path):
    pkg, links, work = make(tmp_path, "cd {work}/../ && ./render.sh")
    assert scripts(pkg, links, work) == []
    assert scripts(pkg, {}, work) == []
    assert scripts(pkg, {"a1": {"recipe": None}}, work) == []
