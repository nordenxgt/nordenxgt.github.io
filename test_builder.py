import json
import pytest
from jinja2 import DictLoader, Environment
from builder import slugify, parse_date, convert_md_to_html, render_template, load_data, load_posts, build, main

TEMPLATES = {
    "home.html": "{% for b in data.blogs['items'] %}<a href='{{ b.url }}'>{{ b.title }}</a>{% endfor %}",
    "blog.html": "<h1>{{ title }}</h1><p>{{ date }}</p>{{ content|safe }}",
    "blog_tex.html": "TEXPAGE<h1>{{ title }}</h1>{{ content|safe }}",
    "404.html": "<p>Not found</p>"
}

@pytest.fixture
def site(tmp_path, monkeypatch):
    """An empty site in a temp folder. The code uses relative paths, so we just chdir."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "templates").mkdir()
    for name, body in TEMPLATES.items():
        (tmp_path / "templates" / name).write_text(body)
    (tmp_path / "content").mkdir()
    return tmp_path

def write_post(site, filename, title="Hello", date="2024-01-05", body="Some text"):
    lines = ["---"]
    if title is not None:
        lines.append(f"title: {title}")
    if date is not None:
        lines.append(f"date: {date}")
    lines += ["---", body]
    (site / "content" / filename).write_text("\n".join(lines), encoding="utf-8")

def read_items(site):
    return json.loads((site / "data.json").read_text())["blogs"]["items"]

@pytest.mark.parametrize(
    "text, expected",
    [
        ("Hello world", "hello-world"),
        ("  2026      Hello, world ! ", "2026-hello-world"),
        ("hééllö", "heello"),
        ("नेपाल", ""),
    ]
)
def test_slugify(text, expected):
    assert slugify(text) == expected

def test_parse_date():
    assert parse_date("2026-12-04").year == 2026
    assert parse_date("2026-12-04").month == 12

def test_parse_date_drops_timezone():
    assert parse_date("2024-01-05T10:00:00+02:00").tzinfo is None

@pytest.mark.parametrize("invalid_date", [None, "", "not a date"])
def test_parse_date_invalid(invalid_date):
    assert parse_date(invalid_date) is None

def test_markdown():
    assert "<h1>Title</h1>" in convert_md_to_html("# Title")

def test_markdown_with_math():
    assert '<script type="math/tex' in convert_md_to_html("Inline $x^2$ math")

def test_render_template_creates_folders_and_writes_file(tmp_path):
    env = Environment(loader=DictLoader({"t.html": "<p>  Hello {{ name }}  </p>"}))
    output = tmp_path / "a" / "b" / "t.html"
    render_template(env, "t.html", output, name="Bob")
    assert output.exists()
    assert "Bob" in output.read_text(encoding="utf-8")

def test_load_posts_valid(site):
    write_post(site, "a.md", title="My Post")
    posts = load_posts()
    assert len(posts) == 1
    assert posts[0]["slug"] == "my-post"

def test_load_posts_no_content_dir(site):
    (site / "content").rmdir()
    assert load_posts() == []

def test_load_posts_ignores_other_files(site):
    (site / "content" / "notes.txt").write_text("hi")
    assert load_posts() == []

@pytest.mark.parametrize(
    "kwargs",
    [
        {"title": None},
        {"date": None},
        {"date": "not-a-date"},
        {"body": "   "},
    ],
)
def test_load_posts_skips_invalid(site, kwargs):
    write_post(site, "bad.md", **kwargs)
    assert load_posts() == []

def test_load_posts_skips_bad_frontmatter(site):
    (site / "content" / "bad.md").write_text("---\ntitle: [unclosed\n---\nbody")
    assert load_posts() == []

def test_load_posts_numeric_title(site):
    write_post(site, "n.md", title="2024")
    assert load_posts()[0]["slug"] == "2024"

def test_load_posts_slug_falls_back_to_filename(site):
    write_post(site, "my-post.md", title="你好")
    assert load_posts()[0]["slug"] == "my-post"

def test_load_posts_newest_first(site):
    write_post(site, "a.md", title="Old", date="2020-01-01")
    write_post(site, "b.md", title="New", date="2024-06-01")
    assert [p["title"] for p in load_posts()] == ["New", "Old"]

def test_load_posts_mixed_timezones_do_not_crash(site):
    write_post(site, "a.md", title="Aware", date='"2024-01-01T10:00:00Z"')
    write_post(site, "b.md", title="Naive", date="2024-01-02")
    assert [p["title"] for p in load_posts()] == ["Naive", "Aware"]

def test_load_posts_math_uses_tex_template(site):
    write_post(site, "m.md", title="Math", body="$x^2$")
    write_post(site, "p.md", title="Plain", body="no math")
    templates = {p["slug"]: p["template"] for p in load_posts()}
    assert templates == {"math": "blog_tex.html", "plain": "blog.html"}

def test_load_posts_duplicate_gets_suffix(site):
    write_post(site, "a.md", title="Same Title", body="first")
    write_post(site, "b.md", title="same title!", body="second")
    posts = load_posts()
    assert len(posts) == 2
    by_slug = {p["slug"]: p for p in posts}
    assert set(by_slug) == {"same-title", "same-title-2"}
    assert "first" in by_slug["same-title"]["html"]
    assert "second" in by_slug["same-title-2"]["html"]

def test_load_posts_three_duplicates_count_up(site):
    for name in ("a.md", "b.md", "c.md"):
        write_post(site, name, title="Same")
    assert {p["slug"] for p in load_posts()} == {"same", "same-2", "same-3"}

def test_load_posts_suffix_does_not_collide_with_real_slug(site):
    write_post(site, "a.md", title="Post")
    write_post(site, "b.md", title="Post")
    write_post(site, "c.md", title="Post 2")
    slugs = [p["slug"] for p in load_posts()]
    assert len(slugs) == 3
    assert len(set(slugs)) == 3
    assert set(slugs) == {"post", "post-2", "post-2-2"}

def test_load_posts_filename_fallback_collision_gets_suffix(site):
    write_post(site, "my-post.md", title="你好")
    write_post(site, "x.md", title="My Post")
    assert {p["slug"] for p in load_posts()} == {"my-post", "my-post-2"}

def test_load_posts_unique_titles_get_no_suffix(site):
    write_post(site, "a.md", title="One")
    write_post(site, "b.md", title="Two")
    assert {p["slug"] for p in load_posts()} == {"one", "two"}

def test_load_data_missing_file(site):
    assert load_data() == {}

def test_load_data_not_an_object(site):
    (site / "data.json").write_text("[1, 2]")
    with pytest.raises(ValueError):
        load_data()

def test_build_end_to_end(site):
    write_post(site, "a.md", title="First Post")
    build()
    page = site / "docs" / "blogs" / "first-post" / "index.html"
    assert "First Post" in page.read_text()
    assert "/blogs/first-post" in (site / "docs" / "index.html").read_text()
    assert "Not found" in (site / "docs" / "404.html").read_text()
    assert read_items(site) == [{"title": "First Post", "date": "January 05, 2024", "url": "/blogs/first-post"}]

def test_build_blog_page_contains_post_body(site):
    write_post(site, "a.md", title="First Post", body="Hello from the body")
    build()
    page = site / "docs" / "blogs" / "first-post" / "index.html"
    assert "Hello from the body" in page.read_text()

def test_build_duplicate_titles_create_separate_pages(site):
    write_post(site, "a.md", title="Same Title", body="first body")
    write_post(site, "b.md", title="Same Title", body="second body")
    build()
    first = site / "docs" / "blogs" / "same-title" / "index.html"
    second = site / "docs" / "blogs" / "same-title-2" / "index.html"
    assert "first body" in first.read_text()
    assert "second body" in second.read_text()
    assert {item["url"] for item in read_items(site)} == {"/blogs/same-title", "/blogs/same-title-2"}
    home = (site / "docs" / "index.html").read_text()
    assert "/blogs/same-title" in home
    assert "/blogs/same-title-2" in home

def test_build_keeps_other_data_keys(site):
    (site / "data.json").write_text(json.dumps({"name": "Alice", "blogs": {"heading": "Posts"}}))
    write_post(site, "a.md")
    build()
    data = json.loads((site / "data.json").read_text())
    assert data["name"] == "Alice"
    assert data["blogs"]["heading"] == "Posts"
    assert len(data["blogs"]["items"]) == 1

def test_build_replaces_non_dict_blogs_key(site):
    (site / "data.json").write_text(json.dumps({"blogs": "oops"}))
    build()
    assert read_items(site) == []

def test_build_removes_old_output(site):
    (site / "docs").mkdir()
    (site / "docs" / "old.html").write_text("old")
    build()
    assert not (site / "docs" / "old.html").exists()

def test_build_copies_static(site):
    (site / "static").mkdir()
    (site / "static" / "script.js").write_text("console.log(1);")
    build()
    assert (site / "docs" / "static" / "script.js").read_text() == "console.log(1);"

def test_build_minifies_css_in_docs_only(site):
    original = "body {\n    color: red;\n}\n"
    (site / "static").mkdir()
    (site / "static" / "style.css").write_text(original)
    build()
    minified = (site / "docs" / "static" / "style.css").read_text()
    assert "\n" not in minified
    assert "color:red" in minified
    assert (site / "static" / "style.css").read_text() == original

def test_build_minifies_nested_css_and_keeps_images(site):
    (site / "static" / "css").mkdir(parents=True)
    (site / "static" / "images").mkdir()
    (site / "static" / "css" / "extra.css").write_text("a {\n  color: blue;\n}\n")
    (site / "static" / "images" / "logo.png").write_bytes(b"\x89PNG fake")
    build()
    assert "\n" not in (site / "docs" / "static" / "css" / "extra.css").read_text()
    assert (site / "docs" / "static" / "images" / "logo.png").read_bytes() == b"\x89PNG fake"

def test_build_css_keeps_same_filename_so_template_link_works(site):
    (site / "static" / "css").mkdir(parents=True)
    (site / "static" / "css" / "style.css").write_text("body {\n  margin: 0;\n}\n")
    build()
    built = site / "docs" / "static" / "css" / "style.css"
    assert built.exists()
    assert "\n" not in built.read_text()
    assert not (site / "docs" / "static" / "css" / "style.min.css").exists()

def test_build_skips_already_minified_css(site):
    content = "a {  color: red;  }\n"
    (site / "static").mkdir()
    (site / "static" / "lib.min.css").write_text(content)
    build()
    assert (site / "docs" / "static" / "lib.min.css").read_text() == content

def test_main_success(site):
    write_post(site, "a.md")
    assert main() == 0

def test_main_missing_template_keeps_docs(site):
    (site / "docs").mkdir()
    (site / "docs" / "keep.html").write_text("keep")
    (site / "templates" / "404.html").unlink()
    assert main() == 1
    assert (site / "docs" / "keep.html").exists()

def test_main_broken_template(site):
    (site / "templates" / "home.html").write_text("{% for %}")
    assert main() == 1

def test_main_corrupt_data_json_keeps_docs(site):
    (site / "docs").mkdir()
    (site / "docs" / "keep.html").write_text("keep")
    (site / "data.json").write_text("{broken")
    assert main() == 1
    assert (site / "docs" / "keep.html").exists()
    assert (site / "data.json").read_text() == "{broken"

def test_main_no_templates_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main() == 1